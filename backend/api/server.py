"""VOC HTTP API Router & stdlib HTTPServer: 9 voc.* capabilities (CR-13) + Workbench REST endpoints."""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple
from urllib.parse import parse_qs, urlparse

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
from ..analytics.sound_base import dual_sort_themes
from ..analytics.workspace_views import (
    _CORE_THEMES_BY_ID,
    _SAFETY_THEME_IDS,
    build_action_attribution,
    build_effect_attribution_series,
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
from ..core.dataset_registry import list_datasets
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
        mode = str(params.get("data_mode") or "full").strip().lower()
        return build_lineage_context(self.lineage_manifest, data_mode=mode, raw_voices=raw_voices)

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
        voices, filter_meta = filter_voices(mode_voices, **slice_filters)
        neg_voices = [v for v in voices if v.get("rating") is not None and float(v["rating"]) <= 2.0]
        own_ids = {str(p["product_id"]) for p in products if int(p["is_own_product"]) == 1}
        own_voices = [v for v in voices if str(v.get("product_id")) in own_ids]
        comp_voices = [v for v in voices if str(v.get("product_id")) not in own_ids]
        _public_domains = ("review", "social", "qa", "ai_visibility")
        own_review_voices = [v for v in own_voices if str(v.get("source_domain") or "review").lower() == "review"]
        own_private_voices = [v for v in own_voices if str(v.get("source_domain") or "review").lower() not in _public_domains]
        comp_review_voices = [v for v in comp_voices if str(v.get("source_domain") or "review").lower() == "review"]
        raw_labels = self.db.tenant_select("label_results", tenant_id=tenant_id, workspace_id=workspace_id)
        cnt_vids = {str(lb["voice_id"]) for lb in countable_labels(raw_labels)}
        own_countable_voices = [v for v in own_voices if str(v["voice_id"]) in cnt_vids]
        own_countable_private = [
            v for v in own_countable_voices if str(v.get("source_domain") or "review").lower() not in _public_domains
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
            "own_private_voices_count": len(own_private_voices),
            "own_countable_voices_count": len(own_countable_voices),
            "own_countable_private_count": len(own_countable_private),
            "competitor_voices_count": len(comp_voices),
            "competitor_review_voices_count": len(comp_review_voices),
            "raw_total_voices": len(raw_voices),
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
            where_parts.append("is_own_product = 1")
        elif product_scope == "competitors":
            where_parts.append("is_own_product = 0")
        if params.get("source_domain"):
            sd = str(params["source_domain"]).strip().lower()
            if sd == "private_all":
                where_parts.append("source_domain NOT IN ('review', 'social', 'qa', 'ai_visibility')")
            elif sd != "all":
                where_parts.append("source_domain = ?")
                bind_params.append(sd)

        limit = int(params.get("limit", 20))
        theme_id = str(params.get("theme_id") or "").strip()
        sentiment = str(params.get("sentiment") or "").strip().lower()
        keyword = str(params.get("keyword") or "").strip().lower()
        source_lang = str(params.get("source_lang") or params.get("lang") or "").strip().lower()
        raw_rating = params.get("rating")
        rating_exact: Optional[int] = None
        if raw_rating not in (None, "", "all"):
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
        has_slice = bool(
            slice_filters["window_days"]
            or slice_filters["country_code"]
            or source_lang
            or rating_exact is not None
            or rating_min is not None
            or rating_max is not None
            or not include_vine
            or lineage_ctx.get("active_mode") == "real_only"
        )
        needs_post_filter = bool(theme_id or sentiment or keyword or has_slice)
        voices = self.db.tenant_select(
            "voices",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            where=" AND ".join(where_parts) if where_parts else None,
            params=bind_params,
            order_by="occurred_at DESC",
            limit=None if needs_post_filter else limit,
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
        primary_label_by_vid: Dict[str, Mapping[str, Any]] = {}
        for lb in lbls:
            vid = str(lb["voice_id"])
            if vid not in primary_label_by_vid or str(lb.get("label_method")) == "human":
                primary_label_by_vid[vid] = lb

        if theme_id or sentiment:
            matched_ids = {
                str(lb["voice_id"])
                for lb in lbls
                if (not theme_id or str(lb["theme_id"]) == theme_id)
                and (not sentiment or str(lb.get("sentiment") or "").lower() == sentiment)
            }
            voices = [v for v in voices if str(v["voice_id"]) in matched_ids]
        if source_lang and source_lang != "all":
            voices = [v for v in voices if str(v.get("source_lang") or "").lower() == source_lang]
        if rating_exact is not None:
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
            lb = primary_label_by_vid.get(str(v["voice_id"]))
            if not lb:
                return False
            tid = str(lb.get("theme_id") or "")
            sent = str(lb.get("sentiment") or "").lower()
            return sent != "positive" and tid in _SAFETY_THEME_IDS

        # Redline 2: P0 safety voices always pin to the top of query results
        voices = sorted(
            voices,
            key=lambda v: (0 if _is_voice_safety(v) else 1, -(int(str(v.get("occurred_at") or "0000-00-00")[:10].replace("-", "") or "0"))),
        )
        voices = voices[:limit]

        quotes_out = []
        for v in voices:
            lb = primary_label_by_vid.get(str(v["voice_id"]))
            tid = str(lb["theme_id"]) if lb else None
            raw_tname = theme_name_map.get(tid) if tid else None
            sent = str(lb.get("sentiment")) if lb else None
            quotes_out.append(
                {
                    "voice_id": v["voice_id"],
                    "product_id": v["product_id"],
                    "source_domain": v["source_domain"],
                    "source_lang": v.get("source_lang"),
                    "country_code": v.get("country_code"),
                    "occurred_at": str(v.get("occurred_at") or "")[:10],
                    "rating": v["rating"],
                    "content_redacted": v["content_redacted"],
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
        products, raw_voices, labels, themes, _ = self._product_tables(tenant_id, workspace_id)
        voices, _ = filter_voices(raw_voices, include_vine=_parse_bool(params.get("include_vine")))
        prod_title_by_id = {str(p["product_id"]): str(p["title"]) for p in products}
        theme_name_by_id = {
            **{tid: str(t["name_cn"]) for tid, t in _CORE_THEMES_BY_ID.items()},
            **{str(t["theme_id"]): str(t["name_cn"]) for t in themes},
        }

        enriched = []
        for a in actions:
            item = dict(a)
            item["status_cn"] = STATUS_CN_MAP.get(str(a["status"]), str(a["status"]))
            item["product_title"] = prod_title_by_id.get(str(a.get("product_id") or ""), str(a.get("product_id") or ""))
            tid = str(a.get("theme_id") or "").strip() or None
            item["theme_name"] = theme_name_by_id.get(tid) if tid else None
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

    def _product_tables(
        self, tenant_id: str, workspace_id: str, *, data_mode: str = "full"
    ) -> Tuple[List[Dict[str, Any]], ...]:
        products = self.db.tenant_select("monitored_products", tenant_id=tenant_id, workspace_id=workspace_id)
        raw_voices = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
        lineage_ctx = build_lineage_context(self.lineage_manifest, data_mode=data_mode, raw_voices=raw_voices)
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
        """Fill report inputs the caller did not supply from the workspace's own data."""
        payload: Dict[str, Any] = dict(base)
        raw_voices = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
        lineage_ctx = self._lineage_ctx(base, raw_voices)
        mode_raw_voices = apply_data_mode_to_voices(raw_voices, lineage_ctx)
        slice_filters = _parse_slice_filters(base)
        voices, _ = filter_voices(mode_raw_voices, **slice_filters)
        labels = self.db.tenant_select(
            "label_results", tenant_id=tenant_id, workspace_id=workspace_id
        )
        products = self.db.tenant_select(
            "monitored_products", tenant_id=tenant_id, workspace_id=workspace_id
        )
        themes = self.db.tenant_select("theme_trees", tenant_id=tenant_id, workspace_id=workspace_id)
        theme_names = {str(t["theme_id"]): t["name_cn"] for t in themes}
        own_ids = {p["product_id"] for p in products if int(p["is_own_product"]) == 1}
        own_pid = next(iter(sorted(own_ids)), "workspace_overall")

        payload.setdefault("object_id", own_pid)
        if slice_filters.get("window_days"):
            payload.setdefault("time_window", f"近 {slice_filters['window_days']} 天")

        filtered_vids = {str(v["voice_id"]) for v in voices}
        extra_disclaimers = list(payload.get("extra_disclaimers") or [])
        scope_parts: List[str] = []
        if slice_filters.get("window_days"):
            scope_parts.append(f"近 {slice_filters['window_days']} 天")
        if slice_filters.get("country_code"):
            scope_parts.append(f"{slice_filters['country_code']} 站")
        if slice_filters.get("source_domain"):
            sd = str(slice_filters["source_domain"])
            sd_map = {
                "review": "公开评论",
                "private_all": "全部私有渠道",
                "return": "退货原因",
                "service_ticket": "客服工单",
                "buyer_message": "买家消息",
                "order": "订单备注",
            }
            scope_parts.append(sd_map.get(sd, sd))
        if scope_parts:
            extra_disclaimers.append(f"报告筛选范围：{' · '.join(scope_parts)}")

        freshness = build_data_freshness(self.db, tenant_id, workspace_id)
        if freshness.get("is_stale"):
            stale_names = "、".join(
                str(s.get("name_cn") or s.get("platform")) for s in freshness.get("stale_sources") or []
            )
            extra_disclaimers.append(f"数据新鲜度提示：{stale_names} 存在滞后未同步，相关工单/退货结论可能滞后。")
        if _parse_bool(base.get("include_unconnected_plan")):
            extra_disclaimers.append(
                "待接入场景规划：物流与包装破损（待接订单/退货明细）、站内问答与售前顾虑（待接问答采集）、AI 搜索口碑可见度（待配平台账号）。未接入能力不混入已验证统计。"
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

        rated = [v for v in voices if v.get("rating") is not None]
        if "quotes" not in payload:
            ordered = sorted(rated, key=lambda v: float(v["rating"]))
            payload["quotes"] = [
                {"voice_id": v["voice_id"], "content_redacted": v["content_redacted"]}
                for v in ordered[:40]
            ]

        countable = [
            lb for lb in labels
            if int(lb.get("is_countable") or 0) == 1 and str(lb.get("voice_id")) in filtered_vids
        ]
        if "themes" not in payload and countable:
            stats: Dict[str, Dict[str, Any]] = {}
            for lb in countable:
                tid = str(lb["theme_id"])
                st = stats.setdefault(
                    tid,
                    {
                        "theme_id": tid,
                        "name_cn": theme_names.get(tid, tid),
                        "volume": 0,
                        "negative_count": 0,
                        "denominator": len(countable),
                    },
                )
                st["volume"] += 1
                if lb.get("sentiment") == "negative":
                    st["negative_count"] += 1
            payload["themes"] = list(stats.values())

        if "competitor_benchmark" not in payload:
            own_r = [float(v["rating"]) for v in rated if v["product_id"] in own_ids]
            cmp_r = [float(v["rating"]) for v in rated if v["product_id"] not in own_ids]
            payload["competitor_benchmark"] = {
                "本品平均星级": round(sum(own_r) / len(own_r), 2) if own_r else None,
                "竞品平均星级": round(sum(cmp_r) / len(cmp_r), 2) if cmp_r else None,
                "本品样本数": len(own_r),
                "竞品样本数": len(cmp_r),
                "监测竞品数": sum(1 for p in products if int(p["is_own_product"]) == 0),
            }

        if template_code == 3:
            # NPS is a per-product metric; it must match the product page for the same object_id.
            object_voices = [v for v in voices if str(v.get("product_id")) == str(payload["object_id"])]
            stars, sents = product_nps_inputs(object_voices, labels)
            payload.setdefault("star_counts", stars)
            payload.setdefault("sentiment_counts", sents)
        elif template_code in (2, 4, 6):
            payload.setdefault(
                "numerator", sum(1 for v in rated if float(v["rating"]) <= 2.0)
            )
            payload.setdefault("denominator", max(1, len(rated)))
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
            data_mode = str(params.get("data_mode") or "full").strip().lower()
            raw_voices_all = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
            lineage_ctx = self._lineage_ctx(params, raw_voices_all)
            overview = self._cap_get_overview(tenant_id, workspace_id, params)
            overview["price_catalog"] = get_price_catalog(self.db)
            overview["data_freshness"] = build_data_freshness(self.db, tenant_id, workspace_id)
            overview["data_lineage"] = serialize_lineage_for_api(lineage_ctx)
            overview.update(self._setup_status(tenant_id, workspace_id, overview))
            tables = self._product_tables(tenant_id, workspace_id, data_mode=data_mode)
            findings_view = build_overview_findings(
                *tables,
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
            data_mode = str(params.get("data_mode") or "full").strip().lower()
            return 200, build_overview_findings(
                *self._product_tables(tenant_id, workspace_id, data_mode=data_mode),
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
            theme_counts: Dict[str, int] = {}
            for lb in lbls:
                if allowed_voice_ids is not None and str(lb.get("voice_id") or "") not in allowed_voice_ids:
                    continue
                t_key = str(lb["theme_id"])
                theme_counts[t_key] = theme_counts.get(t_key, 0) + 1
            return 200, {
                "product_scope": scope_param or ("product" if pid_param else "all"),
                "themes": [
                    {
                        "theme_id": tid,
                        "name_cn": str(t["name_cn"]),
                        "neutral_label": neutral_theme_label(tid, str(t["name_cn"])),
                        "positive_label": positive_theme_label(tid, str(t["name_cn"])),
                        "dept_owner": str(t.get("dept_owner") or ""),
                        "risk_level": str(t.get("risk_level") or "P2"),
                        "voice_count": theme_counts.get(tid, 0),
                    }
                    for tid, t in sorted(_CORE_THEMES_BY_ID.items())
                ]
            }

        if m == "POST" and clean_path == "/api/v1/workbench/labels/correct":
            return self._correct_voice_label(tenant_id, workspace_id, user_id, role, params)

        if m == "GET" and clean_path == "/api/v1/workbench/onboarding":
            return 200, get_onboarding_status(self.db, tenant_id, workspace_id)

        if m == "POST" and clean_path == "/api/v1/workbench/onboarding/parse":
            return parse_and_recommend(self.db, tenant_id, workspace_id, params)

        if m == "POST" and clean_path == "/api/v1/workbench/onboarding/submit":
            return submit_onboarding(self.db, tenant_id, workspace_id, user_id, params)

        if m == "GET" and clean_path == "/api/v1/workbench/collections/jobs":
            return 200, list_collection_jobs(self.db, tenant_id, workspace_id)

        if m == "POST" and clean_path == "/api/v1/workbench/collections/ingest":
            return ingest_collection_batch(self.db, tenant_id, workspace_id, user_id, params)

        if m == "GET" and clean_path == "/api/v1/workbench/datasets":
            return 200, {"datasets": list_datasets()}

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
            has_public_reviews = any(str(v.get("source_domain") or "") == "review" for v in voices_ws)
            has_social = any(
                str(v.get("platform") or "").lower() in ("reddit", "tiktok", "youtube", "instagram")
                or str(v.get("source_domain") or "").lower() == "social"
                for v in voices_ws
            )
            has_ai_vis = len(ai_runs) > 0
            has_logistics_batch = any(
                str(u.get("dataset_code") or "").upper() in ("D10", "D12", "D13", "D27") for u in uploads_ws
            ) or any(str(v.get("source_domain") or "").lower() == "fulfillment" for v in voices_ws)
            has_pre_qa = any(
                str(v.get("source_domain") or "").lower() == "qa"
                or (
                    str(v.get("source_domain") or "").lower() == "service_ticket"
                    and str(v.get("journey_node") or "").lower() in ("pre_purchase_qa", "pre_purchase", "qa")
                )
                for v in voices_ws
            )
            countries_ws = {str(v.get("country_code") or "").upper() for v in voices_ws if v.get("country_code")}

            def _readiness_for(tpl_code: int) -> Dict[str, Any]:
                if tpl_code in (1, 3, 4):
                    if has_public_reviews:
                        is_cal_tpl = tpl_code == 3 and (not real_only) and ("D14" in cal_codes)
                        return {
                            "readiness_status": "ready",
                            "readiness_label_cn": "数据就绪 · 可生成",
                            "readiness_note_cn": "已接入本品与竞品公开评论及私有渠道样本，可直接生成。",
                            "missing_sources": [],
                            "is_calibrated_derived": is_cal_tpl,
                        }
                    return {
                        "readiness_status": "blocked",
                        "readiness_label_cn": "需先接入数据源",
                        "readiness_note_cn": "请先添加监测商品并收集公开评论后再生成。",
                        "missing_sources": ["公开评论"],
                        "is_calibrated_derived": False,
                    }
                if tpl_code == 5:
                    if has_public_reviews and has_pre_qa and (self.listing_pack is not None and not (real_only and "LISTING_PACK" in cal_codes)):
                        return {
                            "readiness_status": "ready",
                            "readiness_label_cn": "数据就绪 · 可生成",
                            "readiness_note_cn": "已具备分站点好评卖点、售前工单问答与 Listing 卖点包，可直接生成完整优化报告。",
                            "missing_sources": [],
                            "is_calibrated_derived": "LISTING_PACK" in cal_codes,
                        }
                    if has_public_reviews:
                        return {
                            "readiness_status": "partial",
                            "readiness_label_cn": "部分维度待接入",
                            "readiness_note_cn": "已具备分站点好评卖点与竞品短板数据，站内买家问答（Q&A）暂未接入；可先基于已有维度生成卖点与 Listing 优化报告。",
                            "missing_sources": ["站内商品问答（Q&A）"],
                            "is_calibrated_derived": False,
                        }
                    return {
                        "readiness_status": "blocked",
                        "readiness_label_cn": "需先接入数据源",
                        "readiness_note_cn": "请先添加监测商品并收集公开评论后再生成。",
                        "missing_sources": ["公开评论", "站内商品问答（Q&A）"],
                        "is_calibrated_derived": False,
                    }
                if tpl_code == 2:
                    if has_public_reviews:
                        return {
                            "readiness_status": "partial",
                            "readiness_label_cn": "部分维度待接入",
                            "readiness_note_cn": f"当前已覆盖 {', '.join(sorted(countries_ws)) or '基础'} 站评论，可先生成已有站点分析；季节趋势与新品类扩站声量待补充。",
                            "missing_sources": ["扩站本地声量与季节趋势"],
                            "is_calibrated_derived": False,
                        }
                    return {
                        "readiness_status": "blocked",
                        "readiness_label_cn": "需先接入数据源",
                        "readiness_note_cn": "请先接入多站点公开评论数据。",
                        "missing_sources": ["多站点公开评论"],
                        "is_calibrated_derived": False,
                    }
                if tpl_code == 6:
                    if has_social:
                        return {
                            "readiness_status": "ready",
                            "readiness_label_cn": "数据就绪 · 可生成",
                            "readiness_note_cn": "站外社媒讨论已接入，可直接生成。",
                            "missing_sources": [],
                            "is_calibrated_derived": False,
                        }
                    return {
                        "readiness_status": "blocked",
                        "readiness_label_cn": "需先接入数据源",
                        "readiness_note_cn": "当前尚未接入 Reddit 与站外社媒舆情通道，暂不支持生成真实报告；可先查看示例结构或前往数据源开通。",
                        "missing_sources": ["Reddit 与社媒公开讨论"],
                        "is_calibrated_derived": False,
                    }
                if tpl_code == 7:
                    if has_logistics_batch:
                        return {
                            "readiness_status": "ready",
                            "readiness_label_cn": "数据就绪 · 可生成",
                            "readiness_note_cn": "评论、退货工单与物流/批次明细均已齐备，可直接生成。",
                            "missing_sources": [],
                            "is_calibrated_derived": bool((not real_only) and ({"D10", "D27", "FULFILLMENT"} & cal_codes)),
                        }
                    if has_public_reviews:
                        return {
                            "readiness_status": "partial",
                            "readiness_label_cn": "部分维度待接入",
                            "readiness_note_cn": "可先基于现有评论、退货原因与客服工单生成质量复盘；仓储承运商物流追踪与生产批次表未接入，相关章节将标为未接入。",
                            "missing_sources": ["承运商物流轨迹与生产批次 CSV"],
                            "is_calibrated_derived": False,
                        }
                    return {
                        "readiness_status": "blocked",
                        "readiness_label_cn": "需先接入数据源",
                        "readiness_note_cn": "请先接入店铺评论与退货数据。",
                        "missing_sources": ["公开评论", "退货与物流明细"],
                        "is_calibrated_derived": False,
                    }
                # tpl_code == 8: AI Search Visibility
                if has_ai_vis:
                    return {
                        "readiness_status": "ready",
                        "readiness_label_cn": "数据就绪 · 可生成",
                        "readiness_note_cn": "AI 平台监测结果已入库，可直接生成。",
                        "missing_sources": [],
                        "is_calibrated_derived": bool((not real_only) and ("D34" in cal_codes)),
                    }
                return {
                    "readiness_status": "blocked",
                    "readiness_label_cn": "需先接入数据源",
                    "readiness_note_cn": "当前尚未配置主流 AI 问答平台监测账号与实测任务，暂不支持生成真实报告；可先查看示例结构或前往数据源开通。",
                    "missing_sources": ["AI 搜索口碑可见度监测"],
                    "is_calibrated_derived": False,
                }

            tiers = [("标准", "标准"), ("深度", "深度"), ("全量", "全量")]
            templates_out = []
            for code, tpl in sorted(REPORT_TEMPLATES.items()):
                tier_rows = []
                for key, label in tiers:
                    q = quote_report_billing(self.db, tenant_id, workspace_id, code, tier=key)
                    tier_rows.append(
                        {
                            "tier": key,
                            "label_cn": label,
                            "available": q["available"],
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
                        **_readiness_for(code),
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
            conn_out = list_connections(self.db, tenant_id, workspace_id)
            seller_rows = self.db.tenant_select("seller_table_rows", tenant_id=tenant_id, workspace_id=workspace_id)
            ai_runs = self.db.tenant_select("ai_visibility_runs", tenant_id=tenant_id, workspace_id=workspace_id)
            ai_answers = self.db.tenant_select("ai_visibility_answers", tenant_id=tenant_id, workspace_id=workspace_id)
            if lineage_ctx.get("active_mode") == "real_only":
                cal_domains = lineage_ctx.get("calibrated_domains") or frozenset()
                cal_codes = lineage_ctx.get("calibrated_codes") or frozenset()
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
            return 200, list_uploads(self.db, tenant_id, workspace_id)

        if m == "POST" and clean_path == "/api/v1/workbench/uploads":
            return import_upload(self.db, tenant_id, workspace_id, user_id, role, params)

        if m == "POST" and clean_path.startswith("/api/v1/workbench/uploads/") and clean_path.endswith(
            "/withdraw"
        ):
            upload_id = clean_path[len("/api/v1/workbench/uploads/") : -len("/withdraw")]
            return withdraw_upload(self.db, tenant_id, workspace_id, user_id, role, upload_id)

        if m == "GET" and clean_path == "/api/v1/workbench/products":
            slice_filters = _parse_slice_filters(params)
            data_mode = str(params.get("data_mode") or "full").strip().lower()
            raw_voices_all = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
            lineage_ctx = self._lineage_ctx(params, raw_voices_all)
            view = build_products_view(*self._product_tables(tenant_id, workspace_id, data_mode=data_mode), **slice_filters)
            view["data_freshness"] = build_data_freshness(self.db, tenant_id, workspace_id)
            view["data_lineage"] = serialize_lineage_for_api(lineage_ctx)
            return 200, view

        if m == "GET" and clean_path.startswith("/api/v1/workbench/products/"):
            product_id = clean_path.rsplit("/", 1)[1]
            slice_filters = _parse_slice_filters(params)
            data_mode = str(params.get("data_mode") or "full").strip().lower()
            raw_voices_all = self.db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
            lineage_ctx = self._lineage_ctx(params, raw_voices_all)
            tables = self._product_tables(tenant_id, workspace_id, data_mode=data_mode)
            detail = build_product_detail(product_id, *tables, **slice_filters)
            if detail is None:
                return 404, {"error": "not_found", "message": f"Product '{product_id}' not found"}
            prod_row = next((p for p in tables[0] if str(p["product_id"]) == str(product_id)), None)
            if prod_row is not None:
                p_voices = [v for v in tables[1] if str(v.get("product_id")) == str(product_id)]
                p_vids = {str(v["voice_id"]) for v in p_voices}
                p_labels = [lb for lb in countable_labels(tables[2]) if str(lb.get("voice_id")) in p_vids]
                seller_rows = self.db.tenant_select("seller_table_rows", tenant_id=tenant_id, workspace_id=workspace_id)
                ad_rows = self.db.tenant_select("ad_search_term_rows", tenant_id=tenant_id, workspace_id=workspace_id)
                detail["extended_diagnostics"] = build_product_extended_diagnostics(
                    prod_row,
                    p_voices,
                    p_labels,
                    seller_rows,
                    ad_rows,
                    lineage_ctx,
                    listing_pack=self.listing_pack,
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
            payload = self._report_payload_from_workspace(
                tenant_id, workspace_id, template_code, params.get("payload") or params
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
                return 422, {"error": "publish_gate_failed", "message": str(exc)}
            except ValueError as exc:
                return 400, {"error": "bad_request", "message": str(exc)}

        if m == "POST" and clean_path == "/api/v1/workbench/freshness/refresh":
            return refresh_workspace_connections(self.db, tenant_id, workspace_id, user_id, role)

        if m == "POST" and clean_path == "/api/v1/workbench/actions/handoff":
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

            # Compute immutable baseline snapshot at handoff time for accurate post-launch attribution
            _prods, raw_vs, all_lbs, _ths, _acts = self._product_tables(tenant_id, workspace_id)
            clean_vs, _ = filter_voices(raw_vs, include_vine=False)
            prod_vs = [v for v in clean_vs if str(v["product_id"]) == product_id]
            prod_vids = {str(v["voice_id"]) for v in prod_vs}
            cnt_lbs = [lb for lb in countable_labels(all_lbs) if str(lb["voice_id"]) in prod_vids]
            rated_vals = [float(v["rating"]) for v in prod_vs if v.get("rating") is not None]
            baseline_avg_rating = round(sum(rated_vals) / len(rated_vals), 2) if rated_vals else None
            target_sent = "positive" if item_type == "action" else "negative"
            if theme_id and cnt_lbs:
                baseline_samples = len(cnt_lbs)
                matched_lbs = [
                    lb for lb in cnt_lbs
                    if str(lb["theme_id"]) == str(theme_id) and str(lb.get("sentiment")) == target_sent
                ]
                baseline_rate_pct = round((len(matched_lbs) / baseline_samples) * 100.0, 2)
                quote_ids = [str(lb["voice_id"]) for lb in matched_lbs[:5]]
            elif rated_vals:
                baseline_samples = len(rated_vals)
                neg_vs = [v for v in prod_vs if v.get("rating") is not None and float(v["rating"]) <= 2.0]
                baseline_rate_pct = round((len(neg_vs) / baseline_samples) * 100.0, 2)
                quote_ids = [str(v["voice_id"]) for v in neg_vs[:5]]
            else:
                baseline_samples = 0
                baseline_rate_pct = None
                quote_ids = []

            raw_selected_qids = params.get("selected_quote_ids")
            if isinstance(raw_selected_qids, list) and raw_selected_qids:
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
                        quote_ids_json, confirmed_cause_note
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.end_headers()

        def do_GET(self) -> None:
            self._dispatch("GET")

        def do_POST(self) -> None:
            self._dispatch("POST")

        def log_message(self, format: str, *args: Any) -> None:
            return

    return ThreadingHTTPServer((host, port), _VocRequestHandler)
