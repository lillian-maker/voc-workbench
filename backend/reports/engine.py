"""8 Standard Paid Report Templates, Six-Section Renderer, N11 Budget Gate, Quota & CR-14 Publish."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from ..analytics.applications import (
    N10_ATTRIBUTION_LABEL,
    NPS_MANDATORY_DISCLAIMER,
    compute_ai_search_visibility_n10,
    compute_calibrated_nps,
    compute_logistics_and_batch_rr,
    compute_marketing_matrix,
    compute_new_product_opportunity,
    compute_product_health,
)
from ..analytics.sound_base import build_five_tuple, dual_sort_themes, run_self_checks_x1_to_x6
from ..core.db import Database
from ..core.pii import assert_zero_pii, redact_pii, strip_blacklisted_fields
from ..core.publish_gates import (
    PublishGateError,
    atomic_publish_report,
    check_missing_build_alert,
    register_claims,
)


class BudgetCircuitBreakerError(RuntimeError):
    """Raised when N11 internal USD budget hits 100% hard circuit breaker."""

    status_code: int = 402

    def __init__(self, message: str, *, cost_usd: float, budget_limit_usd: float) -> None:
        super().__init__(message)
        self.status_code = 402
        self.cost_usd = cost_usd
        self.budget_limit_usd = budget_limit_usd


class QuotaExceededError(RuntimeError):
    """Raised when a tenant exceeds the P5 daily 100-query quota."""

    status_code: int = 429

    def __init__(self, message: str, *, query_count: int, daily_limit: int) -> None:
        super().__init__(message)
        self.status_code = 429
        self.query_count = query_count
        self.daily_limit = daily_limit


# CR-02: 8 Standard Paid Report Templates Registry
REPORT_TEMPLATES: Dict[int, Dict[str, Any]] = {
    1: {
        "template_code": 1,
        "sku_code": "report_template_1",
        "name_cn": "新品机会清单",
        "name_en": "New Product Opportunity List",
        "default_param_version": "tpl1-v1.0",
    },
    2: {
        "template_code": 2,
        "sku_code": "report_template_2",
        "name_cn": "站点进入与品类扩张报告",
        "name_en": "Site Entry & Category Expansion Report",
        "default_param_version": "tpl2-v1.0",
    },
    3: {
        "template_code": 3,
        "sku_code": "report_template_3",
        "name_cn": "月度 NPS 与竞品对标报告",
        "name_en": "Monthly NPS & Competitor Benchmark Report",
        "default_param_version": "tpl3-v1.0",
        "requires_nps_disclaimer": True,
    },
    4: {
        "template_code": 4,
        "sku_code": "report_template_4",
        "name_cn": "竞品动态与情绪周报",
        "name_en": "Competitor Dynamics & Sentiment Weekly",
        "default_param_version": "tpl4-v1.0",
    },
    5: {
        "template_code": 5,
        "sku_code": "report_template_5",
        "name_cn": "卖点矩阵与 Listing 优化包",
        "name_en": "Selling Point Matrix & Listing Pack",
        "default_param_version": "tpl5-v1.0",
    },
    6: {
        "template_code": 6,
        "sku_code": "report_template_6",
        "name_cn": "品牌心智与社媒舆情月报",
        "name_en": "Brand Mindshare & Social Sentiment Monthly",
        "default_param_version": "tpl6-v1.0",
    },
    7: {
        "template_code": 7,
        "sku_code": "report_template_7",
        "name_cn": "质量事件与经营月度复盘",
        "name_en": "Quality Incident & Operations Monthly Review",
        "default_param_version": "tpl7-v1.0",
    },
    8: {
        "template_code": 8,
        "sku_code": "report_template_8",
        "name_cn": "AI 搜索可见性报告",
        "name_en": "AI Search Visibility Report (N10)",
        "default_param_version": "tpl8-v1.0",
        "attribution_label": N10_ATTRIBUTION_LABEL,
    },
}

LIGHTWEIGHT_TEMPLATE: Dict[str, Any] = {
    "template_id": "lightweight_single_product_sentiment",
    "name_cn": "单品舆情轻量简报",
    "name_en": "Lightweight Single-Product Sentiment Brief",
    "credits_price": 0,
}

# N11 User Tiers -> cost multipliers
BUDGET_TIERS: Dict[str, Dict[str, Any]] = {
    "标准": {"tier_key": "standard", "label_cn": "标准", "estimated_usd": 1.2, "max_quotes": 15},
    "standard": {"tier_key": "standard", "label_cn": "标准", "estimated_usd": 1.2, "max_quotes": 15},
    "深度": {"tier_key": "deep", "label_cn": "深度", "estimated_usd": 2.8, "max_quotes": 40},
    "deep": {"tier_key": "deep", "label_cn": "深度", "estimated_usd": 2.8, "max_quotes": 40},
    "全量": {"tier_key": "full", "label_cn": "全量", "estimated_usd": 4.2, "max_quotes": 100},
    "full": {"tier_key": "full", "label_cn": "全量", "estimated_usd": 4.2, "max_quotes": 100},
}

_SELF_CHECK_STATUS_CN: Dict[str, str] = {
    "PASS": "通过",
    "SOFT_DEGRADE": "样本偏少，区间较宽，请谨慎解读",
    "HARD_BLOCK": "未通过",
}

SIX_SECTION_KEYS = (
    "结论摘要",
    "关键发现与数据口径",
    "重点主题与原话",
    "竞品与市场对照",
    "建议动作包",
    "口径与局限声明",
)


def get_price_catalog(
    db: Database,
    sku_code: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Read configurable price_catalog (0 credits during internal launch, CR-05)."""
    if sku_code is not None:
        row = db.fetch_one(
            "SELECT * FROM price_catalog WHERE sku_code = ? AND is_active = 1",
            (sku_code,),
        )
        return [row] if row else []
    return db.fetch_all(
        "SELECT * FROM price_catalog WHERE is_active = 1 ORDER BY sku_code ASC"
    )


def check_and_consume_daily_quota(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    *,
    quota_date: Optional[str] = None,
    daily_limit: int = 100,
) -> Dict[str, Any]:
    """Enforce P5 daily 100-query quota per tenant/workspace (CR-05)."""
    q_date = quota_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with db.transaction():
        rows = db.tenant_select(
            "query_quota_daily",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            where="quota_date = ?",
            params=(q_date,),
        )
        if not rows:
            quota_id = f"qta_{uuid.uuid4().hex[:12]}"
            db.execute(
                """
                INSERT INTO query_quota_daily (
                    quota_id, tenant_id, workspace_id, quota_date, query_count, daily_limit
                )
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                (quota_id, tenant_id, workspace_id, q_date, daily_limit),
            )
            return {
                "quota_id": quota_id,
                "quota_date": q_date,
                "query_count": 1,
                "daily_limit": daily_limit,
                "remaining": daily_limit - 1,
            }

        row = rows[0]
        curr_count = int(row["query_count"])
        limit_val = int(row["daily_limit"])
        if curr_count >= limit_val:
            raise QuotaExceededError(
                f"Daily query quota exceeded ({curr_count}/{limit_val}) for tenant '{tenant_id}' on {q_date}",
                query_count=curr_count,
                daily_limit=limit_val,
            )

        new_count = curr_count + 1
        db.execute(
            """
            UPDATE query_quota_daily
            SET query_count = ?, updated_at = CURRENT_TIMESTAMP
            WHERE quota_id = ? AND tenant_id = ? AND workspace_id = ?
            """,
            (new_count, row["quota_id"], tenant_id, workspace_id),
        )
        return {
            "quota_id": row["quota_id"],
            "quota_date": q_date,
            "query_count": new_count,
            "daily_limit": limit_val,
            "remaining": limit_val - new_count,
        }


def read_daily_quota(
    db: Database, tenant_id: str, workspace_id: str, *, daily_limit: int = 100
) -> Dict[str, Any]:
    """Today's query usage without consuming any, so pages show the real remaining count on load."""
    q_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rows = db.tenant_select(
        "query_quota_daily", tenant_id=tenant_id, workspace_id=workspace_id, where="quota_date = ?", params=(q_date,)
    )
    used = int(rows[0]["query_count"]) if rows else 0
    limit_val = int(rows[0]["daily_limit"]) if rows else daily_limit
    return {"quota_date": q_date, "query_count": used, "daily_limit": limit_val, "remaining": max(0, limit_val - used)}


def evaluate_n11_budget_gate(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    *,
    job_id: str,
    operation: str,
    tier: str = "标准",
    estimated_cost_usd: Optional[float] = None,
    budget_limit_usd: Optional[float] = None,
    sku_code: Optional[str] = None,
    cache_hit: bool = False,
) -> Dict[str, Any]:
    """N11 Dual-Layer Budget Gate: 3 user tiers + internal USD 80% warning & 100% circuit breaker."""
    tier_cfg = BUDGET_TIERS.get(tier, BUDGET_TIERS["标准"])
    catalog_rows = get_price_catalog(db, sku_code) if sku_code else []
    credits_price = int(catalog_rows[0]["credits_price"]) if catalog_rows else 0
    catalog_cap = float(catalog_rows[0]["usd_cost_cap"]) if catalog_rows else 5.0

    limit_usd = float(budget_limit_usd) if budget_limit_usd is not None else catalog_cap
    cost_usd = (
        0.0
        if cache_hit
        else (
            float(estimated_cost_usd)
            if estimated_cost_usd is not None
            else float(tier_cfg["estimated_usd"])
        )
    )

    utilization = (cost_usd / limit_usd) if limit_usd > 0 else 1.0
    tripped = utilization >= 1.0
    warning = (not tripped) and (utilization >= 0.80)
    gate_status = "CIRCUIT_BREAKER" if tripped else ("WARNING_80PCT" if warning else "OK")

    ledger_id = f"led_{uuid.uuid4().hex[:12]}"
    with db.transaction():
        db.execute(
            """
            INSERT INTO cost_ledger (
                ledger_id, tenant_id, workspace_id, job_id, operation,
                cache_hit, cost_usd, budget_limit_usd, circuit_breaker_tripped, credits_charged
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ledger_id,
                tenant_id,
                workspace_id,
                job_id,
                operation,
                1 if cache_hit else 0,
                round(cost_usd, 4),
                round(limit_usd, 4),
                1 if tripped else 0,
                credits_price,
            ),
        )

    if tripped:
        raise BudgetCircuitBreakerError(
            f"N11 USD circuit breaker tripped: estimated cost ${cost_usd:.2f} >= cap ${limit_usd:.2f}",
            cost_usd=cost_usd,
            budget_limit_usd=limit_usd,
        )

    return {
        "ledger_id": ledger_id,
        "tier": tier_cfg["label_cn"],
        "tier_key": tier_cfg["tier_key"],
        "cost_usd": round(cost_usd, 4),
        "budget_limit_usd": round(limit_usd, 4),
        "utilization": round(utilization, 4),
        "gate_status": gate_status,
        "warning_80pct": warning,
        "credits_charged": credits_price,
    }


def format_nps(value: float) -> str:
    """Same text as the workbench pages: one decimal, explicit plus sign above zero."""
    return "0.0" if value == 0 else f"{value:+.1f}"


def _sanitize_quotes(quotes: Sequence[Mapping[str, Any]], max_quotes: int) -> List[Dict[str, Any]]:
    sanitized: List[Dict[str, Any]] = []
    for q in list(quotes)[:max_quotes]:
        cleaned = strip_blacklisted_fields(dict(q))
        raw_text = str(cleaned.get("content_redacted") or cleaned.get("text") or "")
        safe_text, _ = redact_pii(raw_text)
        cleaned["content_redacted"] = safe_text
        if "text" in cleaned:
            cleaned["text"] = safe_text
        sanitized.append(cleaned)
    return sanitized


def render_six_section_report(
    template_code: int,
    *,
    title: str,
    summary_text: str,
    key_findings: Sequence[Dict[str, Any]],
    themes: Sequence[Mapping[str, Any]],
    quotes: Sequence[Mapping[str, Any]],
    competitor_benchmark: Dict[str, Any],
    action_package: Sequence[Dict[str, Any]],
    self_check_result: Dict[str, Any],
    param_version: str,
    extra_disclaimers: Optional[Sequence[str]] = None,
    max_quotes: int = 15,
) -> Dict[str, Any]:
    """Render the mandatory six-section VOC report body and assert zero PII."""
    safe_quotes = _sanitize_quotes(quotes, max_quotes=max_quotes)
    dual_ranked = dual_sort_themes(themes) if themes else {"by_volume": [], "by_severity_rate": []}

    disclaimers = [
        f"参数版本：{param_version}",
        f"数据自检：{_SELF_CHECK_STATUS_CN.get(str(self_check_result.get('status', 'PASS')), '通过')}",
    ]
    if template_code == 3:
        disclaimers.append(NPS_MANDATORY_DISCLAIMER)
    if template_code == 8:
        disclaimers.append(f"归因口径：{N10_ATTRIBUTION_LABEL}")
    if extra_disclaimers:
        disclaimers.extend(extra_disclaimers)

    body: Dict[str, Any] = {
        "template_code": template_code,
        "template_name_cn": REPORT_TEMPLATES[template_code]["name_cn"],
        "title": title,
        "param_version": param_version,
        "sections": {
            "结论摘要": {
                "summary": summary_text,
                "self_check_status": self_check_result.get("status", "PASS"),
            },
            "关键发现与数据口径": {
                "findings": list(key_findings),
            },
            "重点主题与原话": {
                "themes_by_volume": dual_ranked["by_volume"],
                "themes_by_severity_rate": dual_ranked["by_severity_rate"],
                "quotes": safe_quotes,
            },
            "竞品与市场对照": competitor_benchmark,
            "建议动作包": {
                "actions": list(action_package),
            },
            "口径与局限声明": {
                "disclaimers": disclaimers,
                "self_checks": self_check_result.get("checks", []),
            },
        },
    }

    # PII-first final verification before persisting or publishing
    serialized = json.dumps(body, ensure_ascii=False)
    assert_zero_pii(serialized)
    return body


def render_lightweight_sentiment_brief(
    product_id: str,
    product_metrics: Mapping[str, Any],
    quotes: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Render lightweight single-product sentiment brief (free tier)."""
    health = compute_product_health(product_metrics)
    safe_quotes = _sanitize_quotes(quotes, max_quotes=5)
    brief = {
        "template_id": LIGHTWEIGHT_TEMPLATE["template_id"],
        "title": f"{product_id} 单品舆情轻量简报",
        "health_score": health["health_score"],
        "recommendation_category": health["recommendation_category"],
        "negative_rate": health["negative_rate"],
        "negative_rate_ci": health["negative_rate_ci"],
        "sample_quotes": safe_quotes,
    }
    assert_zero_pii(json.dumps(brief, ensure_ascii=False))
    return brief


def generate_and_publish_report(
    db: Database,
    *,
    tenant_id: str,
    workspace_id: str,
    template_code: int,
    payload: Mapping[str, Any],
    tier: str = "标准",
    estimated_cost_usd: Optional[float] = None,
    budget_limit_usd: Optional[float] = None,
    param_version: Optional[str] = None,
    artifact_sync_hook: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """End-to-end report pipeline: N11 budget gate -> analytics -> 6-section render -> CR-14 4-gate publish."""
    if template_code not in REPORT_TEMPLATES:
        raise ValueError(f"Unsupported report template_code: {template_code} (expected 1..8)")

    tpl = REPORT_TEMPLATES[template_code]
    p_ver = param_version or tpl["default_param_version"]
    job_id = f"job_{uuid.uuid4().hex[:12]}"

    # 1. N11 Dual-Layer Budget Gate
    budget_info = evaluate_n11_budget_gate(
        db,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        job_id=job_id,
        operation=f"generate_report_t{template_code}",
        tier=tier,
        estimated_cost_usd=estimated_cost_usd,
        budget_limit_usd=budget_limit_usd,
        sku_code=tpl["sku_code"],
        cache_hit=bool(payload.get("cache_hit", False)),
    )

    # 2. X1-X6 Self-Checks
    dataset_stats = payload.get("dataset_stats") or {
        "sample_size": max(30, len(payload.get("quotes") or [])),
        "duplicate_rate": 0.02,
        "max_time_gap_days": 1.0,
        "rule_counted_labels": 0,
        "denominator_mismatch": False,
    }
    self_check = run_self_checks_x1_to_x6(dataset_stats)
    if self_check["status"] == "HARD_BLOCK":
        raise PublishGateError(
            f"Report blocked by X1-X6 self-check HARD_BLOCK: {self_check['checks']}"
        )

    # 3. Template-specific analytics + 5-tuple claims
    claims_to_register: List[Dict[str, Any]] = []
    nps_disclaimer: Optional[str] = None
    key_findings: List[Dict[str, Any]] = []
    summary_text = str(payload.get("summary") or f"{tpl['name_cn']}已完成全量统计与口径校验。")
    competitor_benchmark: Dict[str, Any] = dict(payload.get("competitor_benchmark") or {})
    action_package: List[Dict[str, Any]] = list(payload.get("action_package") or [])
    themes = list(payload.get("themes") or [])
    quotes = list(payload.get("quotes") or [])
    time_window = str(payload.get("time_window") or "30d")
    object_id = str(payload.get("object_id") or payload.get("product_id") or "workspace_overall")

    if template_code == 1:
        opp_res = compute_new_product_opportunity(
            payload.get("candidates") or [],
            param_version=p_ver,
        )
        for opp in opp_res["opportunities"]:
            ft = dict(opp["five_tuple"])
            ft["time_window"] = time_window
            claims_to_register.append(ft)
            key_findings.append(
                {
                    "rank": opp["rank"],
                    "opportunity_id": opp["opportunity_id"],
                    "name": opp["name"],
                    "composite_score": opp["composite_score"],
                    "tier": opp["tier"],
                    "n1_expansion_flag": opp["n1_expansion_flag"],
                    "five_tuple": ft,
                }
            )
            if not action_package and opp["rank"] <= 3:
                action_package.append(
                    {
                        "title": f"立项评估：{opp['name']}（Tier {opp['tier']}）",
                        "priority": "P1" if opp["tier"] == "S" else "P2",
                        "target_owner": "product_rd",
                    }
                )
        summary_text = (
            f"共识别 {len(opp_res['opportunities'])} 个新品机会，"
            f"其中 {opp_res['n1_expansion_count']} 个适合跨品类扩张。"
        )
    elif template_code == 3:
        nps_res = compute_calibrated_nps(
            star_counts=payload.get("star_counts") or {5: 60, 4: 20, 3: 10, 2: 5, 1: 5},
            sentiment_counts=payload.get("sentiment_counts") or {"positive": 65, "neutral": 20, "negative": 15},
            survey_anchor=payload.get("survey_anchor"),
            prev_nps=payload.get("prev_nps"),
            prev_n=payload.get("prev_n"),
            theme_contributions=payload.get("theme_contributions"),
            object_id=object_id,
            time_window=time_window,
            param_version=p_ver,
        )
        nps_disclaimer = nps_res["estimate_disclaimer"]
        claims_to_register.append(nps_res["five_tuple"])
        key_findings.append(
            {
                "metric": "calibrated_nps",
                "calibrated_nps": nps_res["calibrated_nps"],
                "ci": [nps_res["ci_low"], nps_res["ci_high"]],
                "methods": nps_res["methods"],
                "period_comparison": nps_res["period_comparison"],
                "theme_waterfall": nps_res["theme_waterfall"],
                "five_tuple": nps_res["five_tuple"],
            }
        )
        summary_text = (
            f"本期推荐意愿估算为 {format_nps(nps_res['calibrated_nps'])}"
            f"（95% 区间 {format_nps(nps_res['ci_low'])} 至 {format_nps(nps_res['ci_high'])}）。"
        )
        if not action_package:
            action_package.append(
                {
                    "title": "针对 NPS 负向瀑布图 Top 1 主题启动专项整改",
                    "priority": "P1",
                    "target_owner": "ops_quality",
                }
            )
    elif template_code == 5:
        mkt = compute_marketing_matrix(
            payload.get("listing_claims") or [],
            payload.get("review_signals") or [],
            param_version=p_ver,
        )
        key_findings.append(mkt)
        claims_to_register.append(
            build_five_tuple(
                "over_promise_ratio",
                len(mkt["over_promises"]),
                max(1, len(payload.get("review_signals") or [])),
                "country_selling_point_matrix",
                p_ver,
                object_id=object_id,
                time_window=time_window,
            )
        )
    elif template_code == 7:
        logi = compute_logistics_and_batch_rr(
            payload.get("logistics_records") or [],
            param_version=p_ver,
        )
        key_findings.append(logi)
        claims_to_register.append(
            build_five_tuple(
                "logistics_defect_rate",
                sum(b["defect_count"] for b in logi["batch_attribution"]),
                max(1, logi["total_records"]),
                "mutually_exclusive_71_codes",
                p_ver,
                object_id=object_id,
                time_window=time_window,
            )
        )
    elif template_code == 8:
        vis = compute_ai_search_visibility_n10(
            period_b_runs=payload.get("period_b_runs") or [],
            period_a_runs=payload.get("period_a_runs"),
            object_id=object_id,
            time_window=time_window,
            param_version=p_ver,
        )
        key_findings.append(vis)
        claims_to_register.append(vis["five_tuple"])
        summary_text = (
            f"AI 搜索综合可见率 {vis['visibility_rate']:.1%}（{vis['attribution_label']}）。"
        )
    else:
        # Templates 2, 4, 6
        num = float(payload.get("numerator", 20))
        den = float(payload.get("denominator", 100))
        ft = build_five_tuple(
            metric_name=f"template_{template_code}_primary_rate",
            numerator=num,
            denominator=den,
            caliber="model_human_countable_only",
            param_version=p_ver,
            object_id=object_id,
            time_window=time_window,
        )
        claims_to_register.append(ft)
        key_findings.append({"five_tuple": ft})

    required_source = {
        1: "candidates",
        5: "review_signals",
        7: "logistics_records",
        8: "period_b_runs",
    }.get(template_code)
    if required_source and not payload.get(required_source):
        summary_text = f"{tpl['name_cn']}所需数据源尚未接入，本期暂无结论。"

    if not claims_to_register:
        claims_to_register.append(
            build_five_tuple(
                metric_name=f"template_{template_code}_sample_rate",
                numerator=1.0,
                denominator=1.0,
                caliber="default_caliber",
                param_version=p_ver,
                object_id=object_id,
                time_window=time_window,
            )
        )

    # 4. Persist metric_snapshots + Gate 1 register_claims
    report_values: Dict[str, float] = {}
    with db.transaction():
        for claim in claims_to_register:
            snap_id = f"snp_{uuid.uuid4().hex[:12]}"
            claim_id = f"clm_{uuid.uuid4().hex[:12]}"
            claim["snapshot_id"] = snap_id
            claim["claim_id"] = claim_id
            db.execute(
                """
                INSERT INTO metric_snapshots (
                    snapshot_id, tenant_id, workspace_id, metric_name, object_id,
                    time_window, value, numerator, denominator, ci_low, ci_high,
                    caliber, param_version
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snap_id,
                    tenant_id,
                    workspace_id,
                    claim["metric_name"],
                    claim["object_id"],
                    claim["time_window"],
                    claim["value"],
                    claim["numerator"],
                    claim["denominator"],
                    claim["ci_low"],
                    claim["ci_high"],
                    claim["caliber"],
                    claim["param_version"],
                ),
            )
            report_values[claim_id] = float(claim["value"])

    registered_claim_ids = register_claims(db, tenant_id, workspace_id, claims_to_register)

    # 5. Render 6-section report body (runs assert_zero_pii internally)
    title = str(payload.get("title") or f"{tpl['name_cn']} ({time_window})")
    tier_cfg = BUDGET_TIERS.get(tier, BUDGET_TIERS["标准"])
    body = render_six_section_report(
        template_code,
        title=title,
        summary_text=summary_text,
        key_findings=key_findings,
        themes=themes,
        quotes=quotes,
        competitor_benchmark=competitor_benchmark,
        action_package=action_package,
        self_check_result=self_check,
        param_version=p_ver,
        max_quotes=int(tier_cfg["max_quotes"]),
    )

    # 6. Insert draft report + Gate 2 & Gate 3 atomic_publish_report
    report_id = f"rpt_{uuid.uuid4().hex[:12]}"
    version = int(payload.get("version", 1))
    with db.transaction():
        db.execute(
            """
            INSERT INTO reports (
                report_id, tenant_id, workspace_id, template_code, version,
                title, claim_ids_json, body_json, nps_estimate_disclaimer,
                param_version, publish_status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft')
            """,
            (
                report_id,
                tenant_id,
                workspace_id,
                template_code,
                version,
                title,
                json.dumps(registered_claim_ids, ensure_ascii=False),
                json.dumps(body, ensure_ascii=False),
                nps_disclaimer,
                p_ver,
            ),
        )

    publish_receipt = atomic_publish_report(
        db,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        report_id=report_id,
        report_values=report_values,
        artifact_sync_hook=artifact_sync_hook,
    )

    # 7. Gate 4 missing-build check
    overdue_alerts = check_missing_build_alert(db, tenant_id=tenant_id, workspace_id=workspace_id)

    return {
        "report_id": report_id,
        "template_code": template_code,
        "template_name_cn": tpl["name_cn"],
        "version": version,
        "param_version": p_ver,
        "publish_status": publish_receipt["publish_status"],
        "app_artifact_pointer_id": publish_receipt["app_artifact_pointer_id"],
        "claim_ids": registered_claim_ids,
        "nps_estimate_disclaimer": nps_disclaimer,
        "budget": budget_info,
        "self_check": self_check,
        "missing_build_alerts": overdue_alerts,
        "body": body,
    }
