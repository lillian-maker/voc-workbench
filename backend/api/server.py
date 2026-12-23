"""VOC HTTP API Router & stdlib HTTPServer: 9 voc.* capabilities (CR-13) + Workbench REST endpoints."""

from __future__ import annotations

import json
import re
import statistics
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple
from urllib.parse import parse_qs, urlparse

from ..core.text_clean import has_chinese_chars, is_textless_order_log, validate_translation_zh
from ..core.voc_config import (
    GENERIC_EMOTION_THEMES,
    P0_HARDWARE_SAFETY_THEME_IDS,
    PUBLIC_SOURCE_DOMAINS,
    REPORT_TIER_SPECS,
    RETEST_SCHEDULE_CONFIG,
    classify_selling_point_advantage,
    classify_theme_polarity,
    compute_comparison_delta,
    is_calibrated_preview_allowed,
    localize_domain,
    localize_lang,
    summarize_private_channel_voices,
    theme_risk_name,
    theme_short_name,
)

from ..analytics.applications import evaluate_risk_alerts
from ..analytics.effect_review import (
    STATUS_CN_MAP,
    InvalidStateTransitionError,
    run_n9_retest,
    sync_app_task_status,
)
from ..analytics.extended_insights import (
    apply_data_mode_to_voices,
    build_ads_pain_insights,
    build_extended_scenarios,
    build_lineage_context,
    build_product_extended_diagnostics,
    hydrate_report_payload_from_tables,
    serialize_lineage_for_api,
)
from ..analytics.sound_base import dual_sort_themes, wilson_ci
from ..analytics.workspace_views import (
    _CORE_THEMES_BY_ID,
    _SAFETY_THEME_IDS,
    build_action_attribution,
    build_effect_attribution_series,
    build_finding_quotes_page,
    build_overview_findings,
    build_product_detail,
    build_products_view,
    countable_labels,
    display_theme_for_sentiment,
    filter_voices,
    neutral_theme_label,
    positive_theme_label,
    product_health,
    product_nps,
    product_nps_inputs,
)
from ..core.auth_rbac import (
    ForbiddenError,
    UnauthorizedError,
    authenticate_request,
    serialize_for_expert,
    verify_expert_grant,
    write_audit_log,
)
from ..connectors.b4_service import (
    ConnectorConfig,
    ads_authorize,
    ads_callback,
    connect_edesk,
    edesk_webhook,
    ingest_relay_mail,
    setup_relay,
    sync_connection,
)
from ..connectors.onboarding import (
    get_onboarding_status,
    ingest_collection_batch,
    list_collection_jobs,
    parse_and_recommend,
    submit_onboarding,
)
from ..core.dataset_registry import list_public_datasets
from ..nlp.openai_predictor import OpenAICompatiblePredictor
from ..nlp.serving import ServingGateError, tag_workspace_voices
from ..connectors.workspace_connections import (
    build_data_freshness,
    disconnect_connection,
    import_upload,
    refresh_workspace_connections,
    list_connections,
    list_uploads,
    withdraw_upload,
)
from ..core.db import Database
from ..core.sso import SsoConfig, exchange_ticket
from ..core.events import TIER_KEYS, internal_metrics, record_client_event, record_event
from ..core.pii import redact_pii
from ..core.publish_gates import PublishGateError
from ..reports.engine import (
    BudgetCircuitBreakerError,
    QuotaExceededError,
    check_and_consume_daily_quota,
    read_daily_quota,
    BUDGET_TIERS,
    REPORT_TEMPLATES,
    generate_and_publish_report,
    get_price_catalog,
    get_workspace_billing_summary,
    quote_report_billing,
)


VOC_CAPABILITIES: Tuple[str, ...] = (
    "voc.get_overview",
    "voc.list_findings",
    "voc.get_product_health",
    "voc.compare_competitors",
    "voc.query_voices",
    "voc.get_nps_report",
    "voc.get_risk_alerts",
    "voc.get_effect_review",
    "voc.get_report",
)

_APPEAL_WINDOW_HOURS = 72

_AMAZON_DATASETS = frozenset({"D09", "D10", "D16"})

# Relay mail may reach 10 MB as JSON; leave room for encoding overhead.
_MAX_BODY_BYTES = 16 * 1024 * 1024

# PRD 3.2 role matrix. "owner" is accepted as an alias of admin for older sessions.
_ADMIN_ROLES = frozenset({"admin", "owner"})
_OPERATOR_ROLES = _ADMIN_ROLES | {"operator"}
_ROLE_CN = {"admin": "管理员", "owner": "管理员", "operator": "运营者", "viewer": "访客", "expert": "专家"}


def _required_roles(method: str, path: str) -> Optional[frozenset]:
    """Roles allowed to call a mutating workbench route; None means any authenticated role."""
    if method != "POST":
        return None
    wb = "/api/v1/workbench/"
    if path in (wb + "reports/generate", wb + "actions/handoff", wb + "onboarding/submit", wb + "labels/correct") or (
        path.startswith(wb + "reports/") and path.endswith("/appeal")
    ):
        return _OPERATOR_ROLES
    if path.startswith(wb + "connections/") or path == wb + "uploads" or path.startswith(wb + "uploads/") or path in (
        wb + "collections/ingest",
        wb + "tagging/run",
    ):
        return _ADMIN_ROLES
    if path.startswith(wb + "actions/") and path.endswith(("/status", "/retest")):
        return _ADMIN_ROLES | {"expert"}
    return None

_SLA_HOURS_BY_SEVERITY: Dict[str, int] = {
    "P0": 2,
    "P1": 24,
    "P2": 72,
    "P3": 168,
}


def _parse_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val or "").strip().lower() in ("1", "true", "yes")


def _parse_slice_filters(params: Mapping[str, Any]) -> Dict[str, Any]:
    """Parse global governance & slicing query params safely."""
    raw_window = str(params.get("window_days") or "").strip().lower()
    window_days: Optional[int] = None
    if raw_window and raw_window != "all":
        try:
            parsed = int(raw_window)
            if parsed > 0:
                window_days = parsed
        except ValueError:
            window_days = None

    raw_country = str(params.get("country") or params.get("country_code") or "").strip().upper()
    country_code = None if raw_country in ("", "ALL") else raw_country

    raw_source = str(params.get("source_domain") or "").strip().lower()
    source_domain = None if raw_source in ("", "all") else raw_source

    return {
        "include_vine": _parse_bool(params.get("include_vine")),
        "window_days": window_days,
        "country_code": country_code,
        "source_domain": source_domain,
    }


class VocApiRouter:
    """Testable HTTP router implementing A16 401 auth, 9 voc.* CR-13 capabilities, and Workbench REST."""

    def __init__(
        self,
        db: Database,
        token_store: Mapping[str, Dict[str, Any]],
        *,
        default_workspace_id: str = "ws_default",
        trust_client_quota_date: bool = False,
        sso_config: Optional[SsoConfig] = None,
        connector_config: Optional[ConnectorConfig] = None,
        runtime_env: Optional[str] = None,
        tagger_predictor: Optional[OpenAICompatiblePredictor] = None,
        gate_receipt_path: Optional[Path] = None,
        real_tagger_enabled: Optional[bool] = None,
        lineage_manifest: Optional[Mapping[str, Any]] = None,
        listing_pack: Optional[Mapping[str, Any]] = None,
    ) -> None:
        self.sso_config = sso_config
        self.connector_config = connector_config
        self.db = db
        self.token_store = token_store
        self.default_workspace_id = default_workspace_id
        # Only test harnesses may pin the quota day; otherwise a client could reset its daily limit.
        self.trust_client_quota_date = trust_client_quota_date
        self.runtime_env = (runtime_env or "development").strip().lower()
        self.tagger_predictor = tagger_predictor
        self.gate_receipt_path = Path(gate_receipt_path) if gate_receipt_path else None
        self.real_tagger_enabled = real_tagger_enabled
        self.lineage_manifest = dict(lineage_manifest) if lineage_manifest else None
        self.listing_pack = dict(listing_pack) if listing_pack else None

    def _lineage_ctx(
        self,
        params: Mapping[str, Any],
        raw_voices: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        allow_cal = is_calibrated_preview_allowed(params)
        mode = "calibrated_debug" if allow_cal else "real_only"
        return build_lineage_context(
            self.lineage_manifest,
            data_mode=mode,
            allow_calibrated_preview=allow_cal,
            raw_voices=raw_voices,
        )

    def _load_orders(
        self,
        tenant_id: str,
        workspace_id: str,
        lineage_ctx: Mapping[str, Any],
    ) -> List[Dict[str, Any]]:
        """Read tenant-scoped valid orders fact rows, honoring real_only lineage mode."""
        cal_codes = lineage_ctx.get("calibrated_codes") or frozenset()
        if lineage_ctx.get("active_mode") == "real_only" and "D09" in cal_codes:
            return []
        try:
            return self.db.tenant_select("orders", tenant_id=tenant_id, workspace_id=workspace_id)
        except Exception:
            return []

    def _resolve_workspace(
        self,
        tenant_id: str,
        params: Mapping[str, Any],
        headers: Optional[Mapping[str, str]] = None,
    ) -> str:
        """Return the caller's own workspace; a client-supplied workspace_id may only restate it."""
        allowed: Optional[str] = None
        session = self._session_for(headers or {})
        if session and session.get("workspace_id"):
            allowed = str(session["workspace_id"])
        else:
            row = self.db.fetch_one(
                "SELECT workspace_id FROM tenants WHERE tenant_id = ?",
                (tenant_id,),
            )
            allowed = str(row["workspace_id"]) if row else self.default_workspace_id
        requested = params.get("workspace_id")
        if requested and str(requested) != allowed:
            raise ForbiddenError("workspace_id does not belong to the authenticated principal")
        return allowed

    def _session_for(self, headers: Mapping[str, str]) -> Optional[Mapping[str, Any]]:
        for key, value in headers.items():
            if key.lower() == "authorization" and isinstance(value, str):
                parts = value.strip().split(" ", 1)
                if len(parts) == 2:
                    return self.token_store.get(parts[1].strip())
        return None

    # ------------------------------------------------------------------
    # Internal data builders for the 9 voc.* capabilities
    # ------------------------------------------------------------------

    def _cap_get_overview(
        self, tenant_id: str, workspace_id: str, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        products = self.db.tenant_select(
            "monitored_products", tenant_id=tenant_id, workspace_id=workspace_id
        )
        raw_voices = self.db.tenant_select(
            "voices", tenant_id=tenant_id, workspace_id=workspace_id
        )
        lineage_ctx = self._lineage_ctx(params, raw_voices)
        mode_voices = apply_data_mode_to_voices(raw_voices, lineage_ctx)
        actions = self.db.tenant_select(
            "action_items", tenant_id=tenant_id, workspace_id=workspace_id
        )
        reports = self.db.tenant_select(
            "reports", tenant_id=tenant_id, workspace_id=workspace_id
        )
        slice_filters = _parse_slice_filters(params)
        own_ids = {str(p["product_id"]) for p in products if int(p["is_own_product"]) == 1}
        voices, filter_meta = filter_voices(
            mode_voices, **slice_filters, sources_scope_product_ids=own_ids or None
        )
        neg_voices = [v for v in voices if v.get("rating") is not None and float(v["rating"]) <= 2.0]
        own_voices = [v for v in voices if str(v.get("product_id")) in own_ids]
        comp_voices = [v for v in voices if str(v.get("product_id")) not in own_ids]
        own_review_voices = [v for v in own_voices if str(v.get("source_domain") or "review").lower() == "review"]
        own_social_voices = [v for v in own_voices if str(v.get("source_domain") or "review").lower() == "social"]
        own_qa_voices = [v for v in own_voices if str(v.get("source_domain") or "review").lower() == "qa"]
        own_private_voices = [v for v in own_voices if str(v.get("source_domain") or "review").lower() not in PUBLIC_SOURCE_DOMAINS]
        comp_review_voices = [v for v in comp_voices if str(v.get("source_domain") or "review").lower() == "review"]
        raw_labels = self.db.tenant_select("label_results", tenant_id=tenant_id, workspace_id=workspace_id)
        cnt_vids = {str(lb["voice_id"]) for lb in countable_labels(raw_labels)}
        own_countable_voices = [v for v in own_voices if str(v["voice_id"]) in cnt_vids]
        own_countable_public = [
            v for v in own_countable_voices if str(v.get("source_domain") or "review").lower() in PUBLIC_SOURCE_DOMAINS
        ]
        own_countable_private = [
            v for v in own_countable_voices if str(v.get("source_domain") or "review").lower() not in PUBLIC_SOURCE_DOMAINS
        ]
        return {
            "capability": "voc.get_overview",
            "tenant_id": tenant_id,
            "workspace_id": workspace_id,
            "monitored_products_count": len(products),
            "own_products_count": sum(1 for p in products if int(p["is_own_product"]) == 1),
            "competitor_products_count": sum(1 for p in products if int(p["is_own_product"]) == 0),
            "total_voices": len(voices),
            "own_voices_count": len(own_voices),
            "own_review_voices_count": len(own_review_voices),
            "own_social_voices_count": len(own_social_voices),
            "own_qa_voices_count": len(own_qa_voices),
            "own_private_voices_count": len(own_private_voices),
            "own_countable_voices_count": len(own_countable_voices),
            "own_countable_public_count": len(own_countable_public),
            "own_countable_private_count": len(own_countable_private),
            "competitor_voices_count": len(comp_voices),
            "competitor_review_voices_count": len(comp_review_voices),
            "raw_total_voices": len(mode_voices),
            "negative_voices": len(neg_voices),
            "open_action_items": sum(1 for a in actions if a["status"] != "closed"),
            "published_reports": sum(1 for r in reports if r["publish_status"] == "published"),
            "quotes": [
                {"voice_id": v["voice_id"], "content_redacted": v["content_redacted"]}
                for v in neg_voices[:5]
            ],
            **filter_meta,
        }

    def _confirmed_cause_keys(self, tenant_id: str, workspace_id: str) -> Set[str]:
        """Load persisted seller 'confirm_cause' feedback keys so step 2 survives page reload."""
        rows = self.db.tenant_select(
            "product_events",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            where="event_name = ?",
            params=("wb_label_feedback",),
        )
        keys: Set[str] = set()
        for r in rows:
            try:
                props = json.loads(r.get("props_json") or "{}")
            except (TypeError, ValueError):
                continue
            if props.get("feedback_type") != "confirm_cause":
                continue
            cid = str(props.get("claim_id") or "").strip()
            tid = str(props.get("theme_id") or "").strip()
            if cid:
                keys.add(cid)
            elif tid:
                keys.add(tid)
        return keys

    def _setup_status(
        self, tenant_id: str, workspace_id: str, overview: Mapping[str, Any]
    ) -> Dict[str, Any]:
        # Public reviews need no shop connection, so a monitored product alone means collection has started.
        tenant = self.db.fetch_one("SELECT name FROM tenants WHERE tenant_id = ?", (tenant_id,))
        connected = self.db.tenant_select(
            "oauth_connections", tenant_id=tenant_id, workspace_id=workspace_id, where="status = 'connected'"
        )
        raw_total = int(overview.get("raw_total_voices", overview["total_voices"]))
        if raw_total > 0:
            stage = "ready"
        elif overview["monitored_products_count"] > 0 or connected:
            stage = "collecting"
        else:
            stage = "not_started"
        pref_rows = self.db.tenant_select(
            "workspace_onboarding", tenant_id=tenant_id, workspace_id=workspace_id, limit=1
        )
        pref = pref_rows[0] if pref_rows else None
        return {
            "workspace_name": tenant["name"] if tenant else "",
            "connected_sources_count": len(connected),
            "setup_stage": stage,
            "primary_goal": pref["primary_goal"] if pref else None,
            "default_role": pref["default_role"] if pref else None,
        }

    def _cap_list_findings(
        self, tenant_id: str, workspace_id: str, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        labels = countable_labels(
            self.db.tenant_select(
                "label_results",
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                where="is_countable = 1",
            )
        )
        voices = self.db.tenant_select(
            "voices", tenant_id=tenant_id, workspace_id=workspace_id
        )
        voice_by_id = {v["voice_id"]: v for v in voices}

        theme_stats: Dict[str, Dict[str, Any]] = {}
        for lbl in labels:
            tid = str(lbl["theme_id"])
            st = theme_stats.setdefault(
                tid, {"theme_id": tid, "volume": 0, "negative_count": 0, "quotes": []}
            )
            st["volume"] += 1
            if lbl["sentiment"] == "negative":
                st["negative_count"] += 1
                v = voice_by_id.get(lbl["voice_id"])
                if v and len(st["quotes"]) < 3:
                    st["quotes"].append(
                        {"voice_id": v["voice_id"], "content_redacted": v["content_redacted"]}
                    )

        total = max(len(labels), 1)
        rows = [
            {
                "theme_id": s["theme_id"],
                "volume": s["volume"],
                "negative_count": s["negative_count"],
                "denominator": total,
                "quotes": s["quotes"],
            }
            for s in theme_stats.values()
        ]
        ranked = dual_sort_themes(rows)
        return {
            "capability": "voc.list_findings",
            "total_countable_labels": len(labels),
            "findings_by_volume": ranked["by_volume"],
            "findings_by_severity_rate": ranked["by_severity_rate"],
        }

    def _cap_get_product_health(
        self, tenant_id: str, workspace_id: str, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        product_id = str(params.get("product_id") or "")
        if not product_id:
            prods = self.db.tenant_select(
                "monitored_products",
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                where="is_own_product = 1",
                limit=1,
            )
            product_id = prods[0]["product_id"] if prods else "prod_default"

        products, voices, labels, themes, actions = self._product_tables(tenant_id, workspace_id)
        include_vine = _parse_bool(params.get("include_vine"))
        health = product_health(
            product_id, products, voices, labels, themes, actions, include_vine=include_vine
        )
        if health is None:
            return {
                "capability": "voc.get_product_health",
                "product_id": product_id,
                "health_score": None,
                "message": "样本不足，暂无法评估",
                "quotes": [],
            }
        filtered_voices, _ = filter_voices(voices, include_vine=include_vine)
        product_voices = [v for v in filtered_voices if str(v.get("product_id")) == product_id]
        health["capability"] = "voc.get_product_health"
        health["quotes"] = [
            {"voice_id": v["voice_id"], "content_redacted": v["content_redacted"]}
            for v in product_voices[:5]
        ]
        return health

    def _cap_compare_competitors(
        self, tenant_id: str, workspace_id: str, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        products = self.db.tenant_select(
            "monitored_products", tenant_id=tenant_id, workspace_id=workspace_id
        )
        include_vine = _parse_bool(params.get("include_vine"))
        comparison: List[Dict[str, Any]] = []
        for p in products:
            raw_voices = self.db.tenant_select(
                "voices",
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                where="product_id = ?",
                params=(p["product_id"],),
            )
            voices, _ = filter_voices(raw_voices, include_vine=include_vine)
            ratings = [float(v["rating"]) for v in voices if v.get("rating") is not None]
            avg_r = round(sum(ratings) / len(ratings), 3) if ratings else 0.0
            neg_r = round(sum(1 for r in ratings if r <= 2.0) / len(ratings), 4) if ratings else 0.0
            comparison.append(
                {
                    "product_id": p["product_id"],
                    "title": p["title"],
                    "is_own_product": bool(p["is_own_product"]),
                    "voice_count": len(voices),
                    "avg_rating": avg_r,
                    "negative_rate": neg_r,
                    "evidences": [
                        {"voice_id": v["voice_id"], "content_redacted": v["content_redacted"]}
                        for v in voices[:2]
                    ],
                }
            )
        return {
            "capability": "voc.compare_competitors",
            "products": comparison,
        }

    def _cap_query_voices(
        self, tenant_id: str, workspace_id: str, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        # Enforce P5 daily 100-query quota!
        quota_info = check_and_consume_daily_quota(
            self.db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            quota_date=params.get("quota_date") if self.trust_client_quota_date else None,
        )
        where_parts: List[str] = []
        bind_params: List[Any] = []
        product_scope = str(params.get("product_scope") or "").strip().lower()
        if params.get("product_id"):
            where_parts.append("product_id = ?")
            bind_params.append(str(params["product_id"]))
        elif product_scope == "own":
            where_parts.append(
                "product_id IN (SELECT product_id FROM monitored_products WHERE tenant_id = ? AND workspace_id = ? AND is_own_product = 1)"
            )
            bind_params.extend([tenant_id, workspace_id])
        elif product_scope == "competitors":
            where_parts.append(
                "product_id IN (SELECT product_id FROM monitored_products WHERE tenant_id = ? AND workspace_id = ? AND is_own_product = 0)"
            )
            bind_params.extend([tenant_id, workspace_id])
        if params.get("source_domain"):
            sd = str(params["source_domain"]).strip().lower()
            if sd == "private_all":
                where_parts.append("source_domain NOT IN ('review', 'social', 'qa', 'ai_visibility')")
            elif sd != "all":
                where_parts.append("source_domain = ?")
                bind_params.append(sd)

        page_size = max(1, min(200, int(params.get("page_size") or params.get("limit") or 50)))
        page = max(1, int(params.get("page") or 1))
        theme_id = str(params.get("theme_id") or "").strip()
        sentiment = str(params.get("sentiment") or "").strip().lower()
        keyword = str(params.get("keyword") or "").strip().lower()
        source_lang = str(params.get("source_lang") or params.get("lang") or "").strip().lower()
        raw_rating = params.get("rating")
        rating_unrated_only = str(raw_rating or "").strip().lower() == "unrated"
        rating_exact: Optional[int] = None
        if raw_rating not in (None, "", "all") and not rating_unrated_only:
            try:
                rating_exact = int(raw_rating)
            except (TypeError, ValueError):
                rating_exact = None
        raw_rmin = params.get("rating_min")
        raw_rmax = params.get("rating_max")
        rating_min = int(raw_rmin) if raw_rmin not in (None, "") else None
        rating_max = int(raw_rmax) if raw_rmax not in (None, "") else None

        include_vine = _parse_bool(params.get("include_vine"))
        slice_filters = _parse_slice_filters(params)
        lineage_ctx = self._lineage_ctx(params)
        # PRD v1.2 Item 6 ("先全量聚合、再分页吐出"): NEVER apply LIMIT at SQL fetch time!
        voices = self.db.tenant_select(
            "voices",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            where=" AND ".join(where_parts) if where_parts else None,
            params=bind_params,
            order_by="occurred_at DESC",
            limit=None,
        )
        voices = apply_data_mode_to_voices(voices, lineage_ctx)
        voices, _ = filter_voices(
            voices,
            include_vine=include_vine,
            window_days=slice_filters["window_days"],
            country_code=slice_filters["country_code"],
            source_domain=slice_filters["source_domain"],
        )
        lbls = countable_labels(
            self.db.tenant_select(
                "label_results",
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                where="is_countable = 1",
            )
        )
        themes_rows = self.db.tenant_select(
            "theme_trees", tenant_id=tenant_id, workspace_id=workspace_id
        )
        theme_name_map = {
            **{tid: str(t["name_cn"]) for tid, t in _CORE_THEMES_BY_ID.items()},
            **{str(t["theme_id"]): str(t["name_cn"]) for t in themes_rows},
        }
        # Resolve effective primary label per voice with 1★ extreme conflict guard:
        # a 1★ voice NEVER reports `positive` sentiment in Query summaries or primary tags.
        voice_rating_by_id = {str(v["voice_id"]): v.get("rating") for v in voices}
        all_labels_by_vid: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
        primary_label_by_vid: Dict[str, Mapping[str, Any]] = {}
        for lb in lbls:
            vid = str(lb["voice_id"])
            all_labels_by_vid[vid].append(lb)
            cur = primary_label_by_vid.get(vid)
            vr = voice_rating_by_id.get(vid)
            is_one_star = vr is not None and float(vr) <= 1.5
            s_lb = str(lb.get("sentiment") or "").lower()
            s_cur = str(cur.get("sentiment") or "").lower() if cur else ""
            is_lb_p0 = str(lb["theme_id"]) in P0_HARDWARE_SAFETY_THEME_IDS and s_lb != "positive"
            is_cur_p0 = bool(cur and str(cur["theme_id"]) in P0_HARDWARE_SAFETY_THEME_IDS and s_cur != "positive")
            lb_conflict = is_one_star and s_lb == "positive"
            cur_conflict = bool(cur and is_one_star and s_cur == "positive")
            if cur is None:
                primary_label_by_vid[vid] = lb
            elif is_lb_p0 and not is_cur_p0:
                primary_label_by_vid[vid] = lb
            elif cur_conflict and not lb_conflict and not is_cur_p0:
                primary_label_by_vid[vid] = lb
            elif str(lb.get("label_method")) == "human" and not is_cur_p0 and not lb_conflict:
                primary_label_by_vid[vid] = lb

        if theme_id or sentiment:
            matched_ids = {
                str(lb["voice_id"])
                for lb in lbls
                if (not theme_id or str(lb["theme_id"]) == theme_id)
                and (not sentiment or str(lb.get("sentiment") or "").lower() == sentiment)
            }
            if sentiment and not theme_id:
                # Include unlabeled voices whose explicit star rating unmistakably matches the requested polarity
                # (e.g., 1-2★ unlabeled reviews in a "1★ 公开差评" query) so star counts match Product Detail 100%,
                # while keeping them honestly bucketed under `待归类原话` without fabricating theme tags.
                for v_u in voices:
                    vid_u = str(v_u["voice_id"])
                    if vid_u in all_labels_by_vid:
                        continue
                    vr_u = v_u.get("rating")
                    if vr_u is None:
                        continue
                    r_f = float(vr_u)
                    if (sentiment == "negative" and r_f <= 2.0) or (sentiment == "positive" and r_f >= 4.0):
                        matched_ids.add(vid_u)
            voices = [v for v in voices if str(v["voice_id"]) in matched_ids]
        if source_lang and source_lang != "all":
            voices = [v for v in voices if str(v.get("source_lang") or "").lower() == source_lang]
        if rating_unrated_only:
            voices = [v for v in voices if v.get("rating") is None]
        elif rating_exact is not None:
            voices = [
                v for v in voices
                if v.get("rating") is not None and int(round(float(v["rating"]))) == rating_exact
            ]
        if rating_min is not None:
            voices = [v for v in voices if v.get("rating") is not None and float(v["rating"]) >= rating_min]
        if rating_max is not None:
            voices = [v for v in voices if v.get("rating") is not None and float(v["rating"]) <= rating_max]
        if keyword:
            voices = [
                v
                for v in voices
                if keyword in str(v.get("content_redacted") or "").lower()
                or keyword in str(v.get("translated_zh") or "").lower()
            ]
        total_matched = len(voices)

        def _is_voice_safety(v: Mapping[str, Any]) -> bool:
            v_lbs = all_labels_by_vid.get(str(v["voice_id"])) or []
            return any(
                str(lb.get("theme_id") or "") in P0_HARDWARE_SAFETY_THEME_IDS
                and str(lb.get("sentiment") or "").lower() != "positive"
                for lb in v_lbs
            )

        # ---- FULL-MATCH AGGREGATIONS (computed on ALL matched voices before pagination!) ----
        p0_count = sum(1 for v in voices if _is_voice_safety(v))
        sentiment_counts = {"positive": 0, "negative": 0, "neutral": 0, "unlabeled": 0}
        theme_primary_counts: Counter = Counter()
        source_counts: Counter = Counter()
        country_counts: Counter = Counter()
        rated_vals: List[float] = []
        for v in voices:
            vid = str(v["voice_id"])
            plb = primary_label_by_vid.get(vid)
            vr = v.get("rating")
            if plb:
                s_val = str(plb.get("sentiment") or "neutral").lower()
                # Extreme 1★ conflict guard: 1★ review with positive label must NOT inflate positive %
                if vr is not None and float(vr) <= 1.5 and s_val == "positive":
                    s_val = "negative"
                sentiment_counts[s_val if s_val in sentiment_counts else "neutral"] += 1
                theme_primary_counts[str(plb["theme_id"])] += 1
            else:
                sentiment_counts["unlabeled"] += 1
                theme_primary_counts["__unlabeled__"] += 1
            source_counts[str(v.get("source_domain") or "review").lower()] += 1
            if v.get("country_code"):
                country_counts[str(v.get("country_code")).upper()] += 1
            if vr is not None:
                rated_vals.append(float(vr))

        # Pin all matched P0 hardware safety themes BEFORE top-10 slicing so P0 items NEVER fold into `__others__`
        p0_theme_entries = sorted(
            [(tid_k, cnt) for tid_k, cnt in theme_primary_counts.items() if tid_k in P0_HARDWARE_SAFETY_THEME_IDS],
            key=lambda kv: (-kv[1], kv[0]),
        )
        regular_theme_entries = sorted(
            [(tid_k, cnt) for tid_k, cnt in theme_primary_counts.items() if tid_k not in P0_HARDWARE_SAFETY_THEME_IDS],
            key=lambda kv: (-kv[1], kv[0]),
        )
        max_regular_slots = max(1, 10 - len(p0_theme_entries))
        visible_theme_entries = p0_theme_entries + regular_theme_entries[:max_regular_slots]
        rest_themes = regular_theme_entries[max_regular_slots:]

        theme_distribution: List[Dict[str, Any]] = []
        for tid_k, cnt in visible_theme_entries:
            if tid_k == "__unlabeled__":
                theme_distribution.append(
                    {
                        "theme_id": "__unlabeled__",
                        "name_cn": "待归类原话",
                        "theme_name": "待归类原话",
                        "neutral_label": "待归类原话",
                        "count": cnt,
                        "is_safety": False,
                    }
                )
            else:
                raw_tn = theme_name_map.get(tid_k, tid_k)
                theme_distribution.append(
                    {
                        "theme_id": tid_k,
                        "name_cn": raw_tn,
                        "theme_name": raw_tn,
                        "neutral_label": neutral_theme_label(tid_k, raw_tn),
                        "count": cnt,
                        "is_safety": tid_k in P0_HARDWARE_SAFETY_THEME_IDS,
                    }
                )
        theme_other_count = 0
        theme_other_voices = 0
        if rest_themes:
            theme_other_count = len(rest_themes)
            theme_other_voices = sum(cnt for _, cnt in rest_themes)
            theme_distribution.append(
                {
                    "theme_id": "__others__",
                    "name_cn": f"其余 {theme_other_count} 项主题合计",
                    "theme_name": f"其余 {theme_other_count} 项主题合计",
                    "neutral_label": f"其余 {theme_other_count} 项主题合计",
                    "count": theme_other_voices,
                    "is_safety": False,
                    "is_other_bucket": True,
                }
            )

        source_distribution = [
            {"domain": dom, "label_cn": localize_domain(dom), "count": cnt}
            for dom, cnt in sorted(source_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]
        country_distribution = [
            {"country_code": cc, "count": cnt}
            for cc, cnt in sorted(country_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]

        # Pin P0 hardware safety voices first, then newest date DESC, then paginate cleanly
        voices = sorted(
            voices,
            key=lambda v: (0 if _is_voice_safety(v) else 1, -(int(str(v.get("occurred_at") or "0000-00-00")[:10].replace("-", "") or "0"))),
        )
        total_pages = max(1, (total_matched + page_size - 1) // page_size)
        safe_page = min(page, total_pages)
        start_idx = (safe_page - 1) * page_size
        page_voices = voices[start_idx : start_idx + page_size]

        quotes_out = []
        for v in page_voices:
            lb = primary_label_by_vid.get(str(v["voice_id"]))
            tid = str(lb["theme_id"]) if lb else None
            raw_tname = theme_name_map.get(tid) if tid else None
            sent = str(lb.get("sentiment")) if lb else None
            vr = v.get("rating")
            if vr is not None and float(vr) <= 1.5 and str(sent or "").lower() == "positive":
                sent = "negative"
            dom = str(v.get("source_domain") or "review").lower()
            lang_c = str(v.get("source_lang") or "en").lower()
            safe_redacted, _ = redact_pii(str(v.get("content_redacted") or ""))
            quotes_out.append(
                {
                    "voice_id": v["voice_id"],
                    "product_id": v["product_id"],
                    "source_domain": dom,
                    "source_domain_cn": localize_domain(dom),
                    "source_lang": lang_c,
                    "source_lang_cn": localize_lang(lang_c),
                    "country_code": v.get("country_code"),
                    "occurred_at": str(v.get("occurred_at") or "")[:10],
                    "rating": v["rating"],
                    "content_redacted": safe_redacted,
                    "translated_zh": v.get("translated_zh"),
                    "theme_id": tid,
                    "theme_name": display_theme_for_sentiment(tid, raw_tname, sent),
                    "theme_name_raw": raw_tname,
                    "neutral_theme_name": neutral_theme_label(tid, raw_tname) if (tid and raw_tname) else None,
                    "sentiment": sent,
                    "is_safety": _is_voice_safety(v),
                    "label_method": str(lb.get("label_method")) if lb else None,
                }
            )

        return {
            "capability": "voc.query_voices",
            "product_id": params.get("product_id"),
            "product_scope": product_scope or ("single" if params.get("product_id") else "all"),
            "quota": quota_info,
            "total_returned": len(quotes_out),
            "total_matched": total_matched,
            "voices_count": len(quotes_out),
            "page": safe_page,
            "page_size": page_size,
            "total_pages": total_pages,
            "has_more": safe_page < total_pages,
            "aggregations": {
                "total_matched": total_matched,
                "p0_count": p0_count,
                "rated_count": len(rated_vals),
                "unrated_count": total_matched - len(rated_vals),
                "avg_rating": round(sum(rated_vals) / len(rated_vals), 2) if rated_vals else None,
                "sentiment_counts": sentiment_counts,
                "theme_distribution": theme_distribution,
                "theme_other_count": theme_other_count,
                "theme_other_voices": theme_other_voices,
                "source_distribution": source_distribution,
                "country_distribution": country_distribution,
                "source_counts": dict(source_counts),
                "country_counts": dict(country_counts),
            },
            "quotes": quotes_out,
        }

    def _cap_get_nps_report(
        self, tenant_id: str, workspace_id: str, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        products, raw_voices, labels, _themes, _actions = self._product_tables(tenant_id, workspace_id)
        voices, _ = filter_voices(raw_voices, include_vine=_parse_bool(params.get("include_vine")))
        own_ids = sorted(p["product_id"] for p in products if int(p["is_own_product"]) == 1)
        product_id = str(params.get("product_id") or (own_ids[0] if own_ids else ""))
        nps = product_nps(
            product_id,
            voices,
            labels,
            survey_anchor=params.get("survey_anchor"),
            prev_nps=params.get("prev_nps"),
            prev_n=params.get("prev_n"),
        )
        if nps is None:
            return {
                "capability": "voc.get_nps_report",
                "object_id": product_id,
                "calibrated_nps": None,
                "message": "样本不足，暂无法估算",
            }
        nps["capability"] = "voc.get_nps_report"
        return nps

    def _cap_get_risk_alerts(
        self, tenant_id: str, workspace_id: str, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        voices = self.db.tenant_select(
            "voices", tenant_id=tenant_id, workspace_id=workspace_id
        )
        events = [
            {
                "voice_id": v["voice_id"],
                "product_id": v["product_id"],
                "theme_id": "safety_or_quality",
                "occurred_at": v["occurred_at"],
                "content_redacted": v["content_redacted"],
                "count": 1,
                "rate": 0.0,
                "baseline_rate": 0.0,
            }
            for v in voices
        ]
        res = evaluate_risk_alerts(events)
        res["capability"] = "voc.get_risk_alerts"
        res["quotes"] = [
            {"voice_id": v["voice_id"], "content_redacted": v["content_redacted"]}
            for v in voices[:3]
        ]
        return res

    def _cap_get_effect_review(
        self, tenant_id: str, workspace_id: str, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        actions = self.db.tenant_select(
            "action_items",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            order_by="created_at DESC",
        )
        snaps = self.db.tenant_select(
            "action_handoff_snapshots",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
        )
        snap_by_aid = {str(s["action_id"]): dict(s) for s in snaps}
        products, raw_voices, labels, themes, _ = self._product_tables(tenant_id, workspace_id, params=params)
        voices, _ = filter_voices(raw_voices, include_vine=_parse_bool(params.get("include_vine")))
        prod_title_by_id = {str(p["product_id"]): str(p["title"]) for p in products}
        theme_name_by_id = {
            **{tid: str(t["name_cn"]) for tid, t in _CORE_THEMES_BY_ID.items()},
            **{str(t["theme_id"]): str(t["name_cn"]) for t in themes},
        }

        enriched = []
        retest_label_cn = str(RETEST_SCHEDULE_CONFIG["label_cn"])
        for a in actions:
            item = dict(a)
            item["status_cn"] = STATUS_CN_MAP.get(str(a["status"]), str(a["status"]))
            item["product_title"] = prod_title_by_id.get(str(a.get("product_id") or ""), str(a.get("product_id") or ""))
            tid = str(a.get("theme_id") or "").strip() or None
            item["theme_name"] = theme_name_by_id.get(tid) if tid else None
            item["retest_schedule_cn"] = retest_label_cn
            snap = snap_by_aid.get(str(a["action_id"]))
            item["baseline_snapshot"] = snap
            item["action_attribution"] = build_action_attribution(
                item, products, voices, labels, themes, snapshot=snap
            )
            enriched.append(item)
        attribution = build_effect_attribution_series(products, voices, labels, enriched)
        requested_aid = str(params.get("action_id") or "").strip()
        selected_attr = None
        if requested_aid:
            matched_act = next((a for a in enriched if str(a["action_id"]) == requested_aid), None)
            selected_attr = matched_act["action_attribution"] if matched_act else None
        elif enriched:
            selected_attr = enriched[0]["action_attribution"]
        return {
            "capability": "voc.get_effect_review",
            "total_actions": len(enriched),
            "relapsed_count": sum(1 for a in enriched if int(a.get("is_relapsed") or 0) == 1),
            "actions": enriched,
            "attribution": attribution,
            "selected_action_attribution": selected_attr,
        }

    def _cap_get_report(
        self, tenant_id: str, workspace_id: str, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        report_id = params.get("report_id")
        if report_id:
            rows = self.db.tenant_select(
                "reports",
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                where="report_id = ?",
                params=(str(report_id),),
            )
        else:
            rows = self.db.tenant_select(
                "reports",
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                order_by="created_at DESC",
                limit=1,
            )
        if not rows:
            return {"capability": "voc.get_report", "report": None}
        r = dict(rows[0])
        r["body"] = json.loads(r.get("body_json") or "{}")
        r["claim_ids"] = json.loads(r.get("claim_ids_json") or "[]")
        return {
            "capability": "voc.get_report",
            "report_id": r["report_id"],
            "template_code": r["template_code"],
            "publish_status": r["publish_status"],
            "app_artifact_pointer_id": r["app_artifact_pointer_id"],
            "nps_estimate_disclaimer": r["nps_estimate_disclaimer"],
            "claim_ids": r["claim_ids"],
            "body": r["body"],
        }

    # ------------------------------------------------------------------
    # Capability dispatcher with CR-13 expert_grants 4-level hard RBAC
    # ------------------------------------------------------------------

    def invoke_capability(
        self,
        capability_name: str,
        *,
        headers: Mapping[str, str],
        params: Optional[Mapping[str, Any]] = None,
    ) -> Tuple[int, Dict[str, Any]]:
        """Invoke one of the 9 voc.* capabilities with A16 401 auth + CR-13 4-level RBAC."""
        req_params = dict(params or {})
        try:
            tenant_id, user_id, role = authenticate_request(headers, self.token_store)
        except UnauthorizedError as exc:
            return 401, {"error": "unauthorized", "message": str(exc)}

        if capability_name not in VOC_CAPABILITIES:
            return 404, {"error": "not_found", "message": f"Unknown capability '{capability_name}'"}

        try:
            workspace_id = self._resolve_workspace(tenant_id, req_params, headers)
        except ForbiddenError as exc:
            return 403, {"error": "forbidden", "message": str(exc)}

        # Resolve expert_grants when caller is an expert or supplies expert_id
        expert_id = req_params.get("expert_id") or (user_id if role == "expert" else None)
        grant_id = req_params.get("grant_id")
        grant: Optional[Dict[str, Any]] = None
        if expert_id is not None:
            try:
                grant = verify_expert_grant(
                    self.db,
                    tenant_id=tenant_id,
                    workspace_id=workspace_id,
                    expert_id=str(expert_id),
                    grant_id=str(grant_id) if grant_id else None,
                )
            except ForbiddenError as exc:
                return 403, {"error": "forbidden", "message": str(exc)}

        dispatch = {
            "voc.get_overview": self._cap_get_overview,
            "voc.list_findings": self._cap_list_findings,
            "voc.get_product_health": self._cap_get_product_health,
            "voc.compare_competitors": self._cap_compare_competitors,
            "voc.query_voices": self._cap_query_voices,
            "voc.get_nps_report": self._cap_get_nps_report,
            "voc.get_risk_alerts": self._cap_get_risk_alerts,
            "voc.get_effect_review": self._cap_get_effect_review,
            "voc.get_report": self._cap_get_report,
        }

        try:
            payload = dispatch[capability_name](tenant_id, workspace_id, req_params)
        except QuotaExceededError as exc:
            return 429, {
                "error": "quota_exceeded",
                "message": str(exc),
                "query_count": exc.query_count,
                "daily_limit": exc.daily_limit,
            }

        if grant is not None:
            scope = dict(grant)
            if req_params.get("requested_scope_ref_id"):
                scope["requested_scope_ref_id"] = req_params["requested_scope_ref_id"]
            elif req_params.get("product_id"):
                scope["requested_scope_ref_id"] = req_params["product_id"]
            elif req_params.get("theme_id"):
                scope["requested_scope_ref_id"] = req_params["theme_id"]
            try:
                payload = serialize_for_expert(
                    payload,
                    grant_level=int(grant["level"]),
                    scope=scope,
                    db=self.db,
                )
            except ForbiddenError as exc:
                return 403, {"error": "forbidden", "message": str(exc)}
        else:
            write_audit_log(
                self.db,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                actor_id=user_id,
                actor_type="user",
                action=capability_name,
                resource_type="voc_capability",
                status="allowed",
            )

        return 200, payload

    # ------------------------------------------------------------------
    # Workbench report helpers
    # ------------------------------------------------------------------

    def _build_freshness(
        self, tenant_id: str, workspace_id: str, lineage_ctx: Mapping[str, Any]
    ) -> Dict[str, Any]:
        real_only = lineage_ctx.get("active_mode") == "real_only"
        cal_doms = sorted(lineage_ctx.get("calibrated_domains") or frozenset()) if real_only else []
        cal_codes = sorted(lineage_ctx.get("calibrated_codes") or frozenset()) if real_only else []
        return build_data_freshness(
            self.db,
            tenant_id,
            workspace_id,
            exclude_domains=cal_doms,
            exclude_codes=cal_codes,
        )

    def _get_expert_auth(self, tenant_id: str, workspace_id: str) -> Dict[str, Any]:
        rows = self.db.tenant_select(
            "workspace_expert_auth", tenant_id=tenant_id, workspace_id=workspace_id, limit=1
        )
        if not rows:
            return {
                "l1_summary": True,
                "l2_quotes_metrics": True,
                "l3_product_matrix": True,
                "l4_auto_effect_sync": True,
                "updated_at": None,
            }
        r = rows[0]
        return {
            "l1_summary": bool(int(r.get("l1_summary", 1))),
            "l2_quotes_metrics": bool(int(r.get("l2_quotes_metrics", 1))),
            "l3_product_matrix": bool(int(r.get("l3_product_matrix", 1))),
            "l4_auto_effect_sync": bool(int(r.get("l4_auto_effect_sync", 1))),
            "updated_at": r.get("updated_at"),
        }

    def _save_expert_auth(
        self, tenant_id: str, workspace_id: str, user_id: str, params: Mapping[str, Any]
    ) -> Dict[str, Any]:
        cur = self._get_expert_auth(tenant_id, workspace_id)
        l1 = int(bool(params["l1_summary"])) if "l1_summary" in params else int(cur["l1_summary"])
        l2 = int(bool(params["l2_quotes_metrics"])) if "l2_quotes_metrics" in params else int(cur["l2_quotes_metrics"])
        l3 = int(bool(params["l3_product_matrix"])) if "l3_product_matrix" in params else int(cur["l3_product_matrix"])
        l4 = int(bool(params["l4_auto_effect_sync"])) if "l4_auto_effect_sync" in params else int(cur["l4_auto_effect_sync"])
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.db.transaction():
            self.db.execute(
                """
                INSERT INTO workspace_expert_auth (
                    tenant_id, workspace_id, l1_summary, l2_quotes_metrics,
                    l3_product_matrix, l4_auto_effect_sync, updated_by, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(tenant_id, workspace_id) DO UPDATE SET
                    l1_summary = excluded.l1_summary,
                    l2_quotes_metrics = excluded.l2_quotes_metrics,
                    l3_product_matrix = excluded.l3_product_matrix,
                    l4_auto_effect_sync = excluded.l4_auto_effect_sync,
                    updated_by = excluded.updated_by,
                    updated_at = excluded.updated_at
                """,
                (tenant_id, workspace_id, l1, l2, l3, l4, user_id, ts),
            )
        write_audit_log(
            self.db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            actor_id=user_id,
            actor_type="user",
            action="expert_auth.update",
            resource_type="workspace_expert_auth",
            resource_id=workspace_id,
            status="allowed",
            details={"l1": bool(l1), "l2": bool(l2), "l3": bool(l3), "l4": bool(l4)},
        )
        return self._get_expert_auth(tenant_id, workspace_id)

    def _product_tables(
        self,
        tenant_id: str,
        workspace_id: str,
        *,
        params: Optional[Mapping[str, Any]] = None,
        data_mode: str = "real_only",
    ) -> Tuple[List[Dict[str, Any]], ...]:
        products = self.db.tenant_select("monitored_products", tenant_id=tenant_id, workspace_id=workspace_id)
        raw_voices = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
        eff_params = dict(params or {})
        if data_mode and "data_mode" not in eff_params:
            eff_params["data_mode"] = data_mode
        lineage_ctx = self._lineage_ctx(eff_params, raw_voices)
        voices = apply_data_mode_to_voices(raw_voices, lineage_ctx)
        labels = self.db.tenant_select("label_results", tenant_id=tenant_id, workspace_id=workspace_id)
        themes = self.db.tenant_select("theme_trees", tenant_id=tenant_id, workspace_id=workspace_id)
        actions = self.db.tenant_select("action_items", tenant_id=tenant_id, workspace_id=workspace_id)
        return (products, voices, labels, themes, actions)

    def _report_payload_from_workspace(
        self,
        tenant_id: str,
        workspace_id: str,
        template_code: int,
        base: Mapping[str, Any],
    ) -> Dict[str, Any]:
        """Fill report inputs cleanly from workspace data obeying all 8 PRD 6.3 hard-block checks."""
        payload: Dict[str, Any] = dict(base)
        raw_voices = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
        lineage_ctx = self._lineage_ctx(base, raw_voices)
        mode_raw_voices = apply_data_mode_to_voices(raw_voices, lineage_ctx)
        slice_filters = _parse_slice_filters(base)
        # Stage 1-13: Report #4 defaults to 30-day rolling window per PRD unless caller passed an explicit window
        explicit_window_param = "window_days" in base and base.get("window_days") not in (None, "")
        r4_window_fallback = False
        if template_code == 4 and not explicit_window_param and slice_filters.get("window_days") is None:
            v30, _ = filter_voices(mode_raw_voices, **{**slice_filters, "window_days": 30})
            own_ids_tmp = {
                str(p["product_id"])
                for p in self.db.tenant_select("monitored_products", tenant_id=tenant_id, workspace_id=workspace_id)
                if int(p["is_own_product"]) == 1
            }
            v30_own = [v for v in v30 if str(v.get("product_id")) in own_ids_tmp and str(v.get("source_domain") or "review").lower() == "review"]
            v30_comp = [v for v in v30 if str(v.get("product_id")) not in own_ids_tmp and str(v.get("source_domain") or "review").lower() == "review"]
            if len(v30_own) >= 1 and len(v30_comp) >= 1 and (len(v30_own) + len(v30_comp)) >= 10:
                slice_filters["window_days"] = 30
                voices = v30
            else:
                voices, _ = filter_voices(mode_raw_voices, **slice_filters)
                r4_window_fallback = True
        else:
            voices, _ = filter_voices(mode_raw_voices, **slice_filters)
        labels = self.db.tenant_select("label_results", tenant_id=tenant_id, workspace_id=workspace_id)
        products = self.db.tenant_select("monitored_products", tenant_id=tenant_id, workspace_id=workspace_id)
        themes = self.db.tenant_select("theme_trees", tenant_id=tenant_id, workspace_id=workspace_id)
        theme_names = {
            **{tid: str(t["name_cn"]) for tid, t in _CORE_THEMES_BY_ID.items()},
            **{str(t["theme_id"]): str(t["name_cn"]) for t in themes},
        }
        prod_by_id = {str(p["product_id"]): p for p in products}
        own_ids = {str(p["product_id"]) for p in products if int(p["is_own_product"]) == 1}
        comp_ids = {str(p["product_id"]) for p in products if int(p["is_own_product"]) == 0}
        own_pid = next(iter(sorted(own_ids)), "workspace_overall")

        payload.setdefault("object_id", own_pid)
        if slice_filters.get("window_days"):
            payload.setdefault("time_window", f"近 {slice_filters['window_days']} 天")
        else:
            payload.setdefault("time_window", "全部时间")
        if template_code == 4 and r4_window_fallback:
            payload.setdefault("title", f"{REPORT_TEMPLATES[4]['name_cn']}（近 30 天样本不足 · 已扩至全部时间）")

        tier_str = str(base.get("tier") or "标准").strip()
        tier_cfg = REPORT_TIER_SPECS.get(
            {"standard": "标准", "deep": "深度", "full": "全量"}.get(tier_str.lower(), tier_str),
            REPORT_TIER_SPECS["标准"],
        )
        max_tier_comps = int(tier_cfg.get("max_competitors") or 3)
        max_tier_quotes = int(tier_cfg.get("max_quotes") or 15)

        own_voices = [v for v in voices if str(v.get("product_id")) in own_ids]
        comp_voices_all = [v for v in voices if str(v.get("product_id")) in comp_ids]
        # Stage 1-4 (Scheme A): ALL report tiers compute competitor medians across ALL valid competitors
        # so Overview / Product Detail / Reports share identical `高于 / 低于竞品` direction, while tier
        # caps the displayed competitor rankings & sampled competitor quotes (3 / 6 / 10).
        comp_pub_counts: Counter = Counter(
            str(v.get("product_id"))
            for v in comp_voices_all
            if str(v.get("source_domain") or "review").lower() == "review"
        )
        all_comp_ids_list = sorted(
            [cpid for cpid in comp_ids if comp_pub_counts.get(cpid, 0) > 0] or list(comp_ids),
            key=lambda cpid: (-comp_pub_counts.get(cpid, 0), cpid),
        )
        scoped_comp_ids_list = all_comp_ids_list[:max_tier_comps]
        scoped_comp_ids = set(scoped_comp_ids_list)
        comp_voices = [v for v in comp_voices_all if str(v.get("product_id")) in scoped_comp_ids]
        own_vids = {str(v["voice_id"]) for v in own_voices}
        own_pub_reviews = [v for v in own_voices if str(v.get("source_domain") or "review").lower() == "review"]
        comp_pub_reviews = [v for v in comp_voices if str(v.get("source_domain") or "review").lower() == "review"]
        all_comp_pub_reviews = [
            v for v in comp_voices_all if str(v.get("source_domain") or "review").lower() == "review"
        ]

        extra_disclaimers = list(payload.get("extra_disclaimers") or [])
        scope_parts: List[str] = []
        if slice_filters.get("window_days"):
            scope_parts.append(f"近 {slice_filters['window_days']} 天")
        if slice_filters.get("country_code"):
            scope_parts.append(f"{slice_filters['country_code']} 站")
        if slice_filters.get("source_domain"):
            scope_parts.append(localize_domain(str(slice_filters["source_domain"])))
        if scope_parts:
            extra_disclaimers.append(f"报告筛选范围：{' · '.join(scope_parts)}")

        freshness = self._build_freshness(tenant_id, workspace_id, lineage_ctx)
        if freshness.get("is_stale"):
            stale_sources = freshness.get("stale_sources") or []
            stale_names = "、".join(
                str(s.get("name_cn") or s.get("platform")) for s in stale_sources
            )
            stale_doms = freshness.get("stale_domains") or {}
            impact_labels: List[str] = []
            if any(d in stale_doms for d in ("service_ticket", "buyer_message", "seller_feedback")) or any(
                "zendesk" in str(s.get("platform") or "").lower() or "edesk" in str(s.get("platform") or "").lower() or "工单" in str(s.get("name_cn") or "")
                for s in stale_sources
            ):
                impact_labels.append("客服工单")
            if any(d in stale_doms for d in ("return", "order", "fulfillment")) or any(
                "shopify" in str(s.get("platform") or "").lower() or "退货" in str(s.get("name_cn") or "")
                for s in stale_sources
            ):
                impact_labels.append("退货与订单")
            impact_cn = "、".join(impact_labels) if impact_labels else "已连接渠道"
            extra_disclaimers.append(f"数据新鲜度提示：{stale_names} 存在滞后未同步，相关{impact_cn}结论可能滞后。")
        if _parse_bool(base.get("include_unconnected_plan")):
            extra_disclaimers.append(
                "待接入场景规划：物流与包装破损（待接承运商履约明细）、站内问答与售前顾虑（待接问答采集）、AI 搜索口碑可见度（待配平台跑测）。未接入能力不混入已验证统计。"
            )
        raw_snippets = base.get("saved_snippets")
        if isinstance(raw_snippets, list) and raw_snippets:
            for sn in raw_snippets[:5]:
                if isinstance(sn, Mapping) and str(sn.get("title") or "").strip():
                    safe_sn_title, _ = redact_pii(str(sn.get("title")))
                    safe_sn_sum, _ = redact_pii(str(sn.get("summary") or ""))
                    extra_disclaimers.append(
                        f"查数引用素材：{safe_sn_title}" + (f"（{safe_sn_sum}）" if safe_sn_sum else "")
                    )
        if extra_disclaimers:
            payload["extra_disclaimers"] = extra_disclaimers

        hashes = [v.get("dedup_hash") for v in voices if v.get("dedup_hash")]
        dup_rate = (1 - len(set(hashes)) / len(hashes)) if hashes else 0.0
        payload.setdefault(
            "dataset_stats",
            {
                "sample_size": len(voices),
                "duplicate_rate": round(dup_rate, 4),
                "max_time_gap_days": 1.0,
                "rule_counted_labels": sum(
                    1
                    for lb in labels
                    if lb.get("label_method") == "rule" and int(lb.get("is_countable") or 0) == 1
                ),
                "denominator_mismatch": False,
            },
        )

        # Own-only unique labeled voices for Section 2 (PRD 6.3 Check #1: NEVER mix competitor samples!)
        own_countable_labels = [
            lb for lb in countable_labels(labels) if str(lb.get("voice_id")) in own_vids
        ]
        own_unique_labeled_vids = {str(lb["voice_id"]) for lb in own_countable_labels}
        own_unique_den = max(1, len(own_unique_labeled_vids))

        own_ch_counts: Counter = Counter(str(v.get("source_domain") or "review").lower() for v in own_voices)
        own_ch_breakdown = [
            {"domain": d, "label_cn": localize_domain(d), "count": c}
            for d, c in sorted(own_ch_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]
        payload.setdefault(
            "section2_meta",
            {
                "own_total_samples": len(own_voices),
                "own_unique_labeled_samples": len(own_unique_labeled_vids),
                "own_public_review_samples": len(own_pub_reviews),
                "channel_breakdown": own_ch_breakdown,
                "caliber_note": "本段核心指标严格基于本品去重已打标样本计算，绝不混入竞品样本",
            },
        )
        payload["expected_own_denominator"] = len(own_unique_labeled_vids) if own_unique_labeled_vids else len(own_voices)
        payload["expected_own_public_samples"] = len([v for v in own_pub_reviews if v.get("rating") is not None])
        payload["total_workspace_samples"] = len(voices)

        # Enrich quotes with template-specific stratified sampling + full metadata + 5-rule validated zh (PRD 6.3 Check #7 + P1-03)
        if "quotes" not in payload:
            quote_pool = own_voices if own_voices else voices
            p0_vids_set = {
                str(lb["voice_id"])
                for lb in own_countable_labels
                if str(lb["theme_id"]) in P0_HARDWARE_SAFETY_THEME_IDS and str(lb.get("sentiment") or "").lower() != "positive"
            }
            own_pos_vids_set = {
                str(lb["voice_id"])
                for lb in own_countable_labels
                if str(lb.get("sentiment") or "").lower() == "positive"
                and str(lb["theme_id"]) not in GENERIC_EMOTION_THEMES
            }
            all_countable_lbls = countable_labels(labels)
            comp_neg_vids_set = {
                str(lb["voice_id"])
                for lb in all_countable_lbls
                if str(lb.get("sentiment") or "").lower() == "negative"
            }
            social_voices_all = [v for v in voices if str(v.get("source_domain") or "").lower() == "social"]
            soc_neg_vids = {
                str(lb["voice_id"])
                for lb in all_countable_lbls
                if str(lb.get("sentiment") or "").lower() == "negative"
            }
            own_private_voices = [
                v for v in own_voices if str(v.get("source_domain") or "review").lower() not in PUBLIC_SOURCE_DOMAINS
            ]

            def _has_valid_zh(v_item: Mapping[str, Any]) -> bool:
                orig_v = str(v_item.get("content_redacted") or "").strip()
                zh_v = str(v_item.get("translated_zh") or "").strip()
                ok, _ = validate_translation_zh(orig_v, zh_v)
                return ok

            def _sort_pool(pool: Sequence[Mapping[str, Any]], *, prefer_high: bool = False) -> List[Mapping[str, Any]]:
                return sorted(
                    pool,
                    key=lambda v: (
                        0 if _has_valid_zh(v) else 1,
                        -(float(v["rating"]) if v.get("rating") is not None else 3.0)
                        if prefer_high
                        else (float(v["rating"]) if v.get("rating") is not None else 2.5),
                        str(v.get("occurred_at") or ""),
                        str(v.get("voice_id") or ""),
                    ),
                )

            def _round_robin_by_key(pool: Sequence[Mapping[str, Any]], key_fn, limit_n: int) -> List[Mapping[str, Any]]:
                buckets: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
                for item in pool:
                    buckets[str(key_fn(item))].append(item)
                keys = sorted(buckets.keys(), key=lambda k: (-len(buckets[k]), k))
                picked_rr: List[Mapping[str, Any]] = []
                idx_rr = 0
                while len(picked_rr) < limit_n:
                    progressed = False
                    for k in keys:
                        if idx_rr < len(buckets[k]):
                            picked_rr.append(buckets[k][idx_rr])
                            progressed = True
                            if len(picked_rr) >= limit_n:
                                break
                    if not progressed:
                        break
                    idx_rr += 1
                return picked_rr

            def _merge_buckets(buckets: Sequence[Sequence[Mapping[str, Any]]], cap_n: int) -> List[Mapping[str, Any]]:
                out_q: List[Mapping[str, Any]] = []
                seen_qids: Set[str] = set()
                for b in buckets:
                    for item_v in b:
                        vid_q = str(item_v["voice_id"])
                        if vid_q not in seen_qids:
                            seen_qids.add(vid_q)
                            out_q.append(item_v)
                            if len(out_q) >= cap_n:
                                return out_q
                return out_q

            target_n = max(max_tier_quotes, 40)
            if template_code == 1:
                # #1 New Product Opportunity: competitor pains + own pains + high-signal improvement ideas
                comp_pain = _round_robin_by_key(
                    _sort_pool([v for v in comp_pub_reviews if (v.get("rating") is not None and float(v["rating"]) <= 2.0) or str(v["voice_id"]) in comp_neg_vids_set]),
                    lambda v: str(v.get("product_id") or ""),
                    6,
                )
                own_pain = _sort_pool([v for v in own_pub_reviews if v.get("rating") is not None and float(v["rating"]) <= 2.0 and str(v["voice_id"]) not in p0_vids_set])[:5]
                own_mid = _sort_pool([v for v in own_pub_reviews if v.get("rating") is not None and float(v["rating"]) == 3.0])[:4]
                ordered_q = _merge_buckets((comp_pain, own_pain, own_mid, _sort_pool(quote_pool)), target_n)
            elif template_code == 2:
                # #2 Country/Site Expansion: stratified across multiple countries (US/DE/FR/UK/CA/ES/IT/JP...)
                multi_neg = _round_robin_by_key(
                    _sort_pool([v for v in own_pub_reviews if v.get("rating") is not None and float(v["rating"]) <= 3.0]),
                    lambda v: str(v.get("country_code") or "US").upper(),
                    10,
                )
                multi_pos = _round_robin_by_key(
                    _sort_pool([v for v in own_pub_reviews if v.get("rating") is not None and float(v["rating"]) >= 4.0], prefer_high=True),
                    lambda v: str(v.get("country_code") or "US").upper(),
                    5,
                )
                ordered_q = _merge_buckets((multi_neg, multi_pos, _sort_pool(own_pub_reviews), _sort_pool(quote_pool)), target_n)
            elif template_code == 3:
                # #3 Monthly NPS: P0 safety + own detractors + own promoters + competitor contrast
                p0_q = _sort_pool([v for v in own_voices if str(v["voice_id"]) in p0_vids_set])[:3]
                det_q = _sort_pool([v for v in own_voices if v.get("rating") is not None and float(v["rating"]) <= 2.0 and str(v["voice_id"]) not in p0_vids_set])[:6]
                pro_q = _sort_pool([v for v in own_voices if v.get("rating") is not None and float(v["rating"]) >= 4.5], prefer_high=True)[:4]
                comp_q = _round_robin_by_key(_sort_pool([v for v in comp_pub_reviews if v.get("rating") is not None]), lambda v: str(v.get("product_id") or ""), 2)
                ordered_q = _merge_buckets((p0_q, det_q, pro_q, comp_q, _sort_pool(quote_pool)), target_n)
            elif template_code == 4:
                # #4 Competitor Weekly Dynamics: MAJORITY competitor quotes (neg + pos across competitors) + own contrast
                comp_neg_q = _round_robin_by_key(
                    _sort_pool([v for v in comp_pub_reviews if v.get("rating") is not None and float(v["rating"]) <= 2.0]),
                    lambda v: str(v.get("product_id") or ""),
                    9,
                )
                comp_pos_q = _round_robin_by_key(
                    _sort_pool([v for v in comp_pub_reviews if v.get("rating") is not None and float(v["rating"]) >= 4.5], prefer_high=True),
                    lambda v: str(v.get("product_id") or ""),
                    3,
                )
                own_contrast = _sort_pool([v for v in own_pub_reviews if v.get("rating") is not None and float(v["rating"]) <= 2.0])[:3]
                ordered_q = _merge_buckets((comp_neg_q, comp_pos_q, own_contrast, _sort_pool(comp_pub_reviews), _sort_pool(quote_pool)), target_n)
            elif template_code == 5:
                # #5 Selling Point Matrix & Listing Pack: own pure-advantage 5★ praise + competitor pain contrast + expectation gaps
                own_praise = _sort_pool(
                    [v for v in own_pub_reviews if v.get("rating") is not None and float(v["rating"]) >= 4.5 and str(v["voice_id"]) in own_pos_vids_set],
                    prefer_high=True,
                )[:7]
                comp_pain_5 = _round_robin_by_key(
                    _sort_pool([v for v in comp_pub_reviews if v.get("rating") is not None and float(v["rating"]) <= 2.0]),
                    lambda v: str(v.get("product_id") or ""),
                    5,
                )
                own_gap_5 = _sort_pool([v for v in own_pub_reviews if v.get("rating") is not None and float(v["rating"]) in (2.0, 3.0)])[:3]
                ordered_q = _merge_buckets((own_praise, comp_pain_5, own_gap_5, _sort_pool(own_pub_reviews, prefer_high=True), _sort_pool(quote_pool)), target_n)
            elif template_code == 6:
                # #6 Brand Mindshare & Social Sentiment: PRIMARILY social/Reddit posts (unrated social MUST NOT lose to 1★ reviews!)
                soc_neg = sorted(
                    [v for v in social_voices_all if str(v["voice_id"]) in soc_neg_vids],
                    key=lambda v: (0 if _has_valid_zh(v) else 1, -len(str(v.get("content_redacted") or "")), str(v.get("voice_id") or "")),
                )[:6]
                soc_other = sorted(
                    [v for v in social_voices_all if str(v["voice_id"]) not in soc_neg_vids],
                    key=lambda v: (0 if _has_valid_zh(v) else 1, -len(str(v.get("content_redacted") or "")), str(v.get("voice_id") or "")),
                )[:5]
                own_pub_6 = _sort_pool(own_pub_reviews, prefer_high=True)[:2]
                comp_pub_6 = _round_robin_by_key(_sort_pool(comp_pub_reviews), lambda v: str(v.get("product_id") or ""), 2)
                ordered_q = _merge_buckets((soc_neg, soc_other, own_pub_6, comp_pub_6, _sort_pool(social_voices_all), _sort_pool(quote_pool)), target_n)
            elif template_code == 7:
                # #7 Quality Event & Monthly Review: P0 hardware safety + private Zendesk/return tickets + own 1★ quality reviews
                p0_q7 = _sort_pool([v for v in own_voices if str(v["voice_id"]) in p0_vids_set])[:4]
                priv_q7 = sorted(
                    [v for v in own_private_voices if str(v["voice_id"]) not in p0_vids_set],
                    key=lambda v: (0 if _has_valid_zh(v) else 1, 0 if str(v["voice_id"]) in soc_neg_vids else 1, str(v.get("occurred_at") or ""), str(v.get("voice_id") or "")),
                )[:6]
                pub_1s_q7 = _sort_pool([v for v in own_pub_reviews if v.get("rating") is not None and float(v["rating"]) <= 1.5 and str(v["voice_id"]) not in p0_vids_set])[:5]
                ordered_q = _merge_buckets((p0_q7, priv_q7, pub_1s_q7, _sort_pool(own_private_voices), _sort_pool(quote_pool)), target_n)
            else:
                ordered_q = _sort_pool(quote_pool)[:target_n]

            enriched_q: List[Dict[str, Any]] = []
            for v in ordered_q:
                pid_v = str(v.get("product_id") or "")
                prod_obj = prod_by_id.get(pid_v) or {}
                is_own_v = int(prod_obj.get("is_own_product") or (1 if pid_v in own_ids else 0)) == 1
                dom_v = str(v.get("source_domain") or "review").lower()
                raw_txt, _ = redact_pii(str(v.get("content_redacted") or ""))
                zh_txt = str(v.get("translated_zh") or "").replace("\\n", "\n").strip()
                if "【中文要点】" in zh_txt or "【译文生成中】" in zh_txt:
                    zh_txt = ""
                if not zh_txt and has_chinese_chars(raw_txt):
                    zh_txt = raw_txt
                elif zh_txt:
                    zh_txt, _ = redact_pii(zh_txt)
                prod_title_str = str(prod_obj.get("title") or ("本品" if is_own_v else "竞品"))
                enriched_q.append(
                    {
                        "voice_id": v["voice_id"],
                        "product_id": pid_v,
                        "product_title": prod_title_str,
                        "product_label": f"本品 · {prod_title_str}" if is_own_v else f"竞品 · {prod_title_str}",
                        "is_own": is_own_v,
                        "source_domain": dom_v,
                        "source_domain_cn": localize_domain(dom_v),
                        "country_code": str(v.get("country_code") or "US").upper(),
                        "occurred_at": str(v.get("occurred_at") or "")[:10] or "未记录日期",
                        "rating": int(round(float(v["rating"]))) if v.get("rating") is not None else None,
                        "unrated_label": None if v.get("rating") is not None else "无星级渠道",
                        "content_redacted": raw_txt,
                        "translated_zh": zh_txt,
                        "zh": zh_txt,
                    }
                )
            payload["quotes"] = enriched_q

        # Own-only unique-voice theme statistics for Section 3
        if "themes" not in payload and own_countable_labels:
            t_all: Dict[str, Set[str]] = defaultdict(set)
            t_neg: Dict[str, Set[str]] = defaultdict(set)
            t_pos: Dict[str, Set[str]] = defaultdict(set)
            for lb in own_countable_labels:
                tid = str(lb["theme_id"])
                vid = str(lb["voice_id"])
                t_all[tid].add(vid)
                s_lb = str(lb.get("sentiment") or "").lower()
                if s_lb == "negative":
                    t_neg[tid].add(vid)
                elif s_lb == "positive":
                    t_pos[tid].add(vid)
            payload["themes"] = [
                {
                    "theme_id": tid,
                    "name_cn": theme_risk_name(tid, theme_names.get(tid, tid)),
                    "neutral_name_cn": theme_names.get(tid, tid),
                    "is_safety": tid in P0_HARDWARE_SAFETY_THEME_IDS and len(t_neg[tid]) > 0,
                    "volume": len(vids),
                    "negative_count": len(t_neg[tid]),
                    "positive_count": len(t_pos[tid]),
                    "denominator": own_unique_den,
                }
                for tid, vids in t_all.items()
            ]
            if any(t["is_safety"] or (t["negative_count"] / own_unique_den) >= 0.05 for t in payload["themes"]):
                payload["has_p0_or_high_risk"] = True

        # PRD 6.3 Check #4 + Stage 1-4 (Scheme A): Section 4 competitor median uses ALL valid competitors
        # across every tier so Overview / Product Detail / Reports never flip direction, while tier caps displayed detail rows.
        if "competitor_benchmark" not in payload:
            own_pub_r = [float(v["rating"]) for v in own_pub_reviews if v.get("rating") is not None]
            comp_prod_avg_ratings: List[float] = []
            comp_pub_rated_total = 0
            for cpid in all_comp_ids_list:
                cr = [float(v["rating"]) for v in all_comp_pub_reviews if str(v.get("product_id")) == cpid and v.get("rating") is not None]
                if cr:
                    comp_pub_rated_total += len(cr)
                    comp_prod_avg_ratings.append(sum(cr) / len(cr))
            comp_pub_vid_set = {str(v["voice_id"]) for v in all_comp_pub_reviews}
            comp_pub_labeled_vids = {
                str(lb["voice_id"])
                for lb in countable_labels(labels)
                if str(lb["voice_id"]) in comp_pub_vid_set
            }
            comp_rating_med = round(float(statistics.median(comp_prod_avg_ratings)), 2) if comp_prod_avg_ratings else None
            displayed_comp_n = min(max_tier_comps, len(comp_prod_avg_ratings))
            comp_samples_display = (
                f"全量公开评论 {comp_pub_rated_total}（已打标 {len(comp_pub_labeled_vids)}）"
                if comp_pub_labeled_vids and len(comp_pub_labeled_vids) != comp_pub_rated_total
                else comp_pub_rated_total
            )
            payload["competitor_benchmark"] = {
                "对标口径": f"公开评论同口径 · 全量有效竞品中位数（{len(comp_prod_avg_ratings)} 款算中位 · {tier_cfg['label_cn']}档展开前 {displayed_comp_n} 款明细）",
                "基准统计方式": "竞品中位数（全量有效竞品）",
                "本品公开星级": round(sum(own_pub_r) / len(own_pub_r), 2) if own_pub_r else None,
                "竞品星级中位": comp_rating_med,
                "本品样本数": len(own_pub_r),
                "本品全渠道已打标数": len(own_unique_labeled_vids),
                "竞品样本数": comp_samples_display,
                "有效对标竞品数": len(comp_prod_avg_ratings),
                "本档展开竞品明细数": displayed_comp_n,
            }

        # Populate template-specific Section 3 deep analysis modules (PRD 5.6)
        if "template_deep_module" not in payload:
            if template_code == 6:
                # Report #6: Brand Mindshare & Social Sentiment Monthly (volume, brand keywords, controversy, comp mindshare)
                social_voices = [v for v in voices if str(v.get("source_domain") or "").lower() == "social"]
                soc_vids = {str(v["voice_id"]) for v in social_voices}
                soc_by_plat = Counter(str(v.get("platform") or "reddit").lower() for v in social_voices)
                soc_theme_all: Dict[str, Set[str]] = defaultdict(set)
                soc_theme_neg: Dict[str, Set[str]] = defaultdict(set)
                soc_theme_pos: Dict[str, Set[str]] = defaultdict(set)
                for lb in countable_labels(labels):
                    vid = str(lb["voice_id"])
                    if vid not in soc_vids:
                        continue
                    tid = str(lb["theme_id"])
                    soc_theme_all[tid].add(vid)
                    if str(lb.get("sentiment") or "").lower() == "negative":
                        soc_theme_neg[tid].add(vid)
                    elif str(lb.get("sentiment") or "").lower() == "positive":
                        soc_theme_pos[tid].add(vid)
                controversy_topics = [
                    {
                        "theme_id": tid,
                        "theme_name": theme_names.get(tid, tid),
                        "mentions": len(vids),
                        "positive": len(soc_theme_pos[tid]),
                        "negative": len(soc_theme_neg[tid]),
                    }
                    for tid, vids in sorted(soc_theme_all.items(), key=lambda kv: (-len(soc_theme_neg[kv[0]]), -len(kv[1])))[:5]
                ]
                brand_assoc_concrete = [
                    {
                        "theme_id": tid,
                        "keyword_cn": positive_theme_label(tid, theme_names.get(tid, tid)),
                        "positive_mentions": len(soc_theme_pos[tid]),
                        "total_mentions": len(vids),
                    }
                    for tid, vids in sorted(soc_theme_all.items(), key=lambda kv: (-len(soc_theme_pos[kv[0]]), -len(kv[1])))
                    if len(soc_theme_pos[tid]) > 0 and tid not in GENERIC_EMOTION_THEMES
                ][:6]
                brand_assoc = brand_assoc_concrete or [
                    {
                        "theme_id": tid,
                        "keyword_cn": positive_theme_label(tid, theme_names.get(tid, tid)),
                        "positive_mentions": len(soc_theme_pos[tid]),
                        "total_mentions": len(vids),
                    }
                    for tid, vids in sorted(soc_theme_all.items(), key=lambda kv: (-len(soc_theme_pos[kv[0]]), -len(kv[1])))[:6]
                    if len(soc_theme_pos[tid]) > 0
                ]
                payload["template_deep_module"] = {
                    "module_title": "站外社媒声量、高频讨论主题与争议焦点拆解",
                    "social_total_posts": len(social_voices),
                    "platform_distribution": [
                        {"platform": p, "count": c} for p, c in soc_by_plat.most_common()
                    ],
                    "brand_association_keywords": brand_assoc,
                    "controversy_topics": controversy_topics,
                    "competitor_mindshare_note": f"基于 {len(social_voices)} 条站外社区讨论与全量 {len(all_comp_ids_list)} 款对标竞品公开口碑联动对比",
                }
                if social_voices:
                    soc_neg_cnt = len({vid for vids in soc_theme_neg.values() for vid in vids})
                    payload.setdefault("numerator", soc_neg_cnt)
                    payload.setdefault("denominator", max(1, len(social_voices)))
                    payload.setdefault("primary_caliber", "own_social_unique_voices")
                    payload.setdefault("primary_metric_label", "站外社媒负面讨论占比")
                    top_soc_name = controversy_topics[0]["theme_name"] if controversy_topics else "综合口碑"
                    top_kw_name = brand_assoc[0]["keyword_cn"] if brand_assoc else "核心体验"
                    payload.setdefault(
                        "summary",
                        f"本期共监测站外社区讨论 {len(social_voices)} 条，其中争议/负面讨论 {soc_neg_cnt} 条（{(soc_neg_cnt / max(1, len(social_voices))) * 100:.1f}%），"
                        f"社区首要争议焦点为「{top_soc_name}」，最高频正向联想为「{top_kw_name}」，同步对照本品 {len(own_pub_reviews)} 条公开评论与全量 {len(all_comp_ids_list)} 款竞品中位。",
                    )
                    if not payload.get("action_package"):
                        soc_actions: List[Dict[str, Any]] = []
                        if controversy_topics:
                            c0 = controversy_topics[0]
                            soc_actions.append(
                                {
                                    "title": f"社区争议回应与科普澄清：针对「{c0['theme_name']}」（社媒负面 {c0['negative']} 条）制作透明实测说明",
                                    "priority": "P1",
                                    "theme_id": c0["theme_id"],
                                    "handoff_target": "品牌增长与详情页专家",
                                }
                            )
                        if brand_assoc:
                            b0 = brand_assoc[0]
                            soc_actions.append(
                                {
                                    "title": f"放大社区正向品牌联想：围绕「{b0['keyword_cn']}」（正向提及 {b0['positive_mentions']} 条）扩展红人与口碑内容",
                                    "priority": "P2",
                                    "theme_id": b0["theme_id"],
                                    "handoff_target": "商品卖点与内容策划专家",
                                }
                            )
                        if soc_actions:
                            payload["action_package"] = soc_actions
            elif template_code == 2:
                # Report #2: Multi-site entry & expansion matrix
                by_cc: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
                for v in own_pub_reviews:
                    by_cc[str(v.get("country_code") or "US").upper()].append(v)
                site_rows = []
                for cc, vs in sorted(by_cc.items(), key=lambda kv: -len(kv[1])):
                    rs = [float(v["rating"]) for v in vs if v.get("rating") is not None]
                    neg_r = sum(1 for r in rs if r <= 2.0)
                    site_rows.append(
                        {
                            "country_code": cc,
                            "samples": len(vs),
                            "avg_rating": round(sum(rs) / len(rs), 2) if rs else None,
                            "negative_count": neg_r,
                            "negative_rate_pct": round((neg_r / len(rs)) * 100.0, 1) if len(rs) >= 10 else None,
                            "small_sample": len(vs) < 10,
                        }
                    )
                payload["template_deep_module"] = {
                    "module_title": "分站点口碑星级与差评差异矩阵",
                    "site_count": len(site_rows),
                    "sites": site_rows,
                }
                rated_pub_2 = [v for v in own_pub_reviews if v.get("rating") is not None]
                neg_pub_2 = sum(1 for v in rated_pub_2 if float(v["rating"]) <= 2.0)
                payload.setdefault("numerator", neg_pub_2)
                payload.setdefault("denominator", max(1, len(rated_pub_2)))
                payload.setdefault("primary_caliber", "own_rated_public_reviews")
                payload.setdefault("primary_metric_label", "跨站点公开评论 1–2★ 差评占比")
                qual_sites = [s for s in site_rows if not s["small_sample"] and s["negative_rate_pct"] is not None]
                worst_site = max(qual_sites, key=lambda s: float(s["negative_rate_pct"])) if qual_sites else (site_rows[0] if site_rows else None)
                best_site = min(qual_sites, key=lambda s: float(s["negative_rate_pct"])) if qual_sites else None
                if worst_site and not payload.get("summary"):
                    ws_rate = f"差评率 {worst_site['negative_rate_pct']:.1f}%" if worst_site["negative_rate_pct"] is not None else f"负面 {worst_site['negative_count']} 条"
                    bs_clause = (
                        f"，口碑最优高样本站点为 {best_site['country_code']}（{best_site['avg_rating']}★ / 差评率 {best_site['negative_rate_pct']:.1f}%）"
                        if best_site and best_site["country_code"] != worst_site["country_code"]
                        else ""
                    )
                    payload["summary"] = (
                        f"本期覆盖本品 {len(site_rows)} 个国家站点、共 {len(rated_pub_2)} 条含星级公开评论（全渠道去重已打标 {own_unique_den} 条），"
                        f"整体 1–2★ 差评 {neg_pub_2} 条（{(neg_pub_2 / max(1, len(rated_pub_2))) * 100:.1f}%）；"
                        f"需优先本地化整改的站点为 {worst_site['country_code']}（{worst_site['samples']} 条 · {ws_rate}）{bs_clause}。"
                    )
                if not payload.get("action_package") and site_rows:
                    site_actions: List[Dict[str, Any]] = []
                    for s_item in sorted(qual_sites, key=lambda s: -float(s["negative_rate_pct"] or 0.0))[:2]:
                        site_actions.append(
                            {
                                "title": f"{s_item['country_code']} 站本地化专项整改（{s_item['samples']} 条评论 · 均分 {s_item['avg_rating']}★ · 差评率 {s_item['negative_rate_pct']:.1f}%）",
                                "priority": "P1",
                                "handoff_target": "品牌增长与详情页专家",
                            }
                        )
                    small_sites_cnt = sum(1 for s in site_rows if s["small_sample"])
                    if small_sites_cnt > 0:
                        site_actions.append(
                            {
                                "title": f"针对 {small_sites_cnt} 个小样本新兴站点持续补采公开评论并验证本地电压/插头与说明书适配",
                                "priority": "P2",
                                "handoff_target": "产品研发与体验改良专家",
                            }
                        )
                    if site_actions:
                        payload["action_package"] = site_actions
            elif template_code == 4:
                # Report #4: Competitor dynamics & sentiment shifts (Scheme A: median on all valid comps, display top tier cap)
                all_comp_rows_4 = []
                for cpid in all_comp_ids_list:
                    c_vs = [v for v in all_comp_pub_reviews if str(v.get("product_id")) == cpid]
                    rs = [float(v["rating"]) for v in c_vs if v.get("rating") is not None]
                    neg_r = sum(1 for r in rs if r <= 2.0)
                    if rs:
                        all_comp_rows_4.append(
                            {
                                "product_id": cpid,
                                "title": str((prod_by_id.get(cpid) or {}).get("title") or cpid),
                                "samples": len(rs),
                                "avg_rating": round(sum(rs) / len(rs), 2),
                                "negative_rate_pct": round((neg_r / len(rs)) * 100.0, 1),
                            }
                        )
                all_comp_rows_4.sort(key=lambda x: (-x["negative_rate_pct"], -x["samples"]))
                comp_rows = [r for r in all_comp_rows_4 if r["product_id"] in scoped_comp_ids] or all_comp_rows_4[:max_tier_comps]
                payload["template_deep_module"] = {
                    "module_title": f"竞品公开口碑异动与反击窗口榜（{payload.get('time_window', '近 30 天')} · 全量 {len(all_comp_rows_4)} 款算中位 · {tier_cfg['label_cn']}档展示 {len(comp_rows[:max_tier_comps])} 款）",
                    "competitor_rankings": comp_rows[:max_tier_comps],
                }
                rated_pub_4 = [v for v in own_pub_reviews if v.get("rating") is not None]
                neg_pub_4 = sum(1 for v in rated_pub_4 if float(v["rating"]) <= 2.0)
                payload.setdefault("numerator", neg_pub_4)
                payload.setdefault("denominator", max(1, len(rated_pub_4)))
                payload.setdefault("primary_caliber", "own_rated_public_reviews")
                payload.setdefault("primary_metric_label", "本品公开评论 1–2★ 差评占比（竞品同口径基准）")
                if all_comp_rows_4 and not payload.get("summary"):
                    top_weak_comp = comp_rows[0] if comp_rows else all_comp_rows_4[0]
                    med_comp_neg = round(float(statistics.median([c["negative_rate_pct"] for c in all_comp_rows_4])), 1)
                    own_neg_pct_4 = round((neg_pub_4 / max(1, len(rated_pub_4))) * 100.0, 1)
                    fallback_clause = "（近 30 天样本不足，已自动扩至全部时间）" if r4_window_fallback else ""
                    payload["summary"] = (
                        f"本期（{payload.get('time_window', '近 30 天')}）{fallback_clause}基于本品 {len(rated_pub_4)} 条含星级公开评论"
                        f"（同期全渠道去重已打标 {own_unique_den} 条）对标 {len(all_comp_rows_4)} 款有效竞品公开评论，"
                        f"本品 1–2★ 差评率 {own_neg_pct_4:.1f}%（全量竞品中位 {med_comp_neg:.1f}%）；"
                        f"当前差评暴露最突出的竞品为「{top_weak_comp['title']}」（差评率 {top_weak_comp['negative_rate_pct']:.1f}% · 均分 {top_weak_comp['avg_rating']}★），形成差异化反击窗口。"
                    )
                if not payload.get("action_package") and comp_rows:
                    c_actions: List[Dict[str, Any]] = [
                        {
                            "title": f"针对竞品「{comp_rows[0]['title']}」高差评痛点（差评率 {comp_rows[0]['negative_rate_pct']:.1f}%）策划详情页对比表与实测视频",
                            "priority": "P1",
                            "handoff_target": "商品卖点与内容策划专家",
                        }
                    ]
                    if len(comp_rows) >= 2:
                        c_actions.append(
                            {
                                "title": f"追踪竞品「{comp_rows[1]['title']}」近期差评动向（{comp_rows[1]['negative_rate_pct']:.1f}%）并布局防御性对比关键词",
                                "priority": "P2",
                                "handoff_target": "品牌增长与详情页专家",
                            }
                        )
                    payload["action_package"] = c_actions
            elif template_code == 5:
                # Report #5 (PRD §5.6): Pure Selling Point Matrix & Listing Pack from own + competitor public reviews
                own_pub_vids = {str(v["voice_id"]) for v in own_pub_reviews}
                own_pub_lbls = [lb for lb in own_countable_labels if str(lb["voice_id"]) in own_pub_vids]
                own_pub_labeled_n = max(1, len({str(lb["voice_id"]) for lb in own_pub_lbls}))
                pub_t_pos: Dict[str, Set[str]] = defaultdict(set)
                pub_t_neg: Dict[str, Set[str]] = defaultdict(set)
                pub_t_neu: Dict[str, Set[str]] = defaultdict(set)
                for lb in own_pub_lbls:
                    tid_5 = str(lb["theme_id"])
                    vid_5 = str(lb["voice_id"])
                    s_5 = str(lb.get("sentiment") or "neutral").lower()
                    if s_5 == "positive":
                        pub_t_pos[tid_5].add(vid_5)
                    elif s_5 == "negative":
                        pub_t_neg[tid_5].add(vid_5)
                    else:
                        pub_t_neu[tid_5].add(vid_5)
                # Stage 1-4 (Scheme A): Compute competitor public-review medians across ALL valid competitors
                # so Overview / Product Detail / Report #5 NEVER contradict on `高于 / 低于竞品` direction!
                comp_pub_lbls_by_prod: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
                comp_vid_to_pid = {str(v["voice_id"]): str(v["product_id"]) for v in all_comp_pub_reviews}
                for lb in countable_labels(labels):
                    cpid_5 = comp_vid_to_pid.get(str(lb["voice_id"]))
                    if cpid_5:
                        comp_pub_lbls_by_prod[cpid_5].append(lb)
                comp_pos_rates_5: Dict[str, List[float]] = defaultdict(list)
                comp_neg_rates_5: Dict[str, List[float]] = defaultdict(list)
                valid_comp_bench_n_5 = 0
                for cpid_5 in all_comp_ids_list:
                    clbs = comp_pub_lbls_by_prod.get(cpid_5, [])
                    c_tot = len({str(lb["voice_id"]) for lb in clbs})
                    if c_tot <= 0:
                        continue
                    valid_comp_bench_n_5 += 1
                    c_p: Dict[str, Set[str]] = defaultdict(set)
                    c_n: Dict[str, Set[str]] = defaultdict(set)
                    for lb in clbs:
                        s_c = str(lb.get("sentiment") or "").lower()
                        if s_c == "positive":
                            c_p[str(lb["theme_id"])].add(str(lb["voice_id"]))
                        elif s_c == "negative":
                            c_n[str(lb["theme_id"])].add(str(lb["voice_id"]))
                    for tid_5 in set(pub_t_pos.keys()) | set(c_p.keys()) | set(c_n.keys()):
                        comp_pos_rates_5[tid_5].append(round((len(c_p[tid_5]) / c_tot) * 100.0, 2))
                        comp_neg_rates_5[tid_5].append(round((len(c_n[tid_5]) / c_tot) * 100.0, 2))

                all_t_pos_5: Dict[str, Set[str]] = defaultdict(set)
                all_t_neg_5: Dict[str, Set[str]] = defaultdict(set)
                all_t_neu_5: Dict[str, Set[str]] = defaultdict(set)
                for lb in own_countable_labels:
                    tid_a = str(lb["theme_id"])
                    vid_a = str(lb["voice_id"])
                    sa = str(lb.get("sentiment") or "neutral").lower()
                    if sa == "positive":
                        all_t_pos_5[tid_a].add(vid_a)
                    elif sa == "negative":
                        all_t_neg_5[tid_a].add(vid_a)
                    else:
                        all_t_neu_5[tid_a].add(vid_a)

                sp_rows: List[Dict[str, Any]] = []
                for tid_5 in set(pub_t_pos.keys()):
                    if tid_5 in P0_HARDWARE_SAFETY_THEME_IDS or tid_5 in GENERIC_EMOTION_THEMES:
                        continue
                    p_n = len(pub_t_pos[tid_5])
                    n_n = len(pub_t_neg[tid_5])
                    # Single unified polarity matching Overview / Matrix / Tab 1 / Tab 2 (all-channel theme counts)
                    pol_5 = classify_theme_polarity(
                        len(all_t_pos_5[tid_5]),
                        len(all_t_neg_5[tid_5]),
                        len(all_t_neu_5[tid_5]),
                        workspace_labeled_total=own_unique_den,
                    )
                    if not pol_5["is_pure_advantage"]:
                        continue
                    own_pos_r = round((p_n / own_pub_labeled_n) * 100.0, 2)
                    c_pos_med = round(float(statistics.median(comp_pos_rates_5[tid_5])), 2) if len(comp_pos_rates_5[tid_5]) >= 3 else None
                    c_neg_med = round(float(statistics.median(comp_neg_rates_5[tid_5])), 2) if len(comp_neg_rates_5[tid_5]) >= 3 else None
                    cmp_5 = compute_comparison_delta(own_pos_r, c_pos_med, higher_is_better=True)
                    lead_pp_5 = cmp_5["delta_pp"]
                    sp_adv_5 = classify_selling_point_advantage("pure_advantage", lead_pp_5)
                    sp_rows.append(
                        {
                            "theme_id": tid_5,
                            "theme_name": positive_theme_label(tid_5, theme_names.get(tid_5, tid_5)),
                            "own_pos_count": p_n,
                            "own_neg_count": n_n,
                            "own_pub_labeled_n": own_pub_labeled_n,
                            "own_pos_rate_pct": round(own_pos_r, 1),
                            "within_neg_conc_pct": pol_5["effective_neg_conc_pct"],
                            "comp_median_pos_pct": round(c_pos_med, 1) if c_pos_med is not None else None,
                            "comp_median_neg_pct": round(c_neg_med, 1) if c_neg_med is not None else None,
                            "lead_pos_pp": lead_pp_5,
                            "comparison_text_cn": cmp_5["text_cn"],
                            "is_differentiated": sp_adv_5["is_differentiated"],
                            "selling_point_badge_cn": sp_adv_5["label_cn"],
                        }
                    )
                sp_rows.sort(key=lambda x: (0 if x["is_differentiated"] else 1, -x["own_pos_rate_pct"], -x["own_pos_count"]))
                diff_sp_rows = [sp for sp in sp_rows if sp["is_differentiated"]]
                payload["template_deep_module"] = {
                    "module_title": f"纯净正向卖点矩阵与竞品对比（公开评论同口径 · 本品 {own_pub_labeled_n} 条 vs 全量 {valid_comp_bench_n_5} 款竞品中位）",
                    "selling_points": sp_rows[:6],
                    "differentiated_count": len(diff_sp_rows),
                    "pure_positive_count": len(sp_rows),
                    "enhancement_note": "当前已基于本品与竞品公开评论生成纯净正向卖点矩阵与主图/五点优化建议；接入详情页卖点宣称表与站内问答后，将额外解锁「过度承诺雷达」与「售前顾虑缺口」模块。",
                }
                if sp_rows and "extra_findings" not in payload:
                    extra_5: List[Dict[str, Any]] = []
                    for sp in sp_rows[:3]:
                        r_val, r_lo, r_hi = wilson_ci(sp["own_pos_count"], own_pub_labeled_n)
                        comp_str = (
                            f" · 竞品好评中位 {sp['comp_median_pos_pct']:.1f}%（{sp['comparison_text_cn']}）"
                            if (sp["comp_median_pos_pct"] is not None and sp.get("comparison_text_cn"))
                            else ""
                        )
                        extra_5.append(
                            {
                                "title_cn": f"{sp['selling_point_badge_cn']}：{sp['theme_name']}",
                                "metric_label": f"{sp['theme_name']} · 本品公开好评占比",
                                "score_breakdown_cn": f"{sp['own_pos_count']} / {own_pub_labeled_n} 条公开已打标评论（主题内负面仅 {sp['within_neg_conc_pct']:.1f}%）{comp_str}",
                                "five_tuple": {
                                    "metric_name": f"selling_point_{sp['theme_id']}",
                                    "value": round(r_val, 6),
                                    "numerator": sp["own_pos_count"],
                                    "denominator": own_pub_labeled_n,
                                    "ci_low": round(r_lo, 6),
                                    "ci_high": round(r_hi, 6),
                                    "time_window": str(payload.get("time_window") or "全部时间"),
                                    "caliber": "own_public_labeled_voices",
                                },
                            }
                        )
                    payload["extra_findings"] = extra_5
                if sp_rows and not payload.get("summary"):
                    top_sp = sp_rows[0]
                    diff_summary = (
                        f"其中 {len(diff_sp_rows)} 项高于竞品好评中位形成差异化优势（首位「{diff_sp_rows[0]['theme_name']}」本品 {diff_sp_rows[0]['own_pos_rate_pct']:.1f}% vs 竞品中位 {diff_sp_rows[0]['comp_median_pos_pct']:.1f}%，{diff_sp_rows[0]['comparison_text_cn']}）"
                        if diff_sp_rows
                        else f"暂未有项目高于竞品好评中位（本品口碑最突出的纯净正向主题为「{top_sp['theme_name']}」，好评提及 {top_sp['own_pos_rate_pct']:.1f}% · {top_sp['own_pos_count']}/{own_pub_labeled_n}）"
                    )
                    payload["summary"] = (
                        f"本期基于本品 {own_pub_labeled_n} 条公开已打标评论与全量 {valid_comp_bench_n_5} 款有效竞品中位对标，"
                        f"共筛出 {len(sp_rows)} 项纯净正向卖点（主题内负面浓度均 ≤ 25%），{diff_summary}。"
                    )
                if not payload.get("action_package") and sp_rows:
                    sp_actions: List[Dict[str, Any]] = [
                        {
                            "title": f"主图首帧与五点首条强化「{sp_rows[0]['theme_name']}」（{sp_rows[0]['selling_point_badge_cn']} · 好评提及 {sp_rows[0]['own_pos_rate_pct']:.1f}%）",
                            "priority": "P1",
                            "theme_id": sp_rows[0]["theme_id"],
                            "handoff_target": "商品卖点与内容策划专家",
                        }
                    ]
                    if len(sp_rows) >= 2:
                        sp_actions.append(
                            {
                                "title": f"A+ 对比场景模块强化「{sp_rows[1]['theme_name']}」（{sp_rows[1]['selling_point_badge_cn']} · {sp_rows[1]['own_pos_count']} 条真实好评支撑）",
                                "priority": "P2",
                                "theme_id": sp_rows[1]["theme_id"],
                                "handoff_target": "品牌增长与详情页专家",
                            }
                        )
                    payload["action_package"] = sp_actions
            elif template_code == 7:
                # Report #7 (PRD §5.6): Quality Event & Monthly Review using the SINGLE shared private-ticket counter
                priv_sum_7 = summarize_private_channel_voices(own_voices, labels, own_product_ids=sorted(own_ids))
                own_priv_total_7 = int(priv_sum_7["total_records"])
                priv_labeled_n_7 = int(priv_sum_7["labeled_count"])
                priv_neg_n_7 = int(priv_sum_7["negative_count"])
                p0_themes_7 = sorted(
                    [t for t in (payload.get("themes") or []) if t.get("is_safety") and int(t.get("negative_count") or 0) > 0],
                    key=lambda t: -int(t.get("negative_count") or 0),
                )
                qual_themes_7 = sorted(
                    [
                        t for t in (payload.get("themes") or [])
                        if str(t.get("theme_id") or "").startswith("THM-PQ-") and int(t.get("negative_count") or 0) > 0
                    ],
                    key=lambda t: (0 if t.get("is_safety") else 1, -int(t.get("negative_count") or 0)),
                )[:6]
                p0_total_vids_7 = {
                    str(lb["voice_id"])
                    for lb in own_countable_labels
                    if str(lb["theme_id"]) in P0_HARDWARE_SAFETY_THEME_IDS and str(lb.get("sentiment") or "").lower() == "negative"
                }
                p0_mentions_sum_7 = sum(int(pt.get("negative_count") or 0) for pt in p0_themes_7)
                payload["template_deep_module"] = {
                    "module_title": f"质量缺陷、P0 安全事件与私有售后工单复盘（去重样本 {own_unique_den} 条 · 私有工单 {own_priv_total_7} 条）",
                    "p0_safety_count": len(p0_total_vids_7),
                    "p0_theme_mentions_sum": p0_mentions_sum_7,
                    "private_ticket_count": own_priv_total_7,
                    "private_labeled_count": priv_labeled_n_7,
                    "private_negative_count": priv_neg_n_7,
                    "quality_themes": [
                        {
                            "theme_id": str(qt["theme_id"]),
                            "theme_name": str(qt["name_cn"]),
                            "is_safety": bool(qt.get("is_safety")),
                            "negative_count": int(qt["negative_count"]),
                            "rate_pct": round((int(qt["negative_count"]) / own_unique_den) * 100.0, 2),
                        }
                        for qt in qual_themes_7
                    ],
                    "enhancement_note": "当前已基于本品公开评论与私有客服工单生成质量事件复盘；接入生产批次表、物流履约异常表与单品成本表后，将额外解锁「批次 RR 异常定位」与「质量财务损失估算」模块。",
                }
                if "extra_findings" not in payload:
                    extra_7: List[Dict[str, Any]] = []
                    if p0_total_vids_7:
                        r_p0, lo_p0, hi_p0 = wilson_ci(len(p0_total_vids_7), own_unique_den)
                        p0_names_7 = "、".join(theme_short_name(str(pt["theme_id"]), str(pt["name_cn"])) for pt in p0_themes_7[:3])
                        bridge_note = (
                            f"（{len(p0_themes_7)} 类 P0 合计 {p0_mentions_sum_7} 条主题提及，按原话去重后为 {len(p0_total_vids_7)} 条）"
                            if p0_mentions_sum_7 > len(p0_total_vids_7)
                            else ""
                        )
                        extra_7.append(
                            {
                                "title_cn": f"活跃 P0 硬件安全隐患去重占比（{p0_names_7}）",
                                "metric_label": "全渠道去重原话占比",
                                "score_breakdown_cn": f"共 {len(p0_total_vids_7)} / {own_unique_den} 条全渠道去重已打标原话命中 {len(p0_themes_7)} 类硬件/人身安全红线{bridge_note}",
                                "five_tuple": {
                                    "metric_name": "p0_safety_incident_rate",
                                    "value": round(r_p0, 6),
                                    "numerator": len(p0_total_vids_7),
                                    "denominator": own_unique_den,
                                    "ci_low": round(lo_p0, 6),
                                    "ci_high": round(hi_p0, 6),
                                    "time_window": str(payload.get("time_window") or "全部时间"),
                                    "caliber": "unique_labeled_voices",
                                },
                            }
                        )
                    non_p0_q7 = [qt for qt in qual_themes_7 if not qt.get("is_safety")]
                    if non_p0_q7:
                        q0 = non_p0_q7[0]
                        q0_n = int(q0["negative_count"])
                        r_q0, lo_q0, hi_q0 = wilson_ci(q0_n, own_unique_den)
                        extra_7.append(
                            {
                                "title_cn": f"头号非 P0 硬件质量缺陷：{q0['name_cn']}",
                                "metric_label": "全渠道负面占比",
                                "score_breakdown_cn": f"{q0_n} / {own_unique_den} 条全渠道去重已打标原话",
                                "five_tuple": {
                                    "metric_name": "top_quality_defect_rate",
                                    "value": round(r_q0, 6),
                                    "numerator": q0_n,
                                    "denominator": own_unique_den,
                                    "ci_low": round(lo_q0, 6),
                                    "ci_high": round(hi_q0, 6),
                                    "time_window": str(payload.get("time_window") or "全部时间"),
                                    "caliber": "unique_labeled_voices",
                                },
                            }
                        )
                    if own_priv_total_7 > 0:
                        priv_den_7 = max(1, priv_labeled_n_7 if priv_labeled_n_7 > 0 else own_priv_total_7)
                        r_pr, lo_pr, hi_pr = wilson_ci(priv_neg_n_7, priv_den_7)
                        extra_7.append(
                            {
                                "title_cn": "私有售后工单负面诉求占比",
                                "metric_label": "已打标私有工单负面占比",
                                "score_breakdown_cn": f"{priv_neg_n_7} / {priv_den_7} 条已打标私有工单（私有售后总计 {own_priv_total_7} 条，与效果回看同口径）",
                                "five_tuple": {
                                    "metric_name": "private_ticket_negative_rate",
                                    "value": round(r_pr, 6),
                                    "numerator": priv_neg_n_7,
                                    "denominator": priv_den_7,
                                    "ci_low": round(lo_pr, 6),
                                    "ci_high": round(hi_pr, 6),
                                    "time_window": str(payload.get("time_window") or "全部时间"),
                                    "caliber": "own_private_labeled_voices",
                                },
                            }
                        )
                    if extra_7:
                        payload["extra_findings"] = extra_7
                if not payload.get("summary") and (qual_themes_7 or own_priv_total_7 > 0):
                    non_p0_list = [qt for qt in qual_themes_7 if not qt.get("is_safety")]
                    top_q_name = non_p0_list[0]["name_cn"] if non_p0_list else (qual_themes_7[0]["name_cn"] if qual_themes_7 else "核心质量")
                    top_q_n = int(non_p0_list[0]["negative_count"]) if non_p0_list else 0
                    payload["summary"] = (
                        f"本期质量复盘覆盖本品 {own_unique_den} 条全渠道去重已打标声音（含私有售后工单 {own_priv_total_7} 条，已打标 {priv_labeled_n_7} 条中负面诉求 {priv_neg_n_7} 条）："
                        f"监测到 {len(p0_themes_7)} 类活跃 P0 硬件安全隐患（去重 {len(p0_total_vids_7)} 条），"
                        f"头号常规质量缺陷为「{top_q_name}」（{top_q_n} 条负面）。"
                    )
                if not payload.get("action_package"):
                    q_actions: List[Dict[str, Any]] = []
                    # Include ALL active P0 safety themes (zero P0 omission!)
                    for pt in p0_themes_7:
                        q_actions.append(
                            {
                                "title": f"P0 安全应急排查与批次追溯：{pt['name_cn']}（{int(pt['negative_count'])} 条高危原话）",
                                "priority": "P0",
                                "theme_id": pt["theme_id"],
                                "handoff_target": "产品安全与客诉响应专家",
                            }
                        )
                    for qt in [x for x in qual_themes_7 if not x.get("is_safety")][:2]:
                        q_actions.append(
                            {
                                "title": f"产线品控与可靠性整改：{qt['name_cn']}（全渠道负面 {int(qt['negative_count'])} 条）",
                                "priority": "P1",
                                "theme_id": qt["theme_id"],
                                "handoff_target": "品控与产品改良专家",
                            }
                        )
                    if own_priv_total_7 > 0:
                        q_actions.append(
                            {
                                "title": f"针对 {priv_neg_n_7} 条私有售后负面工单升级客服排障话术与快换方案",
                                "priority": "P1",
                                "handoff_target": "客服体验与退货减损专家",
                            }
                        )
                    if q_actions:
                        payload["action_package"] = q_actions

        if template_code == 3:
            # NPS is a per-product metric on rated own voices; matches Overview & Product Detail 100%
            object_voices = [v for v in own_voices if str(v.get("product_id")) == str(payload["object_id"])]
            stars, sents = product_nps_inputs(object_voices, labels)
            payload.setdefault("star_counts", stars)
            payload.setdefault("sentiment_counts", sents)
            # Bridge Section 2 & Section 3 explicitly (P0-06 / P1-10): add top detractor & driver using own_unique_den
            if payload.get("themes") and "extra_findings" not in payload:
                extra_fs: List[Dict[str, Any]] = []
                top_neg_t = max(payload["themes"], key=lambda t: int(t.get("negative_count") or 0))
                if int(top_neg_t.get("negative_count") or 0) > 0:
                    neg_n = int(top_neg_t["negative_count"])
                    neg_r, neg_lo, neg_hi = wilson_ci(neg_n, own_unique_den)
                    extra_fs.append(
                        {
                            "title_cn": f"首要负向拉低：{top_neg_t['name_cn']}",
                            "metric_label": f"{top_neg_t['name_cn']} · 全渠道去重负面占比",
                            "score_breakdown_cn": f"{neg_n} / {own_unique_den} 条全渠道去重已打标样本（与第 3 段分母及 95% 置信区间完全一致）",
                            "five_tuple": {
                                "metric_name": "top_nps_detractor_rate",
                                "value": round(neg_r, 6),
                                "numerator": neg_n,
                                "denominator": own_unique_den,
                                "ci_low": round(neg_lo, 6),
                                "ci_high": round(neg_hi, 6),
                                "time_window": str(payload.get("time_window") or "全部时间"),
                                "caliber": "unique_labeled_voices",
                            },
                        }
                    )
                concrete_pos_ts = [t for t in payload["themes"] if str(t.get("theme_id")) not in GENERIC_EMOTION_THEMES and int(t.get("positive_count") or 0) > 0]
                if concrete_pos_ts:
                    top_pos_t = max(concrete_pos_ts, key=lambda t: int(t.get("positive_count") or 0))
                    pos_n = int(top_pos_t["positive_count"])
                    pos_r, pos_lo, pos_hi = wilson_ci(pos_n, own_unique_den)
                    extra_fs.append(
                        {
                            "title_cn": f"核心正向拉升：{positive_theme_label(str(top_pos_t['theme_id']), str(top_pos_t['name_cn']))}",
                            "metric_label": f"{positive_theme_label(str(top_pos_t['theme_id']), str(top_pos_t['name_cn']))} · 全渠道去重正面占比",
                            "score_breakdown_cn": f"{pos_n} / {own_unique_den} 条全渠道去重已打标样本（Wilson 95% 置信区间）",
                            "five_tuple": {
                                "metric_name": "top_nps_driver_rate",
                                "value": round(pos_r, 6),
                                "numerator": pos_n,
                                "denominator": own_unique_den,
                                "ci_low": round(pos_lo, 6),
                                "ci_high": round(pos_hi, 6),
                                "time_window": str(payload.get("time_window") or "全部时间"),
                                "caliber": "unique_labeled_voices",
                            },
                        }
                    )
                payload["extra_findings"] = extra_fs
        elif template_code in (2, 4, 6):
            own_rated = [v for v in own_pub_reviews if v.get("rating") is not None]
            payload.setdefault("numerator", sum(1 for v in own_rated if float(v["rating"]) <= 2.0))
            payload.setdefault("denominator", max(1, len(own_rated)))
            payload.setdefault("primary_caliber", "own_rated_public_reviews")

        payload = hydrate_report_payload_from_tables(
            self.db,
            tenant_id,
            workspace_id,
            template_code,
            payload,
            raw_voices,
            voices,
            labels,
            products,
            lineage_ctx,
            listing_pack=self.listing_pack,
        )
        # Always enforce strict 8-rule PRD 6.3 verification on workspace-generated reports
        payload["strict_v12_checks"] = True
        return payload

    def _submit_report_appeal(
        self,
        tenant_id: str,
        workspace_id: str,
        user_id: str,
        report_id: str,
        params: Mapping[str, Any],
    ) -> Tuple[int, Dict[str, Any]]:
        rows = self.db.tenant_select(
            "reports",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            where="report_id = ?",
            params=(report_id,),
        )
        if not rows:
            return 404, {"error": "not_found", "message": f"Report '{report_id}' not found"}
        reason = str(params.get("reason") or "").strip()
        if not reason:
            return 400, {"error": "bad_request", "message": "reason is required"}
        report = rows[0]
        if report["publish_status"] != "published" or not report["published_at"]:
            return 409, {"error": "not_published", "message": "Only published reports accept appeals"}
        published_at = datetime.fromisoformat(
            str(report["published_at"]).replace("Z", "+00:00").replace(" ", "T")
        )
        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=timezone.utc)
        deadline = published_at + timedelta(hours=_APPEAL_WINDOW_HOURS)
        if datetime.now(timezone.utc) > deadline:
            return 409, {
                "error": "appeal_window_closed",
                "message": f"Appeals close {_APPEAL_WINDOW_HOURS} hours after publication",
                "deadline": deadline.isoformat(),
            }

        safe_reason, _ = redact_pii(reason)
        appeal_id = f"apl_{uuid.uuid4().hex[:12]}"
        with self.db.transaction():
            self.db.execute(
                """
                INSERT INTO report_appeals (
                    appeal_id, tenant_id, workspace_id, report_id, reason_redacted, submitted_by
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (appeal_id, tenant_id, workspace_id, report_id, safe_reason, user_id),
            )
        write_audit_log(
            self.db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            actor_id=user_id,
            actor_type="user",
            action="workbench_report_appeal",
            resource_type="report_appeals",
            resource_id=appeal_id,
            status="allowed",
            details={"report_id": report_id},
        )
        return 201, {
            "appeal_id": appeal_id,
            "report_id": report_id,
            "status": "submitted",
            "status_cn": "已受理，1 个工作日内反馈复核结果",
            "deadline": deadline.isoformat(),
        }

    def _list_reports(self, tenant_id: str, workspace_id: str) -> Dict[str, Any]:
        rows = self.db.tenant_select(
            "reports",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            order_by="created_at DESC",
        )
        return {
            "reports": [
                {
                    "report_id": r["report_id"],
                    "template_code": int(r["template_code"]),
                    "template_name_cn": REPORT_TEMPLATES[int(r["template_code"])]["name_cn"],
                    "title": r["title"],
                    "version": int(r["version"]),
                    "publish_status": r["publish_status"],
                    "created_at": r["created_at"],
                    "published_at": r["published_at"],
                }
                for r in rows
            ]
        }

    def _health_check(self) -> Tuple[int, Dict[str, Any]]:
        """Unauthenticated liveness/readiness probe; exposes zero secrets or tenant data."""
        required_tables = (
            "tenants",
            "monitored_products",
            "voices",
            "reports",
            "price_catalog",
            "workspace_onboarding",
        )
        db_ok = True
        tables_count = 0
        missing_tables: List[str] = []
        try:
            self.db.fetch_one("SELECT 1 AS ok")
            rows = self.db.fetch_all("SELECT name FROM sqlite_master WHERE type = 'table'")
            existing = {str(r["name"]) for r in rows}
            tables_count = len(existing)
            missing_tables = [t for t in required_tables if t not in existing]
            if missing_tables:
                db_ok = False
        except Exception:  # noqa: BLE001 - health check must degrade cleanly
            db_ok = False

        static_map = getattr(self.token_store, "static", None)
        if isinstance(static_map, Mapping):
            dev_token_enabled = "sage_internal_dev_token" in static_map
        else:
            dev_token_enabled = "sage_internal_dev_token" in self.token_store
        healthy = db_ok and not (self.runtime_env == "production" and dev_token_enabled)
        payload = {
            "status": "ok" if healthy else "degraded",
            "env": self.runtime_env,
            "db_ok": db_ok,
            "tables_count": tables_count,
            "missing_tables": missing_tables,
            "dev_token_enabled": dev_token_enabled,
            "sso_configured": self.sso_config is not None,
            "connectors_configured": self.connector_config is not None,
        }
        return (200 if healthy else 503), payload

    # ------------------------------------------------------------------
    # Unified HTTP Request Handler (Workbench REST + voc.* capabilities)
    # ------------------------------------------------------------------

    def handle_request(
        self,
        method: str,
        path: str,
        *,
        headers: Optional[Mapping[str, str]] = None,
        query_params: Optional[Mapping[str, Any]] = None,
        body: Optional[Mapping[str, Any]] = None,
        raw_body: Optional[bytes] = None,
    ) -> Tuple[int, Dict[str, Any]]:
        """Route HTTP requests with mandatory A16 401 authentication on all endpoints."""
        hdrs = dict(headers or {})
        m = method.upper().strip()
        clean_path = path.split("?", 1)[0].rstrip("/")

        # Health probe for load balancers / deployment checks: contains no secrets or tenant data.
        if m == "GET" and clean_path == "/api/v1/health":
            return self._health_check()

        # Machine-to-machine inbound hooks authenticate by signature or per-connection token, not session.
        if m == "POST" and clean_path == "/api/v1/inbound/amazon-relay":
            raw = raw_body if raw_body is not None else json.dumps(body or {}, separators=(",", ":")).encode("utf-8")
            return ingest_relay_mail(self.db, self.connector_config, hdrs, raw, body or {})
        if m == "POST" and clean_path.startswith("/api/v1/inbound/edesk/"):
            return edesk_webhook(self.db, self.connector_config, clean_path.rsplit("/", 1)[1], body or {})

        # The launch-ticket exchange is the only route reachable without a session.
        if m == "POST" and clean_path == "/api/v1/auth/exchange":
            if self.sso_config is None:
                return 503, {"error": "sso_not_configured", "message": "登录服务暂未开放"}
            return exchange_ticket(self.db, self.sso_config, str((body or {}).get("ticket") or ""))

        # 1. Authenticate ALL other endpoints (A16)
        try:
            tenant_id, user_id, role = authenticate_request(hdrs, self.token_store)
        except UnauthorizedError as exc:
            login_url = self.sso_config.login_url if self.sso_config else SsoConfig.login_url
            return 401, {"error": "unauthorized", "message": str(exc), "login_url": login_url}

        params: Dict[str, Any] = {}
        if query_params:
            params.update(query_params)
        if body:
            params.update(body)
        try:
            workspace_id = self._resolve_workspace(tenant_id, params, hdrs)
        except ForbiddenError as exc:
            return 403, {"error": "forbidden", "message": str(exc)}

        allowed_roles = _required_roles(m, clean_path)
        if allowed_roles is not None and role not in allowed_roles:
            return 403, {"error": "forbidden", "message": "当前角色无权执行此操作，请联系管理员"}

        started = time.monotonic()
        status, res = self._route(m, clean_path, params, hdrs, tenant_id, workspace_id, user_id, role)
        self._emit_events(
            m, clean_path, params, status, res, tenant_id, workspace_id, user_id, role,
            latency_ms=int((time.monotonic() - started) * 1000),
        )
        return status, res

    def _emit_events(
        self,
        m: str,
        path: str,
        params: Mapping[str, Any],
        status: int,
        res: Mapping[str, Any],
        tenant_id: str,
        workspace_id: str,
        user_id: str,
        role: str,
        *,
        latency_ms: int,
    ) -> None:
        """Server-truth events (PRD 11.2) derived from the request outcome; never alters the response."""
        events: List[Tuple[str, Dict[str, Any]]] = []
        wb = "/api/v1/workbench/"
        if m == "POST" and path == wb + "query" and status in (200, 429):
            used = res.get("query_count") if status == 429 else (res.get("quota") or {}).get("query_count")
            events.append(("wb_query_execute", {
                "query_type": "data", "latency_ms": latency_ms,
                "daily_quota_used": used, "hit_quota_limit": status == 429,
            }))
        elif m == "POST" and path == wb + "reports/generate" and status != 400:
            budget = res.get("budget") or {}
            events.append(("wb_report_plan_confirm", {
                "template_code": params.get("template_code", 1),
                "tier": TIER_KEYS.get(str(params.get("tier") or "标准")),
                "est_credits": budget.get("credits_charged"),
                "is_first_free": budget.get("is_first_free"),
            }))
            if status == 200:
                events.append(("wb_report_delivered", {
                    "report_id": res.get("report_id"),
                    "template_code": res.get("template_code"),
                    "qa_passed": (res.get("self_check") or {}).get("status") == "PASS",
                    "actual_cost_usd": budget.get("cost_usd"),
                }))
        elif m == "POST" and path.startswith(wb + "reports/") and path.endswith("/appeal") and status == 201:
            events.append(("wb_report_appeal", {
                "report_id": res.get("report_id"), "appeal_result": res.get("status") or "submitted",
            }))
        elif m == "POST" and path == wb + "actions/handoff" and status == 201:
            events.append(("wb_handoff_to_app", {
                "discovery_type": params.get("item_type") or "improve",
                "item_count": 1,
                "target_experts": params.get("target_experts") or [],
                "has_confirmed_cause": bool(params.get("has_confirmed_cause")),
            }))
        elif m == "POST" and path.startswith(wb + "connections/") and path.endswith("/disconnect") and status == 200:
            events.append(("wb_connector_oauth", {"platform": res.get("platform"), "action": "disconnect"}))
        elif m == "POST" and path.startswith(wb + "connections/") and status == 201 and res.get("platform"):
            events.append(("wb_connector_oauth", {"platform": res.get("platform"), "action": "connect"}))
        elif m == "POST" and path == wb + "uploads" and status == 201:
            code = str(res.get("dataset_code") or "")
            events.append(("wb_connector_oauth", {
                "platform": "amazon" if code in _AMAZON_DATASETS else "seller_table", "action": "csv_fallback",
            }))
        elif m == "POST" and path.startswith(wb + "actions/") and path.endswith("/retest") and status == 200:
            events.append(("wb_retest_result", {
                "action_id": res.get("action_id"), "eval_method": res.get("eval_method"),
                "verdict": res.get("status"), "is_relapsed": res.get("is_relapsed"),
            }))
        elif m == "POST" and path.startswith("/api/v1/capabilities/") and (role == "expert" or params.get("expert_id")):
            expert_id = str(params.get("expert_id") or user_id)
            grants = self.db.tenant_select(
                "expert_grants", tenant_id=tenant_id, workspace_id=workspace_id,
                where="expert_id = ?", params=(expert_id,),
            )
            events.append(("wb_expert_api_call", {
                "expert_id": expert_id,
                "capability": path.rsplit("/", 1)[1],
                "grant_level": max((int(g["level"]) for g in grants), default=None),
                "status_code": status,
            }))
        for name, props in events:
            record_event(
                self.db, tenant_id=tenant_id, workspace_id=workspace_id, user_id=user_id,
                user_role=role, event_name=name, props=props,
            )

    def _route(
        self,
        m: str,
        clean_path: str,
        params: Dict[str, Any],
        hdrs: Dict[str, str],
        tenant_id: str,
        workspace_id: str,
        user_id: str,
        role: str,
    ) -> Tuple[int, Dict[str, Any]]:
        # 2. voc.* capability endpoint: POST /api/v1/capabilities/<name>
        if m == "POST" and clean_path.startswith("/api/v1/capabilities/"):
            cap_name = clean_path.split("/api/v1/capabilities/", 1)[1]
            return self.invoke_capability(cap_name, headers=hdrs, params=params)

        # 3. Workbench REST endpoints
        if m == "GET" and clean_path == "/api/v1/workbench/overview":
            slice_filters = _parse_slice_filters(params)
            raw_voices_all = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
            lineage_ctx = self._lineage_ctx(params, raw_voices_all)
            orders_ws = self._load_orders(tenant_id, workspace_id, lineage_ctx)
            overview = self._cap_get_overview(tenant_id, workspace_id, params)
            overview["price_catalog"] = get_price_catalog(self.db)
            overview["data_freshness"] = self._build_freshness(tenant_id, workspace_id, lineage_ctx)
            overview["data_lineage"] = serialize_lineage_for_api(lineage_ctx)
            overview.update(self._setup_status(tenant_id, workspace_id, overview))
            tables = self._product_tables(tenant_id, workspace_id, params=params)
            findings_view = build_overview_findings(
                *tables,
                orders=orders_ws,
                **slice_filters,
                confirmed_keys=self._confirmed_cause_keys(tenant_id, workspace_id),
                include_all=_parse_bool(params.get("all")),
            )
            overview["primary_product_id"] = findings_view["primary_product_id"]
            overview["min_samples"] = findings_view["min_samples"]
            overview["findings"] = findings_view["findings"]
            overview["all_urgent_count"] = findings_view["all_urgent_count"]
            overview["all_opportunity_count"] = findings_view["all_opportunity_count"]
            overview["competitor_gap_opportunities"] = findings_view["competitor_gap_opportunities"]
            overview["kpi_pulse"] = findings_view["kpi_pulse"]
            overview["own_sample_breakdown"] = findings_view["own_sample_breakdown"]
            overview["available_filters"] = findings_view["available_filters"]
            overview["active_filters"] = findings_view["active_filters"]
            overview["vine_excluded_count"] = findings_view["vine_excluded_count"]

            seller_rows = self.db.tenant_select("seller_table_rows", tenant_id=tenant_id, workspace_id=workspace_id)
            ai_runs = self.db.tenant_select("ai_visibility_runs", tenant_id=tenant_id, workspace_id=workspace_id)
            ai_answers = self.db.tenant_select("ai_visibility_answers", tenant_id=tenant_id, workspace_id=workspace_id)
            ad_rows = self.db.tenant_select("ad_search_term_rows", tenant_id=tenant_id, workspace_id=workspace_id)
            overview["extended_scenarios"] = build_extended_scenarios(
                raw_voices_all, seller_rows, ai_runs, ai_answers, lineage_ctx
            )
            own_prods = [p for p in tables[0] if int(p.get("is_own_product") or 0) == 1]
            if own_prods:
                p0_prod = own_prods[0]
                p0_voices = [v for v in tables[1] if str(v.get("product_id")) == str(p0_prod["product_id"])]
                p0_vids = {str(v["voice_id"]) for v in p0_voices}
                p0_labels = [lb for lb in countable_labels(tables[2]) if str(lb.get("voice_id")) in p0_vids]
                p0_diag = build_product_extended_diagnostics(
                    p0_prod,
                    p0_voices,
                    p0_labels,
                    seller_rows,
                    ad_rows,
                    lineage_ctx,
                    listing_pack=self.listing_pack,
                )
                overview["financial_loss"] = p0_diag.get("financial_loss")
                overview["ads_pain_cross"] = p0_diag.get("ads_pain_cross")
                overview["survey_nps"] = p0_diag.get("survey_nps")
            return 200, overview

        if m == "GET" and clean_path == "/api/v1/workbench/findings":
            slice_filters = _parse_slice_filters(params)
            raw_voices_all = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
            lineage_ctx = self._lineage_ctx(params, raw_voices_all)
            orders_ws = self._load_orders(tenant_id, workspace_id, lineage_ctx)
            return 200, build_overview_findings(
                *self._product_tables(tenant_id, workspace_id, params=params),
                orders=orders_ws,
                **slice_filters,
                confirmed_keys=self._confirmed_cause_keys(tenant_id, workspace_id),
                include_all=_parse_bool(params.get("all")),
            )

        if m == "GET" and clean_path == "/api/v1/workbench/themes":
            scope_param = str(params.get("product_scope") or "").strip().lower()
            pid_param = str(params.get("product_id") or "").strip()
            voices_ws_raw = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
            lineage_ctx = self._lineage_ctx(params, voices_ws_raw)
            voices_ws = apply_data_mode_to_voices(voices_ws_raw, lineage_ctx)
            allowed_voice_ids: Optional[set] = None
            if pid_param or scope_param in ("own", "competitors"):
                prods_ws = self.db.tenant_select(
                    "monitored_products", tenant_id=tenant_id, workspace_id=workspace_id
                )
                if pid_param:
                    target_pids = {pid_param}
                elif scope_param == "own":
                    target_pids = {str(p["product_id"]) for p in prods_ws if int(p.get("is_own_product") or 0) == 1}
                else:
                    target_pids = {str(p["product_id"]) for p in prods_ws if int(p.get("is_own_product") or 0) == 0}
                allowed_voice_ids = {
                    str(v["voice_id"])
                    for v in voices_ws
                    if str(v.get("product_id") or "") in target_pids
                    and not int(v.get("is_vine") or 0)
                }

            lbls = countable_labels(
                self.db.tenant_select(
                    "label_results", tenant_id=tenant_id, workspace_id=workspace_id, where="is_countable = 1"
                )
            )
            if allowed_voice_ids is None:
                allowed_voice_ids = {
                    str(v["voice_id"])
                    for v in voices_ws
                    if not int(v.get("is_vine") or 0)
                }
            # PRD v1.2 Denominator 1: deduplicate by unique voice_id per theme
            theme_vids: Dict[str, Set[str]] = defaultdict(set)
            for lb in lbls:
                vid_s = str(lb.get("voice_id") or "")
                if allowed_voice_ids is not None and vid_s not in allowed_voice_ids:
                    continue
                theme_vids[str(lb["theme_id"])].add(vid_s)
            return 200, {
                "product_scope": scope_param or ("product" if pid_param else "all"),
                "themes": [
                    {
                        "theme_id": tid,
                        "name_cn": str(t["name_cn"]),
                        "short_name": theme_short_name(tid, str(t["name_cn"])),
                        "neutral_label": neutral_theme_label(tid, str(t["name_cn"])),
                        "positive_label": positive_theme_label(tid, str(t["name_cn"])),
                        "dept_owner": str(t.get("dept_owner") or ""),
                        "risk_level": str(t.get("risk_level") or "P2"),
                        "voice_count": len(theme_vids.get(tid, set())),
                    }
                    for tid, t in sorted(_CORE_THEMES_BY_ID.items())
                ],
            }

        if m == "POST" and clean_path == "/api/v1/workbench/labels/correct":
            return self._correct_voice_label(tenant_id, workspace_id, user_id, role, params)

        if m == "GET" and clean_path == "/api/v1/workbench/findings/quotes":
            slice_filters = _parse_slice_filters(params)
            tables = self._product_tables(tenant_id, workspace_id, params=params)
            return 200, build_finding_quotes_page(
                tables[0],
                tables[1],
                tables[2],
                tables[3],
                product_id=str(params.get("product_id") or ""),
                theme_id=str(params.get("theme_id") or ""),
                sentiment=str(params.get("sentiment") or "negative"),
                window_days=slice_filters.get("window_days"),
                country_code=slice_filters.get("country_code"),
                source_domain=params.get("quote_domain") or params.get("source_domain"),
                lang=params.get("lang"),
                rating=params.get("rating"),
                include_vine=bool(slice_filters.get("include_vine")),
                page=int(params.get("page") or 1),
                page_size=int(params.get("page_size") or 20),
            )

        if m == "GET" and clean_path == "/api/v1/workbench/filters":
            # Lightweight (~2KB) filter metadata endpoint for QueryPage (P1-09: eliminates 4s /overview?all=1 race!)
            raw_voices_all = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
            lineage_ctx = self._lineage_ctx(params, raw_voices_all)
            voices_eff = apply_data_mode_to_voices(raw_voices_all, lineage_ctx)
            products_ws = self.db.tenant_select(
                "monitored_products", tenant_id=tenant_id, workspace_id=workspace_id, order_by="slot_index ASC, product_id ASC"
            )
            own_pids = {str(p["product_id"]) for p in products_ws if int(p.get("is_own_product") or 0) == 1}
            primary_pid = next((str(p["product_id"]) for p in products_ws if int(p.get("is_own_product") or 0) == 1), None)
            own_vs = [v for v in voices_eff if str(v.get("product_id")) in own_pids and not int(v.get("is_vine") or 0)]
            countries = sorted({str(v.get("country_code") or "").upper() for v in voices_eff if v.get("country_code")})
            src_counts: Counter = Counter(str(v.get("source_domain") or "review").lower() for v in own_vs)
            sources = [
                {"domain": dom, "label_cn": localize_domain(dom), "count": cnt}
                for dom, cnt in sorted(src_counts.items(), key=lambda kv: (-kv[1], kv[0]))
            ]
            freshness = self._build_freshness(tenant_id, workspace_id, lineage_ctx)
            real_only = lineage_ctx.get("active_mode") == "real_only"
            cal_codes = sorted(lineage_ctx.get("calibrated_codes") or frozenset()) if real_only else []
            from ..connectors.workspace_connections import list_effective_connected_platforms
            eff_conns = list_effective_connected_platforms(self.db, tenant_id, workspace_id, exclude_codes=cal_codes)
            connected_cnt = sum(1 for c in eff_conns.values() if str(c.get("status") or "") == "connected")
            if len(voices_eff) > 0:
                stage = "ready"
            elif products_ws or connected_cnt > 0:
                stage = "collecting"
            else:
                stage = "not_started"
            return 200, {
                "setup_stage": stage,
                "primary_product_id": primary_pid,
                "connected_sources_count": connected_cnt,
                "data_freshness": freshness,
                "data_lineage": serialize_lineage_for_api(lineage_ctx),
                "available_filters": {
                    "countries": countries,
                    "sources": sources,
                    "vine_count": sum(1 for v in voices_eff if int(v.get("is_vine") or 0) == 1),
                    "windows": [30, 90, 180],
                },
            }

        if m == "GET" and clean_path == "/api/v1/workbench/expert-auth":
            return 200, self._get_expert_auth(tenant_id, workspace_id)

        if m == "PUT" and clean_path == "/api/v1/workbench/expert-auth":
            if role not in _ADMIN_ROLES:
                return 403, {"error": "forbidden", "message": "只有管理员可以修改专家数据授权设置。"}
            return 200, self._save_expert_auth(tenant_id, workspace_id, user_id, params)

        if m == "GET" and clean_path == "/api/v1/workbench/onboarding":
            raw_voices_all = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
            lineage_ctx = self._lineage_ctx(params, raw_voices_all)
            real_only = lineage_ctx.get("active_mode") == "real_only"
            cal_doms = sorted(lineage_ctx.get("calibrated_domains") or frozenset()) if real_only else []
            cal_codes = sorted(lineage_ctx.get("calibrated_codes") or frozenset()) if real_only else []
            return 200, get_onboarding_status(
                self.db,
                tenant_id,
                workspace_id,
                exclude_domains=cal_doms,
                exclude_codes=cal_codes,
            )

        if m == "POST" and clean_path == "/api/v1/workbench/onboarding/parse":
            return parse_and_recommend(self.db, tenant_id, workspace_id, params)

        if m == "POST" and clean_path == "/api/v1/workbench/onboarding/submit":
            return submit_onboarding(self.db, tenant_id, workspace_id, user_id, params)

        if m == "GET" and clean_path == "/api/v1/workbench/collections/jobs":
            return 200, list_collection_jobs(self.db, tenant_id, workspace_id)

        if m == "POST" and clean_path == "/api/v1/workbench/collections/ingest":
            return ingest_collection_batch(self.db, tenant_id, workspace_id, user_id, params)

        if m == "GET" and clean_path == "/api/v1/workbench/datasets":
            return 200, {"datasets": list_public_datasets()}

        if m == "POST" and clean_path == "/api/v1/workbench/tagging/run":
            try:
                res = tag_workspace_voices(
                    self.db,
                    tenant_id=tenant_id,
                    workspace_id=workspace_id,
                    actor_id=user_id,
                    predictor=self.tagger_predictor,
                    voice_ids=params.get("voice_ids"),
                    limit=int(params.get("limit") or 50),
                    approval_enabled=self.real_tagger_enabled,
                    receipt_path=self.gate_receipt_path,
                )
                return 200, res
            except ServingGateError as exc:
                return 503, {"error": "real_tagger_not_approved", "message": str(exc)}

        if m == "GET" and clean_path == "/api/v1/workbench/query/quota":
            return 200, read_daily_quota(self.db, tenant_id, workspace_id)

        if m == "POST" and clean_path == "/api/v1/workbench/query":
            try:
                res = self._cap_query_voices(tenant_id, workspace_id, params)
                return 200, res
            except QuotaExceededError as exc:
                return 429, {
                    "error": "quota_exceeded",
                    "message": str(exc),
                    "query_count": exc.query_count,
                    "daily_limit": exc.daily_limit,
                }

        if m == "GET" and clean_path == "/api/v1/workbench/reports":
            return 200, self._list_reports(tenant_id, workspace_id)

        if m == "POST" and clean_path.startswith("/api/v1/workbench/reports/") and clean_path.endswith(
            "/appeal"
        ):
            report_id = clean_path[len("/api/v1/workbench/reports/") : -len("/appeal")]
            return self._submit_report_appeal(tenant_id, workspace_id, user_id, report_id, params)

        if m == "GET" and clean_path == "/api/v1/workbench/billing":
            return 200, get_workspace_billing_summary(self.db, tenant_id, workspace_id)

        if m == "GET" and clean_path == "/api/v1/workbench/reports/templates":
            billing = get_workspace_billing_summary(self.db, tenant_id, workspace_id)
            voices_ws_raw = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
            lineage_ctx = self._lineage_ctx(params, voices_ws_raw)
            voices_ws = apply_data_mode_to_voices(voices_ws_raw, lineage_ctx)
            cal_codes = lineage_ctx.get("calibrated_codes") or frozenset()
            real_only = lineage_ctx.get("active_mode") == "real_only"
            ai_runs = (
                []
                if (real_only and "D34" in cal_codes)
                else self.db.tenant_select("ai_visibility_runs", tenant_id=tenant_id, workspace_id=workspace_id)
            )
            uploads_ws = self.db.tenant_select("seller_uploads", tenant_id=tenant_id, workspace_id=workspace_id)
            if real_only:
                uploads_ws = [u for u in uploads_ws if str(u.get("dataset_code") or "").upper() not in cal_codes]
            prods_ws = self.db.tenant_select("monitored_products", tenant_id=tenant_id, workspace_id=workspace_id)
            own_pids_ws = {str(p["product_id"]) for p in prods_ws if int(p.get("is_own_product") or 0) == 1}
            comp_pids_with_reviews = {
                str(v.get("product_id"))
                for v in voices_ws
                if str(v.get("product_id")) not in own_pids_ws and str(v.get("source_domain") or "") == "review"
            }
            has_own_public_reviews = any(
                str(v.get("product_id")) in own_pids_ws and str(v.get("source_domain") or "") == "review"
                for v in voices_ws
            )
            has_public_reviews = any(str(v.get("source_domain") or "") == "review" for v in voices_ws)
            has_private_after_sales = any(
                str(v.get("product_id")) in own_pids_ws
                and str(v.get("source_domain") or "review").lower() not in PUBLIC_SOURCE_DOMAINS
                for v in voices_ws
            )
            has_social = any(
                str(v.get("platform") or "").lower() in ("reddit", "tiktok", "youtube", "instagram")
                or str(v.get("source_domain") or "").lower() == "social"
                for v in voices_ws
            )
            has_ai_vis = len(ai_runs) > 0
            has_logistics_batch = any(
                str(u.get("dataset_code") or "").upper() in ("D27",) for u in uploads_ws
            ) or any(str(v.get("source_domain") or "").lower() == "fulfillment" for v in voices_ws)
            has_pre_qa = any(
                str(v.get("source_domain") or "").lower() == "qa"
                or (
                    str(v.get("source_domain") or "").lower() == "service_ticket"
                    and str(v.get("journey_node") or "").lower() in ("pre_purchase_qa", "pre_purchase", "qa")
                )
                for v in voices_ws
            )
            countries_ws = {
                str(v.get("country_code") or "").upper()
                for v in voices_ws
                if str(v.get("source_domain") or "") == "review" and v.get("country_code")
            }

            def _readiness_for(tpl_code: int) -> Dict[str, Any]:
                # Aligned strictly to PRD 5.6 8-template dependency matrix
                if tpl_code in (1, 3):
                    if has_own_public_reviews and len(comp_pids_with_reviews) >= 3:
                        return {
                            "readiness_status": "ready",
                            "readiness_label_cn": "数据就绪 · 可生成",
                            "readiness_note_cn": f"已具备本品与 {len(comp_pids_with_reviews)} 款竞品公开评论，可直接生成。",
                            "missing_sources": [],
                        }
                    if has_public_reviews:
                        return {
                            "readiness_status": "partial",
                            "readiness_label_cn": "部分维度待接入",
                            "readiness_note_cn": f"当前有效对标竞品 {len(comp_pids_with_reviews)} 款（推荐 ≥ 3 款以启用竞品中位基准）。",
                            "missing_sources": ["≥ 3 款竞品公开评论"],
                        }
                    return {
                        "readiness_status": "blocked",
                        "readiness_label_cn": "需先接入数据源",
                        "readiness_note_cn": "请先添加本品与至少 3 款竞品公开评论后再生成。",
                        "missing_sources": ["本品公开评论", "≥ 3 款竞品公开评论"],
                    }
                if tpl_code == 4:
                    if has_own_public_reviews and len(comp_pids_with_reviews) >= 1:
                        return {
                            "readiness_status": "ready",
                            "readiness_label_cn": "数据就绪 · 可生成",
                            "readiness_note_cn": f"已接入本品与 {len(comp_pids_with_reviews)} 款竞品公开评论，可直接生成。",
                            "missing_sources": [],
                        }
                    return {
                        "readiness_status": "blocked",
                        "readiness_label_cn": "需先接入数据源",
                        "readiness_note_cn": "需接入本品与至少 1 款竞品公开评论后方可生成竞品动态周报。",
                        "missing_sources": ["本品与竞品公开评论"],
                    }
                if tpl_code == 5:
                    has_lp = self.listing_pack is not None and not (real_only and "LISTING_PACK" in cal_codes)
                    if has_own_public_reviews and len(comp_pids_with_reviews) >= 3 and has_pre_qa and has_lp:
                        return {
                            "readiness_status": "ready",
                            "readiness_label_cn": "数据就绪 · 可生成",
                            "readiness_note_cn": "已具备分站点好评卖点、售前问答与卖点宣称数据，可直接生成完整优化包。",
                            "missing_sources": [],
                        }
                    if has_own_public_reviews and len(comp_pids_with_reviews) >= 3:
                        miss = []
                        if not has_lp:
                            miss.append("卖点宣称与 A+ 文案")
                        if not has_pre_qa:
                            miss.append("站内问答（Q&A）")
                        return {
                            "readiness_status": "partial",
                            "readiness_label_cn": "部分维度待接入",
                            "readiness_note_cn": "已具备本品与竞品公开评论，可先生成纯净卖点与对比优化建议；缺失增强章节将自动隐藏。",
                            "missing_sources": miss,
                        }
                    return {
                        "readiness_status": "blocked",
                        "readiness_label_cn": "需先接入数据源",
                        "readiness_note_cn": "需接入本品与 ≥ 3 款竞品公开评论后方可生成。",
                        "missing_sources": ["本品公开评论", "≥ 3 款竞品公开评论"],
                    }
                if tpl_code == 2:
                    if len(countries_ws) >= 2:
                        return {
                            "readiness_status": "ready" if has_logistics_batch else "partial",
                            "readiness_label_cn": "数据就绪 · 可生成" if has_logistics_batch else "部分维度待接入",
                            "readiness_note_cn": f"已覆盖 {len(countries_ws)} 个站点公开评论（{', '.join(sorted(countries_ws)[:6])}），可直接生成跨站差异分析。",
                            "missing_sources": [] if has_logistics_batch else ["分站点退货与广告词（可选增强）"],
                        }
                    return {
                        "readiness_status": "blocked",
                        "readiness_label_cn": "需先接入数据源",
                        "readiness_note_cn": "需至少接入 2 个站点的公开评论后方可生成站点进入与扩张报告。",
                        "missing_sources": ["≥ 2 个站点公开评论"],
                    }
                if tpl_code == 6:
                    if has_social:
                        return {
                            "readiness_status": "ready",
                            "readiness_label_cn": "数据就绪 · 可生成",
                            "readiness_note_cn": "已接入站外社区/社媒公开讨论与公开评论，可直接生成。",
                            "missing_sources": [],
                        }
                    return {
                        "readiness_status": "blocked",
                        "readiness_label_cn": "需先接入数据源",
                        "readiness_note_cn": "尚未接入 Reddit 等站外社区讨论数据源，暂不支持生成真实报告。",
                        "missing_sources": ["社区/社媒公开讨论"],
                    }
                if tpl_code == 7:
                    if has_own_public_reviews and has_private_after_sales and has_logistics_batch:
                        return {
                            "readiness_status": "ready",
                            "readiness_label_cn": "数据就绪 · 可生成",
                            "readiness_note_cn": "本品公开评论、私有售后与物流/批次明细均已就绪，可直接生成。",
                            "missing_sources": [],
                        }
                    if has_own_public_reviews and has_private_after_sales:
                        return {
                            "readiness_status": "partial",
                            "readiness_label_cn": "部分维度待接入",
                            "readiness_note_cn": "已具备本品公开评论与私有售后反馈，可先生成质量事件复盘；批次 RR 与履约矩阵待上传 CSV 后点亮。",
                            "missing_sources": ["生产批次表与物流履约表（可选增强）"],
                        }
                    return {
                        "readiness_status": "blocked",
                        "readiness_label_cn": "需先接入数据源",
                        "readiness_note_cn": "需至少接入本品公开评论与 1 项私有售后渠道（工单/退货/买家消息）后方可生成。",
                        "missing_sources": ["本品公开评论", "至少 1 项私有售后数据源"],
                    }
                # tpl_code == 8: AI Search Visibility
                if has_ai_vis:
                    return {
                        "readiness_status": "ready",
                        "readiness_label_cn": "数据就绪 · 可生成",
                        "readiness_note_cn": "AI 搜索多平台采样已入库，可直接生成。",
                        "missing_sources": [],
                    }
                return {
                    "readiness_status": "blocked",
                    "readiness_label_cn": "需先接入数据源",
                    "readiness_note_cn": "尚未接入 AI 搜索多平台采样数据，暂不支持生成真实报告。",
                    "missing_sources": ["AI 搜索多平台采样"],
                }

            tiers = [("标准", "标准"), ("深度", "深度"), ("全量", "全量")]
            templates_out = []
            for code, tpl in sorted(REPORT_TEMPLATES.items()):
                readiness = _readiness_for(code)
                is_blocked = readiness["readiness_status"] == "blocked"
                tier_rows = []
                for key, label in tiers:
                    q = quote_report_billing(self.db, tenant_id, workspace_id, code, tier=key)
                    tier_rows.append(
                        {
                            "tier": key,
                            "label_cn": label,
                            "available": bool(q["available"] and not is_blocked),
                            "catalog_credits_price": q["catalog_credits_price"],
                            "effective_credits_price": q["effective_credits_price"],
                            "is_first_free": q["is_first_free"],
                            "pricing_pending_t1": q["pricing_pending_t1"],
                        }
                    )
                templates_out.append(
                    {
                        "template_code": code,
                        "name_cn": tpl["name_cn"],
                        "tiers": tier_rows,
                        **readiness,
                    }
                )
            return 200, {
                "first_report_free_available": billing["first_report_free_available"],
                "published_reports_count": billing["published_reports_count"],
                "subscription_tier": billing["current_subscription_tier"],
                "subscription_name_cn": billing["current_subscription_name_cn"],
                "pricing_pending_t1": billing["pricing_pending_t1"],
                "data_lineage": serialize_lineage_for_api(lineage_ctx),
                "templates": templates_out,
            }

        if m == "GET" and clean_path.startswith("/api/v1/workbench/reports/"):
            report_id = clean_path.rsplit("/", 1)[1]
            res = self._cap_get_report(tenant_id, workspace_id, {"report_id": report_id})
            if res.get("report_id") is None:
                return 404, {"error": "not_found", "message": f"Report '{report_id}' not found"}
            return 200, res

        if m == "GET" and clean_path == "/api/v1/workbench/connections":
            raw_voices_all = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
            lineage_ctx = self._lineage_ctx(params, raw_voices_all)
            real_only = lineage_ctx.get("active_mode") == "real_only"
            cal_domains = lineage_ctx.get("calibrated_domains") or frozenset() if real_only else frozenset()
            cal_codes = lineage_ctx.get("calibrated_codes") or frozenset() if real_only else frozenset()
            conn_out = list_connections(
                self.db,
                tenant_id,
                workspace_id,
                exclude_domains=sorted(cal_domains),
                exclude_codes=sorted(cal_codes),
            )
            seller_rows = self.db.tenant_select("seller_table_rows", tenant_id=tenant_id, workspace_id=workspace_id)
            ai_runs = self.db.tenant_select("ai_visibility_runs", tenant_id=tenant_id, workspace_id=workspace_id)
            ai_answers = self.db.tenant_select("ai_visibility_answers", tenant_id=tenant_id, workspace_id=workspace_id)
            if real_only:
                dc = dict(conn_out.get("domain_counts") or {})
                for d in cal_domains:
                    dc[d] = 0
                if "D13" in cal_codes:
                    dc["ads_search_terms"] = 0
                conn_out["domain_counts"] = dc
            conn_out["data_lineage"] = serialize_lineage_for_api(lineage_ctx)
            conn_out["extended_scenarios"] = build_extended_scenarios(
                raw_voices_all, seller_rows, ai_runs, ai_answers, lineage_ctx
            )
            return 200, conn_out

        if m == "POST" and clean_path == "/api/v1/workbench/connections/amazon-messages/relay":
            return setup_relay(self.db, self.connector_config, tenant_id, workspace_id, user_id, params.get("region"))

        if m == "POST" and clean_path == "/api/v1/workbench/connections/edesk":
            return connect_edesk(self.db, self.connector_config, tenant_id, workspace_id, user_id, params.get("api_token"))

        if m == "POST" and clean_path == "/api/v1/workbench/connections/amazon-ads/authorize":
            return ads_authorize(self.connector_config, tenant_id, workspace_id, user_id, params.get("region"))

        if m == "POST" and clean_path == "/api/v1/workbench/connections/amazon-ads/callback":
            return ads_callback(
                self.db, self.connector_config, tenant_id, workspace_id, user_id, params.get("code"), params.get("state")
            )

        if m == "POST" and clean_path.startswith("/api/v1/workbench/connections/") and clean_path.endswith("/sync"):
            connection_id = clean_path[len("/api/v1/workbench/connections/") : -len("/sync")]
            return sync_connection(self.db, self.connector_config, tenant_id, workspace_id, user_id, connection_id)

        if m == "POST" and clean_path.startswith("/api/v1/workbench/connections/") and clean_path.endswith(
            "/disconnect"
        ):
            connection_id = clean_path[len("/api/v1/workbench/connections/") : -len("/disconnect")]
            return disconnect_connection(
                self.db, tenant_id, workspace_id, user_id, role, connection_id, params.get("delete_data")
            )

        if m == "GET" and clean_path == "/api/v1/workbench/uploads":
            raw_voices_all = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
            lineage_ctx = self._lineage_ctx(params, raw_voices_all)
            real_only = lineage_ctx.get("active_mode") == "real_only"
            cal_codes = sorted(lineage_ctx.get("calibrated_codes") or frozenset()) if real_only else []
            up_out = list_uploads(self.db, tenant_id, workspace_id, exclude_codes=cal_codes)
            return 200, up_out

        if m == "POST" and clean_path == "/api/v1/workbench/uploads":
            return import_upload(self.db, tenant_id, workspace_id, user_id, role, params)

        if m == "POST" and clean_path.startswith("/api/v1/workbench/uploads/") and clean_path.endswith(
            "/withdraw"
        ):
            upload_id = clean_path[len("/api/v1/workbench/uploads/") : -len("/withdraw")]
            return withdraw_upload(self.db, tenant_id, workspace_id, user_id, role, upload_id)

        if m == "GET" and clean_path == "/api/v1/workbench/products":
            slice_filters = _parse_slice_filters(params)
            raw_voices_all = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
            lineage_ctx = self._lineage_ctx(params, raw_voices_all)
            orders_ws = self._load_orders(tenant_id, workspace_id, lineage_ctx)
            view = build_products_view(
                *self._product_tables(tenant_id, workspace_id, params=params),
                orders=orders_ws,
                **slice_filters,
            )
            view["data_freshness"] = self._build_freshness(tenant_id, workspace_id, lineage_ctx)
            view["data_lineage"] = serialize_lineage_for_api(lineage_ctx)
            return 200, view

        if m == "GET" and clean_path.startswith("/api/v1/workbench/products/"):
            product_id = clean_path.rsplit("/", 1)[1]
            slice_filters = _parse_slice_filters(params)
            raw_voices_all = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
            lineage_ctx = self._lineage_ctx(params, raw_voices_all)
            orders_ws = self._load_orders(tenant_id, workspace_id, lineage_ctx)
            tables = self._product_tables(tenant_id, workspace_id, params=params)
            detail = build_product_detail(
                product_id,
                *tables,
                orders=orders_ws,
                **slice_filters,
                quote_page=int(params.get("quote_page") or 1),
                quote_page_size=int(params.get("quote_page_size") or 50),
                quote_theme=params.get("quote_theme"),
                quote_sentiment=params.get("quote_sentiment"),
                quote_rating=params.get("quote_rating"),
                quote_lang=params.get("quote_lang"),
                quote_source=params.get("quote_source"),
                quote_keyword=params.get("quote_keyword"),
                quote_sort=str(params.get("quote_sort") or "latest"),
            )
            if detail is None:
                return 404, {"error": "not_found", "message": f"Product '{product_id}' not found"}
            prod_row = next((p for p in tables[0] if str(p["product_id"]) == str(product_id)), None)
            if prod_row is not None:
                p_voices = [v for v in tables[1] if str(v.get("product_id")) == str(product_id)]
                p_vids = {str(v["voice_id"]) for v in p_voices}
                p_labels = [lb for lb in countable_labels(tables[2]) if str(lb.get("voice_id")) in p_vids]
                seller_rows = self.db.tenant_select("seller_table_rows", tenant_id=tenant_id, workspace_id=workspace_id)
                ad_rows = self.db.tenant_select("ad_search_term_rows", tenant_id=tenant_id, workspace_id=workspace_id)
                comp_titles = [str(p["title"]) for p in tables[0] if int(p.get("is_own_product") or 0) == 0]
                detail["extended_diagnostics"] = build_product_extended_diagnostics(
                    prod_row,
                    p_voices,
                    p_labels,
                    seller_rows,
                    ad_rows,
                    lineage_ctx,
                    listing_pack=self.listing_pack,
                    competitor_titles=comp_titles,
                )
            detail["data_lineage"] = serialize_lineage_for_api(lineage_ctx)
            return 200, detail

        if m == "GET" and clean_path == "/api/v1/workbench/actions":
            return 200, self._cap_get_effect_review(tenant_id, workspace_id, params)

        if m == "POST" and clean_path == "/api/v1/workbench/reports/generate":
            try:
                template_code = int(params.get("template_code", 1))
            except (TypeError, ValueError):
                return 400, {"error": "bad_request", "message": "template_code must be 1..8"}
            if template_code not in REPORT_TEMPLATES:
                return 400, {"error": "bad_request", "message": "template_code must be 1..8"}
            base_payload = dict(params.get("payload") or params)
            if "tier" not in base_payload and params.get("tier"):
                base_payload["tier"] = params.get("tier")
            payload = self._report_payload_from_workspace(
                tenant_id, workspace_id, template_code, base_payload
            )
            try:
                published = generate_and_publish_report(
                    self.db,
                    tenant_id=tenant_id,
                    workspace_id=workspace_id,
                    template_code=template_code,
                    payload=payload,
                    tier=str(params.get("tier") or "标准"),
                    estimated_cost_usd=params.get("estimated_cost_usd"),
                    budget_limit_usd=params.get("budget_limit_usd"),
                    param_version=params.get("param_version"),
                )
                return 200, published
            except BudgetCircuitBreakerError as exc:
                return 402, {
                    "error": "budget_circuit_breaker",
                    "message": str(exc),
                    "cost_usd": exc.cost_usd,
                    "budget_limit_usd": exc.budget_limit_usd,
                }
            except PublishGateError as exc:
                err_body: Dict[str, Any] = {"error": "publish_gate_failed", "message": str(exc)}
                failed_checks = getattr(exc, "failed_checks", None)
                if failed_checks:
                    err_body["failed_checks"] = failed_checks
                return 422, err_body
            except ValueError as exc:
                return 400, {"error": "bad_request", "message": str(exc)}

        if m == "POST" and clean_path == "/api/v1/workbench/freshness/refresh":
            raw_voices_all = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
            lineage_ctx = self._lineage_ctx(params, raw_voices_all)
            real_only = lineage_ctx.get("active_mode") == "real_only"
            cal_doms = sorted(lineage_ctx.get("calibrated_domains") or frozenset()) if real_only else []
            cal_codes = sorted(lineage_ctx.get("calibrated_codes") or frozenset()) if real_only else []
            return refresh_workspace_connections(
                self.db,
                tenant_id,
                workspace_id,
                user_id,
                role,
                exclude_domains=cal_doms,
                exclude_codes=cal_codes,
            )

        if m == "POST" and clean_path == "/api/v1/workbench/actions/handoff":
            # Server-side L1/L2 authorization enforcement (P1-12)
            auth_cfg = self._get_expert_auth(tenant_id, workspace_id)
            if not auth_cfg["l1_summary"]:
                return 403, {
                    "error": "expert_auth_l1_disabled",
                    "message": "L1 基础交接授权已关闭，请先在右上角「Sage App 专家」中重新开启 L1 授权后再派单。",
                }
            product_id = str(params.get("product_id") or "")
            title = str(params.get("title") or "").strip()
            if not product_id or not title:
                return 400, {
                    "error": "bad_request",
                    "message": "product_id and title are required for Sage App handoff",
                }
            severity = str(params.get("severity") or "P2").upper()
            item_type = str(params.get("item_type") or "improve")
            if severity not in {"P0", "P1", "P2", "P3"} or item_type not in {
                "risk",
                "improve",
                "logistics",
                "action",
            }:
                return 400, {
                    "error": "bad_request",
                    "message": "severity must be P0-P3 and item_type one of risk/improve/logistics/action",
                }
            owned = self.db.tenant_select(
                "monitored_products",
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                where="product_id = ?",
                params=(product_id,),
            )
            if not owned:
                return 404, {"error": "not_found", "message": f"Product '{product_id}' not found"}
            theme_id = params.get("theme_id")
            safe_title, _ = redact_pii(title)

            force_duplicate = _parse_bool(params.get("force_duplicate"))
            duplicate_reason = str(params.get("duplicate_reason") or "").strip()
            if theme_id:
                existing_rows = self.db.tenant_select(
                    "action_items",
                    tenant_id=tenant_id,
                    workspace_id=workspace_id,
                    where="product_id = ? AND theme_id = ? AND status NOT IN ('closed', 'improved')",
                    params=(product_id, str(theme_id)),
                    order_by="created_at DESC",
                )
                is_opp_dir = item_type == "action"
                same_dir = [
                    r for r in existing_rows
                    if (str(r.get("item_type") or "") == "action") == is_opp_dir
                ]
                if same_dir:
                    if not force_duplicate:
                        ex = same_dir[0]
                        return 409, {
                            "error": "duplicate_active_handoff",
                            "message": "该议题已有进行中的交接记录，无需重复提交。你可以补充说明或前往效果回看查看进度。",
                            "existing_action": {
                                "action_id": ex["action_id"],
                                "status": ex["status"],
                                "status_cn": STATUS_CN_MAP.get(str(ex["status"]), str(ex["status"])),
                                "created_at": str(ex["created_at"]),
                                "title": str(ex["title"]),
                            },
                        }
                    if not duplicate_reason:
                        return 400, {
                            "error": "duplicate_reason_required",
                            "message": "重新发起新交接单时必须填写重开原因。",
                        }

            action_id = f"act_{uuid.uuid4().hex[:12]}"
            app_task_id = f"app_tsk_{uuid.uuid4().hex[:10]}"
            sla_hours = _SLA_HOURS_BY_SEVERITY.get(severity, 72)
            sla_due_at = (datetime.now(timezone.utc) + timedelta(hours=sla_hours)).isoformat()

            # Stage 1-6: Compute immutable baseline snapshot on BOTH public-review apples-to-apples
            # and all-channel Unique Labeled Voices; primary baseline uses public reviews when present
            # so Drawer header, frozen baseline, and Effect Review share one identical primary metric.
            _prods, raw_vs, all_lbs, _ths, _acts = self._product_tables(tenant_id, workspace_id)
            clean_vs, _ = filter_voices(raw_vs, include_vine=False)
            prod_vs = [v for v in clean_vs if str(v["product_id"]) == product_id]
            prod_vids = {str(v["voice_id"]) for v in prod_vs}
            pub_prod_vids = {
                str(v["voice_id"])
                for v in prod_vs
                if str(v.get("source_domain") or "review").lower() == "review"
            }
            cnt_lbs = [lb for lb in countable_labels(all_lbs) if str(lb["voice_id"]) in prod_vids]
            unique_labeled_vids = {str(lb["voice_id"]) for lb in cnt_lbs}
            pub_unique_labeled_vids = {str(lb["voice_id"]) for lb in cnt_lbs if str(lb["voice_id"]) in pub_prod_vids}
            rated_vals = [float(v["rating"]) for v in prod_vs if v.get("rating") is not None]
            baseline_avg_rating = round(sum(rated_vals) / len(rated_vals), 2) if rated_vals else None
            target_sent = "positive" if item_type == "action" else "negative"
            baseline_public_rate_pct: Optional[float] = None
            baseline_public_numerator: Optional[int] = None
            baseline_public_samples: Optional[int] = None
            baseline_all_channel_rate_pct: Optional[float] = None
            baseline_all_channel_numerator: Optional[int] = None
            baseline_all_channel_samples: Optional[int] = None
            if theme_id and unique_labeled_vids:
                all_samples = len(unique_labeled_vids)
                matched_vids: List[str] = []
                matched_pub_vids: List[str] = []
                seen_mv: Set[str] = set()
                seen_pub_mv: Set[str] = set()
                for lb in cnt_lbs:
                    vid_m = str(lb["voice_id"])
                    if str(lb["theme_id"]) == str(theme_id) and str(lb.get("sentiment")) == target_sent:
                        if vid_m not in seen_mv:
                            seen_mv.add(vid_m)
                            matched_vids.append(vid_m)
                        if vid_m in pub_unique_labeled_vids and vid_m not in seen_pub_mv:
                            seen_pub_mv.add(vid_m)
                            matched_pub_vids.append(vid_m)
                baseline_all_channel_numerator = len(matched_vids)
                baseline_all_channel_samples = all_samples
                baseline_all_channel_rate_pct = round((len(matched_vids) / all_samples) * 100.0, 2)
                if pub_unique_labeled_vids:
                    baseline_public_numerator = len(matched_pub_vids)
                    baseline_public_samples = len(pub_unique_labeled_vids)
                    baseline_public_rate_pct = round((len(matched_pub_vids) / len(pub_unique_labeled_vids)) * 100.0, 2)
                    baseline_rate_pct = baseline_public_rate_pct
                    baseline_samples = baseline_public_samples
                else:
                    baseline_rate_pct = baseline_all_channel_rate_pct
                    baseline_samples = baseline_all_channel_samples
                quote_ids = matched_vids[:5]
            elif rated_vals:
                pub_rated_vs = [v for v in prod_vs if v.get("rating") is not None and str(v.get("source_domain") or "review").lower() == "review"]
                neg_vs = [v for v in prod_vs if v.get("rating") is not None and float(v["rating"]) <= 2.0]
                baseline_all_channel_numerator = len(neg_vs)
                baseline_all_channel_samples = len(rated_vals)
                baseline_all_channel_rate_pct = round((len(neg_vs) / len(rated_vals)) * 100.0, 2)
                if pub_rated_vs:
                    pub_neg_vs = [v for v in pub_rated_vs if float(v["rating"]) <= 2.0]
                    baseline_public_numerator = len(pub_neg_vs)
                    baseline_public_samples = len(pub_rated_vs)
                    baseline_public_rate_pct = round((len(pub_neg_vs) / len(pub_rated_vs)) * 100.0, 2)
                    baseline_rate_pct = baseline_public_rate_pct
                    baseline_samples = baseline_public_samples
                else:
                    baseline_rate_pct = baseline_all_channel_rate_pct
                    baseline_samples = baseline_all_channel_samples
                quote_ids = [str(v["voice_id"]) for v in neg_vs[:5]]
            else:
                baseline_samples = 0
                baseline_rate_pct = None
                quote_ids = []

            raw_selected_qids = params.get("selected_quote_ids")
            if not auth_cfg["l2_quotes_metrics"]:
                # Server-side L2 enforcement: physically strip attached quotes when L2 is disabled
                quote_ids = []
            elif isinstance(raw_selected_qids, list) and raw_selected_qids:
                valid_selected = [
                    str(qid) for qid in raw_selected_qids if str(qid) in prod_vids
                ][:10]
                if valid_selected:
                    quote_ids = valid_selected

            raw_note = str(params.get("confirmed_cause_note") or "").strip()
            raw_expert = str(params.get("expert_name") or "").strip()
            if raw_expert:
                safe_expert, _ = redact_pii(raw_expert)
                if f"[指定专家] {safe_expert}" not in raw_note:
                    raw_note = f"[指定专家] {safe_expert}" + (f"\n{raw_note}" if raw_note else "")
            if force_duplicate and duplicate_reason:
                raw_note = f"[二次发起原因] {duplicate_reason}" + (f"\n{raw_note}" if raw_note else "")
            safe_note = redact_pii(raw_note)[0] if raw_note else None
            snapshot_id = f"snap_{uuid.uuid4().hex[:12]}"

            with self.db.transaction():
                self.db.execute(
                    """
                    INSERT INTO action_items (
                        action_id, tenant_id, workspace_id, item_type, severity,
                        product_id, theme_id, app_task_id, title, sla_due_at, status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_handoff')
                    """,
                    (
                        action_id,
                        tenant_id,
                        workspace_id,
                        item_type,
                        severity,
                        product_id,
                        theme_id,
                        app_task_id,
                        safe_title,
                        sla_due_at,
                    ),
                )
                self.db.execute(
                    """
                    INSERT INTO action_handoff_snapshots (
                        snapshot_id, tenant_id, workspace_id, action_id, product_id, theme_id,
                        baseline_rate_pct, baseline_avg_rating, baseline_samples,
                        baseline_public_rate_pct, baseline_public_numerator, baseline_public_samples,
                        baseline_all_channel_rate_pct, baseline_all_channel_numerator, baseline_all_channel_samples,
                        quote_ids_json, confirmed_cause_note
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        snapshot_id,
                        tenant_id,
                        workspace_id,
                        action_id,
                        product_id,
                        theme_id,
                        baseline_rate_pct,
                        baseline_avg_rating,
                        baseline_samples,
                        baseline_public_rate_pct,
                        baseline_public_numerator,
                        baseline_public_samples,
                        baseline_all_channel_rate_pct,
                        baseline_all_channel_numerator,
                        baseline_all_channel_samples,
                        json.dumps(quote_ids, ensure_ascii=False),
                        safe_note,
                    ),
                )

            write_audit_log(
                self.db,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                actor_id=user_id,
                actor_type="user",
                action="workbench_action_handoff",
                resource_type="action_items",
                resource_id=action_id,
                status="allowed",
                details={"app_task_id": app_task_id, "severity": severity, "snapshot_id": snapshot_id},
            )

            baseline_snapshot = {
                "snapshot_id": snapshot_id,
                "action_id": action_id,
                "product_id": product_id,
                "theme_id": theme_id,
                "baseline_rate_pct": baseline_rate_pct,
                "baseline_avg_rating": baseline_avg_rating,
                "baseline_samples": baseline_samples,
                "baseline_public_rate_pct": baseline_public_rate_pct,
                "baseline_public_numerator": baseline_public_numerator,
                "baseline_public_samples": baseline_public_samples,
                "baseline_all_channel_rate_pct": baseline_all_channel_rate_pct,
                "baseline_all_channel_numerator": baseline_all_channel_numerator,
                "baseline_all_channel_samples": baseline_all_channel_samples,
                "quote_ids": quote_ids,
                "confirmed_cause_note": safe_note,
            }

            return 201, {
                "action_id": action_id,
                "app_task_id": app_task_id,
                "status": "pending_handoff",
                "status_cn": STATUS_CN_MAP["pending_handoff"],
                "severity": severity,
                "sla_due_at": sla_due_at,
                "retest_schedule_cn": str(RETEST_SCHEDULE_CONFIG["label_cn"]),
                "baseline_snapshot": baseline_snapshot,
                "sage_app_handoff_package": {
                    "source": "voc_workbench",
                    "action_id": action_id,
                    "app_task_id": app_task_id,
                    "product_id": product_id,
                    "theme_id": theme_id,
                    "title": safe_title,
                    "severity": severity,
                    "sla_due_at": sla_due_at,
                    "retest_schedule_cn": str(RETEST_SCHEDULE_CONFIG["label_cn"]),
                    "baseline_snapshot": baseline_snapshot,
                },
            }

        if m == "GET" and clean_path == "/api/v1/auth/me":
            return 200, {
                "user_id": user_id,
                "role": role,
                "role_cn": _ROLE_CN.get(role, role),
                "workspace_id": workspace_id,
                "permissions": {
                    "run_reports": role in _OPERATOR_ROLES,
                    "handoff": role in _OPERATOR_ROLES,
                    "manage_connections": role in _ADMIN_ROLES,
                },
            }

        if m == "POST" and clean_path == "/api/v1/auth/logout":
            session = self._session_for(hdrs)
            revoke = getattr(self.token_store, "revoke", None)
            token = (hdrs.get("Authorization") or hdrs.get("authorization") or "").split(" ", 1)[-1].strip()
            revoked = bool(session and callable(revoke) and revoke(token))
            return 200, {"logged_out": True, "session_revoked": revoked}

        if m == "POST" and clean_path == "/api/v1/workbench/events":
            return record_client_event(
                self.db, tenant_id=tenant_id, workspace_id=workspace_id, user_id=user_id,
                user_role=role, params=params,
            )

        if m == "GET" and clean_path == "/api/v1/internal/metrics":
            if role != "internal_ops":
                return 403, {"error": "forbidden", "message": "Internal metrics are limited to Sage operations"}
            return 200, internal_metrics(self.db)

        if m == "POST" and clean_path.startswith("/api/v1/workbench/actions/") and clean_path.endswith("/note"):
            return self._append_action_note(clean_path, params, tenant_id, workspace_id, user_id, role)

        if m == "POST" and clean_path.startswith("/api/v1/workbench/actions/") and clean_path.endswith(
            ("/status", "/retest")
        ):
            return self._action_callback(clean_path, params, tenant_id, workspace_id, user_id, role)

        return 404, {"error": "not_found", "message": f"No route for {m} {clean_path}"}

    def _append_action_note(
        self,
        clean_path: str,
        params: Mapping[str, Any],
        tenant_id: str,
        workspace_id: str,
        user_id: str,
        role: str,
    ) -> Tuple[int, Dict[str, Any]]:
        """Append redacted supplemental context to an existing handed-off action instead of duplicating it."""
        if role not in _OPERATOR_ROLES:
            return 403, {"error": "forbidden", "message": "Only admin/operator can append notes"}
        parts = [p for p in clean_path.split("/") if p]
        if len(parts) < 6:
            return 404, {"error": "not_found", "message": "Invalid action path"}
        action_id = parts[4]
        raw_note = str(params.get("note") or "").strip()
        if not raw_note:
            return 400, {"error": "bad_request", "message": "请填写需要补充的说明或原话上下文。"}
        rows = self.db.tenant_select(
            "action_items",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            where="action_id = ?",
            params=(action_id,),
        )
        if not rows:
            return 404, {"error": "not_found", "message": f"Action '{action_id}' not found"}
        action_row = rows[0]
        safe_addition, _ = redact_pii(raw_note)
        ts_short = datetime.now(timezone.utc).strftime("%m-%d %H:%M")
        entry = f"[追加 {ts_short}] {safe_addition}"
        snaps = self.db.tenant_select(
            "action_handoff_snapshots",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            where="action_id = ?",
            params=(action_id,),
        )
        with self.db.transaction():
            if snaps:
                prev = str(snaps[0].get("confirmed_cause_note") or "").strip()
                merged = f"{prev}\n{entry}" if prev else entry
                self.db.execute(
                    """
                    UPDATE action_handoff_snapshots
                    SET confirmed_cause_note = ?
                    WHERE tenant_id = ? AND workspace_id = ? AND snapshot_id = ?
                    """,
                    (merged, tenant_id, workspace_id, snaps[0]["snapshot_id"]),
                )
            else:
                merged = entry
                self.db.execute(
                    """
                    INSERT INTO action_handoff_snapshots (
                        snapshot_id, tenant_id, workspace_id, action_id, product_id, theme_id,
                        baseline_rate_pct, baseline_avg_rating, baseline_samples,
                        quote_ids_json, confirmed_cause_note
                    )
                    VALUES (?, ?, ?, ?, ?, ?, NULL, NULL, 0, '[]', ?)
                    """,
                    (
                        f"snap_{uuid.uuid4().hex[:12]}",
                        tenant_id,
                        workspace_id,
                        action_id,
                        action_row["product_id"],
                        action_row["theme_id"],
                        merged,
                    ),
                )
        write_audit_log(
            self.db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            actor_id=user_id,
            actor_type="user",
            action="action_note_append",
            resource_type="action_items",
            resource_id=action_id,
            status="allowed",
            details={"length": len(safe_addition)},
        )
        return 200, {"action_id": action_id, "confirmed_cause_note": merged, "updated": True}

    def _correct_voice_label(
        self,
        tenant_id: str,
        workspace_id: str,
        user_id: str,
        role: str,
        params: Mapping[str, Any],
    ) -> Tuple[int, Dict[str, Any]]:
        """Write seller human label correction directly into label_results (label_method='human', is_countable=1)."""
        voice_id = str(params.get("voice_id") or "").strip()
        theme_id = str(params.get("theme_id") or "").strip()
        prev_theme_id = str(params.get("previous_theme_id") or "").strip() or None
        raw_sent = str(params.get("sentiment") or "").strip().lower()
        claim_id = str(params.get("claim_id") or voice_id).strip()

        if not voice_id or not theme_id:
            return 400, {"error": "bad_request", "message": "voice_id and theme_id are required"}

        voices = self.db.tenant_select(
            "voices",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            where="voice_id = ?",
            params=(voice_id,),
        )
        if not voices:
            return 404, {"error": "not_found", "message": f"Voice '{voice_id}' not found"}
        voice = voices[0]

        tenant_themes = {
            str(t["theme_id"]): t
            for t in self.db.tenant_select("theme_trees", tenant_id=tenant_id, workspace_id=workspace_id)
        }
        tmeta = tenant_themes.get(theme_id) or _CORE_THEMES_BY_ID.get(theme_id)
        if tmeta is None:
            return 400, {"error": "bad_request", "message": f"Unknown theme_id '{theme_id}'"}

        if raw_sent and raw_sent not in ("positive", "neutral", "negative", "mixed"):
            return 400, {"error": "bad_request", "message": "sentiment must be positive/neutral/negative/mixed"}

        existing_labels = self.db.tenant_select(
            "label_results",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            where="voice_id = ?",
            params=(voice_id,),
        )
        target_row = None
        if prev_theme_id:
            target_row = next((r for r in existing_labels if str(r["theme_id"]) == prev_theme_id), None)
        if target_row is None:
            target_row = next(
                (r for r in existing_labels if int(r.get("is_countable") or 0) == 1),
                existing_labels[0] if existing_labels else None,
            )

        if raw_sent:
            sentiment = raw_sent
        elif target_row is not None:
            sentiment = str(target_row.get("sentiment") or "neutral")
        elif voice.get("rating") is not None:
            r = float(voice["rating"])
            sentiment = "positive" if r >= 4.0 else ("negative" if r <= 2.0 else "neutral")
        else:
            sentiment = "neutral"

        intent = "defect" if sentiment == "negative" else ("praise" if sentiment == "positive" else "general")

        with self.db.transaction():
            if theme_id not in tenant_themes:
                self.db.execute(
                    """
                    INSERT OR IGNORE INTO theme_trees (
                        theme_id, tenant_id, workspace_id, layer, parent_id,
                        name_cn, name_en, definition, dept_owner, risk_level,
                        gate_status, confidence_floor
                    ) VALUES (?, ?, ?, 'core', NULL, ?, ?, ?, ?, ?, 'passed', ?)
                    """,
                    (
                        theme_id,
                        tenant_id,
                        workspace_id,
                        str(tmeta.get("name_cn") or theme_id),
                        str(tmeta.get("name_en") or theme_id),
                        str(tmeta.get("definition") or ""),
                        str(tmeta.get("dept_owner") or "Quality & Compliance"),
                        str(tmeta.get("risk_level") or "P2"),
                        float(tmeta.get("confidence_floor") or 0.7),
                    ),
                )
            if target_row is not None:
                label_id = str(target_row["label_id"])
                self.db.execute(
                    """
                    UPDATE label_results
                    SET theme_id = ?,
                        sentiment = ?,
                        intent = ?,
                        confidence = 1.0,
                        label_method = 'human',
                        is_countable = 1,
                        model_version = 'human_correction',
                        api_route = 'HUMAN'
                    WHERE label_id = ? AND tenant_id = ? AND workspace_id = ?
                    """,
                    (theme_id, sentiment, intent, label_id, tenant_id, workspace_id),
                )
            else:
                label_id = f"lbl_hum_{uuid.uuid4().hex[:10]}"
                self.db.execute(
                    """
                    INSERT INTO label_results (
                        label_id, tenant_id, workspace_id, voice_id, theme_id,
                        sentiment, intensity, intent, persona, confidence,
                        label_method, is_countable, model_version, api_route
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'parent', 1.0, 'human', 1, 'human_correction', 'HUMAN')
                    """,
                    (
                        label_id,
                        tenant_id,
                        workspace_id,
                        voice_id,
                        theme_id,
                        sentiment,
                        4 if sentiment == "negative" else 3,
                        intent,
                    ),
                )

        record_event(
            self.db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            user_id=user_id,
            user_role=role,
            event_name="wb_label_feedback",
            props={"theme_id": theme_id, "feedback_type": "wrong_label", "claim_id": claim_id},
            origin="client",
        )
        write_audit_log(
            self.db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            actor_id=user_id,
            actor_type="user",
            action="workbench_label_correct",
            resource_type="label_results",
            resource_id=label_id,
            status="allowed",
            details={
                "voice_id": voice_id,
                "previous_theme_id": prev_theme_id,
                "theme_id": theme_id,
                "sentiment": sentiment,
            },
        )
        return 200, {
            "label_id": label_id,
            "voice_id": voice_id,
            "product_id": voice["product_id"],
            "theme_id": theme_id,
            "theme_name_cn": str(tmeta.get("name_cn") or theme_id),
            "sentiment": sentiment,
            "label_method": "human",
            "is_countable": 1,
            "updated": True,
        }

    def _action_callback(
        self,
        clean_path: str,
        params: Mapping[str, Any],
        tenant_id: str,
        workspace_id: str,
        user_id: str,
        role: str,
    ) -> Tuple[int, Dict[str, Any]]:
        """Sage App reports execution status and retest readings back for effect review."""
        action_id, _, kind = clean_path[len("/api/v1/workbench/actions/") :].rpartition("/")
        rows = self.db.tenant_select(
            "action_items", tenant_id=tenant_id, workspace_id=workspace_id,
            where="action_id = ?", params=(action_id,),
        )
        if not rows:
            return 404, {"error": "not_found", "message": f"Action '{action_id}' not found"}
        try:
            if kind == "status":
                app_status = str(params.get("app_status") or "").strip()
                if not app_status:
                    return 400, {"error": "bad_request", "message": "app_status is required"}
                result = sync_app_task_status(
                    self.db, action_id, app_status, params.get("launched_at"),
                    tenant_id=tenant_id, workspace_id=workspace_id,
                )
            else:
                current, baseline = float(params["current_rate"]), float(params["baseline_rate"])
                if not (0.0 <= current <= 1.0 and 0.0 <= baseline <= 1.0):
                    raise ValueError("rates must be between 0 and 1")
                result = run_n9_retest(rows[0], current, baseline, db=self.db)
                result["eval_method"] = str(params.get("eval_method") or "prepost")
        except InvalidStateTransitionError as exc:
            return 409, {"error": "conflict", "message": str(exc)}
        except (KeyError, TypeError, ValueError) as exc:
            return 400, {"error": "bad_request", "message": str(exc)}
        write_audit_log(
            self.db, tenant_id=tenant_id, workspace_id=workspace_id, actor_id=user_id,
            actor_type="user", action=f"workbench_action_{kind}", resource_type="action_items",
            resource_id=action_id, status="allowed",
        )
        result.pop("retest_schedule", None)
        return 200, result


def create_http_server(
    router: VocApiRouter,
    host: str = "127.0.0.1",
    port: int = 0,
) -> ThreadingHTTPServer:
    """Create a stdlib ThreadingHTTPServer bound to a VocApiRouter instance."""

    class _VocRequestHandler(BaseHTTPRequestHandler):
        def _dispatch(self, method: str) -> None:
            parsed = urlparse(self.path)
            qs = {k: v[0] if len(v) == 1 else v for k, v in parse_qs(parsed.query).items()}
            length = int(self.headers.get("Content-Length", "0") or "0")
            body_obj: Optional[Dict[str, Any]] = None
            raw_bytes: Optional[bytes] = None
            if length > _MAX_BODY_BYTES:
                status, payload = 413, {"error": "too_large", "message": "Request body is too large"}
            else:
                if length > 0:
                    raw_bytes = self.rfile.read(length)
                    text_body = raw_bytes.decode("utf-8")
                    body_obj = json.loads(text_body) if text_body.strip() else {}
                status, payload = router.handle_request(
                    method,
                    parsed.path,
                    headers=dict(self.headers.items()),
                    query_params=qs,
                    body=body_obj,
                    raw_body=raw_bytes,
                )
            encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
            self.end_headers()

        def do_GET(self) -> None:
            self._dispatch("GET")

        def do_POST(self) -> None:
            self._dispatch("POST")

        def do_PUT(self) -> None:
            self._dispatch("PUT")

        def log_message(self, format: str, *args: Any) -> None:
            return

    return ThreadingHTTPServer((host, port), _VocRequestHandler)
