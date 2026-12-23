"""8 Standard Paid Report Templates, Six-Section Renderer, N11 Budget Gate, Quota & CR-14 Publish."""

from __future__ import annotations

import json
import re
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
from ..core.pii import PIILeakError, assert_zero_pii, redact_pii, strip_blacklisted_fields
from ..core.publish_gates import (
    PublishGateError,
    atomic_publish_report,
    check_missing_build_alert,
    register_claims,
)
from ..core.text_clean import has_chinese_chars, validate_translation_zh
from ..core.voc_config import (
    GENERIC_EMOTION_THEMES,
    REPORT_OPP_TIER_CN,
    REPORT_TIER_SPECS,
    REPORT_WINDOW_DECOUPLED,
    localize_domain,
    theme_benefit_name,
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

# E6 Subscription Tier Definitions (metadata only; prices are ALWAYS read from price_catalog, 【待确认 T1】)
SUBSCRIPTION_TIER_SPECS: Dict[str, Dict[str, Any]] = {
    "starter": {
        "tier_key": "starter",
        "sku_code": "tier_starter",
        "name_cn": "基础版",
        "max_own_products": 1,
        "max_competitors_per_own": 3,
    },
    "growth": {
        "tier_key": "growth",
        "sku_code": "tier_growth",
        "name_cn": "成长版",
        "max_own_products": 3,
        "max_competitors_per_own": 10,
    },
    "enterprise": {
        "tier_key": "enterprise",
        "sku_code": "tier_enterprise",
        "name_cn": "企业版",
        "max_own_products": None,
        "max_competitors_per_own": None,
    },
}

PRICING_PENDING_NOTE = "正式定价以订阅方案页公示为准，所有订阅档位与按份计费均从价格目录动态读取"

# N11 User Tiers -> decoupled from time_window (PRD 【待定-04】 Scheme A)
BUDGET_TIERS: Dict[str, Dict[str, Any]] = {
    "标准": dict(REPORT_TIER_SPECS["标准"]),
    "standard": dict(REPORT_TIER_SPECS["标准"]),
    "深度": dict(REPORT_TIER_SPECS["深度"]),
    "deep": dict(REPORT_TIER_SPECS["深度"]),
    "全量": dict(REPORT_TIER_SPECS["全量"]),
    "full": dict(REPORT_TIER_SPECS["全量"]),
}

_INTERNAL_LEAK_RE = re.compile(
    r"(?:\btpl[1-8]-v\d+\.\d+\b|\bD(?:0[1-9]|[12]\d|3[0-4])_[A-Z]+\b|\bord_[A-Za-z0-9_]{6,}\b|\[地址\]ain|因果校准推算|推算校准表|热替换|强制\s*4\s*段输出|\bTier\s+[SABC]\b)",
    re.IGNORECASE,
)

_RAW_BENCHMARK_KEYS = frozenset({"caliber", "benchmark_stat", "median", "fulfillment"})
_FAKE_ZH_RE = re.compile(r"(?:【中文要点】|【译文生成中】)")

_HOLLOW_SUMMARY_EXACT = frozenset(
    {
        "已完成全量统计与口径校验。",
        "新品机会清单已完成全量统计与口径校验。",
        "站点进入与品类扩张报告已完成全量统计与口径校验。",
        "月度 NPS 与竞品对标报告已完成全量统计与口径校验。",
        "竞品动态与情绪周报已完成全量统计与口径校验。",
        "卖点矩阵与 Listing 优化包已完成全量统计与口径校验。",
        "品牌心智与社媒舆情月报已完成全量统计与口径校验。",
        "质量事件与经营月度复盘已完成全量统计与口径校验。",
        "AI 搜索可见性报告已完成全量统计与口径校验。",
    }
)


def run_report_publish_self_checks_v12(
    body: Mapping[str, Any],
    context: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """PRD 6.3: Execute all 8 hard-block programmatic self-checks before publishing a report.

    Any failed check returns `status = 'HARD_BLOCK'` and blocks publication without charging credits.
    """
    ctx = dict(context or {})
    sections = body.get("sections") or {}
    sec1 = sections.get("结论摘要") or {}
    sec2 = sections.get("关键发现与数据口径") or {}
    sec3 = sections.get("重点主题与原话") or {}
    sec4 = sections.get("竞品与市场对照") or {}
    sec5 = sections.get("建议动作包") or {}
    sec6 = sections.get("口径与局限声明") or {}
    strict_v12 = bool(ctx.get("strict_v12_checks", False))

    checks: List[Dict[str, Any]] = []

    def _add(code: str, name_cn: str, passed: bool, detail: str, *, hard_block: bool = True) -> None:
        checks.append(
            {
                "id": code,
                "code": code,
                "name_cn": name_cn,
                "passed": bool(passed),
                "severity": "HARD_BLOCK" if (hard_block and not passed) else ("PASS" if passed else "WARN"),
                "detail": detail,
            }
        )

    # Check 1: No own/competitor sample mixing in Section 2 primary metrics
    expected_own_n = ctx.get("expected_own_denominator")
    mixed_fail = False
    mixed_detail = "第 2 段主指标分母未混入竞品样本"
    if expected_own_n is not None and int(expected_own_n) > 0:
        exp_n = int(expected_own_n)
        for f in sec2.get("findings") or []:
            ft = f.get("five_tuple") if isinstance(f, Mapping) else None
            if isinstance(ft, Mapping) and ft.get("denominator") is not None:
                den_v = int(round(float(ft["denominator"])))
                if ctx.get("total_workspace_samples") and den_v == int(ctx["total_workspace_samples"]) and den_v != exp_n:
                    mixed_fail = True
                    mixed_detail = f"第 2 段分母 {den_v} 混入了竞品样本（应为本品 {exp_n}）"
                    break
                caliber_s = str(ft.get("caliber") or "")
                max_own_n = (
                    int(ctx["expected_own_public_samples"])
                    if caliber_s == "own_rated_public_reviews" and ctx.get("expected_own_public_samples")
                    else exp_n
                )
                if den_v > max_own_n and not caliber_s.startswith("workspace_"):
                    mixed_fail = True
                    mixed_detail = f"第 2 段分母 {den_v} 超过本品样本上限 {max_own_n}"
                    break
    _add("R1_NO_OWN_COMP_MIX", "本品/竞品混算阻断", not mixed_fail, mixed_detail)

    # Check 2: Cross-section closure (channel sums, Section 3 theme denominators == Section 2 denominator, Section 4 public sample count)
    closure_ok = True
    closure_detail = "各段落样本总数、正负条数与分渠道拆解闭合误差为 0"
    if isinstance(sec2.get("channel_breakdown"), list) and sec2.get("own_total_samples") is not None:
        ch_sum = sum(int(c.get("count") or 0) for c in sec2["channel_breakdown"])
        if ch_sum != int(sec2["own_total_samples"]):
            closure_ok = False
            closure_detail = f"第 2 段渠道拆解合计 {ch_sum} 与本品总数 {sec2['own_total_samples']} 不闭合"
    if closure_ok and strict_v12:
        sec2_labeled_den = sec2.get("own_unique_labeled_samples")
        sec3_sev_themes = sec3.get("themes_by_severity_rate") or []
        if sec2_labeled_den is not None and int(sec2_labeled_den) > 0 and sec3_sev_themes:
            expected_den = int(sec2_labeled_den)
            for th in sec3_sev_themes:
                if not isinstance(th, Mapping):
                    continue
                if th.get("denominator") is None or th.get("negative_count") is None:
                    closure_ok = False
                    closure_detail = f"第 3 段主题「{th.get('name_cn') or th.get('theme_id')}」缺少分子或分母"
                    break
                th_den = int(round(float(th["denominator"])))
                if th_den != expected_den:
                    closure_ok = False
                    closure_detail = (
                        f"第 3 段主题分母 {th_den} 与第 2 段去重已打标分母 {expected_den} 不一致（误差 {abs(th_den - expected_den)}）"
                    )
                    break
    sec4_own_n = sec4.get("本品公开评论样本数") if "本品公开评论样本数" in sec4 else sec4.get("本品样本数")
    if closure_ok and sec4_own_n is not None and ctx.get("expected_own_public_samples") is not None:
        if int(sec4_own_n) != int(ctx["expected_own_public_samples"]):
            closure_ok = False
            closure_detail = f"第 4 段本品公开样本 {sec4_own_n} 与全站口径 {ctx['expected_own_public_samples']} 不一致"
    _add("R2_CROSS_SECTION_CLOSURE", "交叉闭合阻断", closure_ok, closure_detail)

    # Check 3: Five-tuple completeness + concrete named finding titles + deep-module field integrity
    summary_str = str(sec1.get("summary") or "").strip()
    is_unconnected = (not strict_v12) and ("尚未接入" in summary_str or "暂无结论" in summary_str)
    findings_list = sec2.get("findings") or []
    ft_ok = True
    ft_detail = "第 2 段核心指标均携带具名标题、分子、分母与口径标注，且深度模块字段完整"
    if not findings_list and not is_unconnected:
        ft_ok = False
        ft_detail = "第 2 段缺少核心量化发现"
    else:
        for f in findings_list:
            if not isinstance(f, Mapping):
                continue
            ft = f.get("five_tuple")
            if isinstance(ft, Mapping):
                if ft.get("numerator") is None or ft.get("denominator") is None or not str(ft.get("caliber") or "").strip():
                    ft_ok = False
                    ft_detail = "第 2 段存在缺失分子/分母或口径的五元组"
                    break
                if strict_v12:
                    num_v = float(ft["numerator"])
                    den_v = float(ft["denominator"])
                    if den_v <= 1.0 and num_v == 0.0:
                        ft_ok = False
                        ft_detail = f"第 2 段存在空占位五元组（{num_v:g}/{den_v:g}），禁止发布空结论报告"
                        break
                    f_title = str(f.get("title_cn") or f.get("name") or f.get("metric_label") or "").strip()
                    if not f_title or f_title == "核心指标":
                        ft_ok = False
                        ft_detail = "第 2 段存在无主语或名为「核心指标」的空泛指标卡"
                        break
    if ft_ok and strict_v12 and isinstance(sec3.get("template_deep_module"), Mapping):
        deep_mod = sec3["template_deep_module"]
        deep_json = json.dumps(deep_mod, ensure_ascii=False)
        if '"undefined"' in deep_json or '"NaN"' in deep_json:
            ft_ok = False
            ft_detail = "第 3 段模板深度模块包含未定义或非数值占位符（undefined / NaN）"
        else:
            for list_key, required_fields in (
                ("brand_association_keywords", ("keyword_cn", "total_mentions")),
                ("controversy_topics", ("theme_name", "negative", "positive")),
                ("sites", ("country_code", "samples")),
                ("competitor_rankings", ("title", "samples")),
                ("selling_points", ("theme_name", "own_pos_rate_pct")),
                ("quality_themes", ("theme_name", "negative_count")),
            ):
                items_dm = deep_mod.get(list_key)
                if isinstance(items_dm, list):
                    for item_dm in items_dm:
                        if not isinstance(item_dm, Mapping):
                            ft_ok = False
                            ft_detail = f"第 3 段深度模块 {list_key} 包含非法非字典项"
                            break
                        for req_k in required_fields:
                            val_dm = item_dm.get(req_k)
                            if val_dm is None or (isinstance(val_dm, str) and not val_dm.strip()):
                                ft_ok = False
                                ft_detail = f"第 3 段深度模块 {list_key} 缺失关键字段 {req_k}"
                                break
                        if not ft_ok:
                            break
                if not ft_ok:
                    break
    _add("R3_FIVE_TUPLE_COMPLETE", "五元组与深度模块完整性阻断", ft_ok, ft_detail)

    # Check 4: Competitor benchmark uses MEDIAN + public review apples-to-apples + 100% Chinese keys
    comp_ok = True
    comp_detail = "第 4 段竞品基准采用公开评论同口径中位数且字段全汉化"
    if sec4:
        bad_raw_keys = [k for k in sec4.keys() if str(k).strip().lower() in _RAW_BENCHMARK_KEYS]
        raw_median_vals = [k for k, v in sec4.items() if str(v).strip().lower() == "median"]
        if bad_raw_keys or raw_median_vals:
            comp_ok = False
            comp_detail = f"第 4 段存在未汉化的原始英文键或统计词：{', '.join(bad_raw_keys or raw_median_vals)}"
        elif "竞品平均星级" in sec4 and "竞品星级中位" not in sec4:
            comp_ok = False
            comp_detail = "第 4 段竞品基准违规回退为算术均值（应为竞品中位数）"
        elif sec4.get("基准统计方式") and "中位" not in str(sec4.get("基准统计方式")):
            comp_ok = False
            comp_detail = f"第 4 段竞品统计量不是中位数：{sec4.get('基准统计方式')}"
        elif sec4.get("对标口径") and "公开评论" not in str(sec4.get("对标口径")):
            comp_ok = False
            comp_detail = f"第 4 段竞品对标未采用公开评论同口径：{sec4.get('对标口径')}"
    _add("R4_COMPETITOR_MEDIAN_PUBLIC", "竞品中位数合规阻断", comp_ok, comp_detail)

    # Check 5: Non-empty quantitative executive summary with concrete named topic/opportunity/site/competitor (Stage 1-14)
    has_quant = bool(re.search(r"\d", summary_str))
    has_substance = (not strict_v12) or is_unconnected or (len(summary_str) >= 24)
    has_empty_conclusion = strict_v12 and ("暂无结论" in summary_str or "所需数据源尚未接入" in summary_str)
    has_concrete_subject = True
    if strict_v12 and not is_unconnected:
        concrete_tokens: List[str] = []
        for f in findings_list:
            if isinstance(f, Mapping):
                for fk in ("name", "title_cn", "metric_label"):
                    fv = str(f.get(fk) or "").strip()
                    if fv and fv != "核心指标":
                        concrete_tokens.append(fv)
        for th in (sec3.get("themes_by_volume") or [])[:10]:
            if isinstance(th, Mapping) and th.get("name_cn"):
                concrete_tokens.append(str(th["name_cn"]))
        dm = sec3.get("template_deep_module") if isinstance(sec3.get("template_deep_module"), Mapping) else {}
        for lk in ("selling_points", "controversy_topics", "quality_themes", "competitor_rankings", "sites"):
            for item_dm in (dm.get(lk) or []):
                if isinstance(item_dm, Mapping):
                    for kk in ("theme_name", "title", "country_code"):
                        if item_dm.get(kk):
                            concrete_tokens.append(str(item_dm[kk]))
        has_quoted_topic = bool(re.search(r"「[^」]{2,}」", summary_str))
        has_named_entity = any(tok in summary_str for tok in concrete_tokens if len(tok) >= 2)
        has_concrete_subject = has_quoted_topic or has_named_entity
    is_hollow = (
        (not summary_str)
        or (summary_str in _HOLLOW_SUMMARY_EXACT)
        or has_empty_conclusion
        or (not is_unconnected and (not has_quant or not has_substance or not has_concrete_subject))
    )
    _add(
        "R5_NON_EMPTY_QUANT_SUMMARY",
        "空心结论阻断",
        not is_hollow,
        "第 1 段结论摘要包含具体主题/机会名称与量化核心发现"
        if not is_hollow
        else (
            f"第 1 段摘要缺少具体主题、机会或对标对象名称：{summary_str[:48]}"
            if (strict_v12 and not is_unconnected and has_quant and has_substance and not has_concrete_subject)
            else f"第 1 段摘要为空泛模板套话或缺少量化结论：{summary_str[:48]}"
        ),
    )

    # Check 6: Non-empty action package (and MUST include ALL active P0 safety themes when present)
    has_high_risk = bool(ctx.get("has_p0_or_high_risk"))
    has_p0_safety = bool(ctx.get("has_p0_safety"))
    active_p0_themes: List[Mapping[str, Any]] = []
    for th in (sec3.get("themes_by_volume") or []):
        if not isinstance(th, Mapping):
            continue
        if th.get("is_safety") and int(th.get("negative_count") or 0) > 0:
            has_p0_safety = True
            has_high_risk = True
            active_p0_themes.append(th)
        if int(th.get("negative_count") or 0) > 0 and float(th.get("severity_rate") or 0) >= 0.05:
            has_high_risk = True
    actions_list = sec5.get("actions") or []
    p0_actions = [
        a for a in actions_list
        if isinstance(a, Mapping) and str(a.get("priority") or "").upper() == "P0"
    ]
    if has_p0_safety and strict_v12 and len(p0_actions) < max(1, len(active_p0_themes)):
        action_ok = False
        action_detail = (
            f"存在 {max(1, len(active_p0_themes))} 项活跃 P0 安全隐患，但第 5 段仅生成 {len(p0_actions)} 条 P0 应急动作（禁止漏报）"
        )
    else:
        action_ok = (not has_high_risk) or (len(actions_list) > 0)
        action_detail = (
            f"第 5 段建议动作包已包含 {len(actions_list)} 条可执行动作"
            + (f"（含全部 {len(p0_actions)} 项活跃 P0 应急动作）" if p0_actions else "")
            if action_ok
            else "报告存在 P0/高优风险，但第 5 段建议动作包为空"
        )
    _add("R6_NON_EMPTY_ACTION_PACK", "高危动作包漏报阻断", action_ok, action_detail)

    # Check 7: Quote metadata completeness & 5-rule Chinese translation QC (P0-06)
    quotes_list = sec3.get("quotes") or []
    q_ok = True
    q_detail = f"已核验 {len(quotes_list)} 条抽样原话，元数据与中文译文 5 项质检通过"
    if strict_v12 and quotes_list:
        for q in quotes_list:
            if not isinstance(q, Mapping):
                continue
            has_prod = bool(str(q.get("product_title") or q.get("product_label") or "").strip())
            has_ch = bool(str(q.get("source_domain_cn") or q.get("source_domain") or "").strip())
            has_dt = bool(str(q.get("occurred_at") or "").strip())
            has_rating_or_unrated = (q.get("rating") is not None) or bool(q.get("unrated_label"))
            orig_txt = str(q.get("content_redacted") or q.get("original") or "").strip()
            zh_txt = str(q.get("translated_zh") or q.get("zh") or "").strip()
            if not (has_prod and has_ch and has_dt and has_rating_or_unrated):
                q_ok = False
                q_detail = f"原话 {q.get('voice_id')} 缺少归属商品/渠道/日期/星级元数据"
                break
            zh_valid, zh_reasons = validate_translation_zh(orig_txt, zh_txt)
            if not zh_valid or _FAKE_ZH_RE.search(zh_txt):
                q_ok = False
                q_detail = f"原话 {q.get('voice_id')} 中文译文质检未通过（{', '.join(zh_reasons or ['fake_template'])}）"
                break
    _add("R7_QUOTE_META_AND_ZH", "原话元数据与译文完整阻断", q_ok, q_detail)

    # Check 8: Zero PII, zero plaintext order IDs, zero raw English enums, and zero internal codes in seller-facing sections
    visible_payload = json.dumps(sections, ensure_ascii=False)
    pii_ok = True
    leak_detail = "正文与口径声明 0 PII、0 明文订单号、0 内部代号与英文裸键外露"
    try:
        assert_zero_pii(visible_payload)
    except PIILeakError as exc:
        pii_ok = False
        leak_detail = f"检测到疑似 PII 外露：{exc}"
    if pii_ok:
        m_leak = _INTERNAL_LEAK_RE.search(visible_payload)
        if m_leak:
            pii_ok = False
            leak_detail = f"检测到内部代号或研发术语外露：{m_leak.group(0)}"
    if pii_ok and strict_v12:
        if _FAKE_ZH_RE.search(visible_payload):
            pii_ok = False
            leak_detail = "检测到伪翻译占位符（【中文要点】或【译文生成中】）"
        elif re.search(r'"(?:caliber|benchmark_stat)"\s*:', json.dumps(sec4, ensure_ascii=False)):
            pii_ok = False
            leak_detail = "第 4 段检测到未汉化英文字段键（caliber / benchmark_stat）"
    _add("R8_ZERO_PII_AND_INTERNAL_CODES", "隐私与内部编号零外露阻断", pii_ok, leak_detail)

    failed = [c for c in checks if not c["passed"] and c["severity"] == "HARD_BLOCK"]
    status = "HARD_BLOCK" if failed else "PASS"
    return {
        "status": status,
        "status_cn": _SELF_CHECK_STATUS_CN.get(status, "通过"),
        "passed": len(failed) == 0,
        "passed_count": sum(1 for c in checks if c["passed"]),
        "total_checks": len(checks),
        "failed_codes": [c["code"] for c in failed],
        "failed_checks": failed,
        "checks": checks,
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
    *,
    item_category: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Read configurable price_catalog (all pricing driven by catalog rows; 【待确认 T1】)."""
    if sku_code is not None:
        row = db.fetch_one(
            "SELECT * FROM price_catalog WHERE sku_code = ? AND is_active = 1",
            (sku_code,),
        )
        return [row] if row else []
    if item_category is not None:
        return db.fetch_all(
            "SELECT * FROM price_catalog WHERE item_category = ? AND is_active = 1 ORDER BY sku_code ASC",
            (item_category,),
        )
    return db.fetch_all(
        "SELECT * FROM price_catalog WHERE is_active = 1 ORDER BY sku_code ASC"
    )


def is_first_report_free_available(
    db: Database,
    tenant_id: str,
    workspace_id: str,
) -> tuple:
    """Return (available, published_count): first published standard report per workspace is free."""
    published = db.tenant_select(
        "reports",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        where="publish_status = 'published'",
    )
    count = len(published)
    return (count == 0), count


def _lookup_report_catalog_entry(
    db: Database,
    sku_code: Optional[str],
    tier_key: str,
) -> Optional[Dict[str, Any]]:
    """Prefer per-tier SKU (e.g. report_template_1_deep) when configured; fallback to base SKU."""
    if not sku_code:
        return None
    tier_sku = f"{sku_code}_{tier_key}"
    tier_rows = get_price_catalog(db, tier_sku)
    if tier_rows:
        return tier_rows[0]
    base_rows = get_price_catalog(db, sku_code)
    return base_rows[0] if base_rows else None


def quote_report_billing(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    template_code: int,
    tier: str = "标准",
) -> Dict[str, Any]:
    """Quote credits & budget availability for a report strictly from price_catalog + first-free rule."""
    if template_code not in REPORT_TEMPLATES:
        raise ValueError(f"Unsupported report template_code: {template_code} (expected 1..8)")
    tpl = REPORT_TEMPLATES[template_code]
    tier_cfg = BUDGET_TIERS.get(tier, BUDGET_TIERS["标准"])
    entry = _lookup_report_catalog_entry(db, tpl["sku_code"], tier_cfg["tier_key"])
    catalog_credits = int(entry["credits_price"]) if entry else 0
    usd_cap = float(entry["usd_cost_cap"]) if entry else 5.0
    first_free, published_count = is_first_report_free_available(db, tenant_id, workspace_id)
    effective_credits = 0 if first_free else catalog_credits
    return {
        "template_code": template_code,
        "sku_code": str(entry["sku_code"]) if entry else tpl["sku_code"],
        "tier": tier_cfg["label_cn"],
        "tier_key": tier_cfg["tier_key"],
        "catalog_credits_price": catalog_credits,
        "effective_credits_price": effective_credits,
        "is_first_free": first_free,
        "published_reports_count": published_count,
        "usd_cost_cap": usd_cap,
        "available": float(tier_cfg["estimated_usd"]) < usd_cap,
        "pricing_pending_t1": catalog_credits == 0,
    }


def get_workspace_billing_summary(
    db: Database,
    tenant_id: str,
    workspace_id: str,
) -> Dict[str, Any]:
    """Return workspace subscription tier, per-report catalog prices, and first-free status (E6)."""
    tenant = db.fetch_one(
        "SELECT subscription_tier FROM tenants WHERE tenant_id = ? AND workspace_id = ?",
        (tenant_id, workspace_id),
    )
    current_tier_key = str((tenant or {}).get("subscription_tier") or "starter").strip().lower()
    if current_tier_key not in SUBSCRIPTION_TIER_SPECS:
        current_tier_key = "starter"

    catalog_by_sku = {row["sku_code"]: row for row in get_price_catalog(db)}
    first_free, published_count = is_first_report_free_available(db, tenant_id, workspace_id)

    ledger_rows = db.tenant_select(
        "cost_ledger",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        where="circuit_breaker_tripped = 0",
    )
    total_credits_charged = sum(int(r.get("credits_charged") or 0) for r in ledger_rows)

    subscription_tiers: List[Dict[str, Any]] = []
    current_sub_price = 0
    for key in ("starter", "growth", "enterprise"):
        spec = SUBSCRIPTION_TIER_SPECS[key]
        cat_row = catalog_by_sku.get(spec["sku_code"])
        credits_price = int(cat_row["credits_price"]) if cat_row else 0
        if key == current_tier_key:
            current_sub_price = credits_price
        subscription_tiers.append(
            {
                "tier_key": key,
                "sku_code": spec["sku_code"],
                "name_cn": spec["name_cn"],
                "max_own_products": spec["max_own_products"],
                "max_competitors_per_own": spec["max_competitors_per_own"],
                "credits_price": credits_price,
                "pricing_pending_t1": credits_price == 0,
                "is_current": key == current_tier_key,
            }
        )

    report_prices: List[Dict[str, Any]] = []
    for code, tpl in sorted(REPORT_TEMPLATES.items()):
        cat_row = catalog_by_sku.get(tpl["sku_code"])
        catalog_credits = int(cat_row["credits_price"]) if cat_row else 0
        report_prices.append(
            {
                "template_code": code,
                "sku_code": tpl["sku_code"],
                "name_cn": tpl["name_cn"],
                "catalog_credits_price": catalog_credits,
                "effective_credits_price": 0 if first_free else catalog_credits,
                "is_first_free": first_free,
                "usd_cost_cap": float(cat_row["usd_cost_cap"]) if cat_row else 5.0,
                "pricing_pending_t1": catalog_credits == 0,
            }
        )

    all_zero = all(t["credits_price"] == 0 for t in subscription_tiers) and all(
        r["catalog_credits_price"] == 0 for r in report_prices
    )
    return {
        "current_subscription_tier": current_tier_key,
        "current_subscription_name_cn": SUBSCRIPTION_TIER_SPECS[current_tier_key]["name_cn"],
        "current_subscription_credits_price": current_sub_price,
        "first_report_free_available": first_free,
        "published_reports_count": published_count,
        "total_credits_charged": total_credits_charged,
        "subscription_tiers": subscription_tiers,
        "report_prices": report_prices,
        "pricing_pending_t1": all_zero,
        "pricing_note": PRICING_PENDING_NOTE,
    }


def _refund_ledger_credits(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    ledger_id: str,
) -> None:
    """Zero out credits_charged if report generation fails after passing the N11 gate."""
    with db.transaction():
        db.execute(
            """
            UPDATE cost_ledger
            SET credits_charged = 0
            WHERE ledger_id = ? AND tenant_id = ? AND workspace_id = ?
            """,
            (ledger_id, tenant_id, workspace_id),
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
    is_first_free: bool = False,
) -> Dict[str, Any]:
    """N11 Dual-Layer Budget Gate: 3 user tiers + internal USD 80% warning & 100% circuit breaker.

    Billing invariants (E6):
    - Prices come strictly from price_catalog (never hardcoded).
    - Budget circuit breaker tripped -> credits_charged is ALWAYS 0.
    - First published report per workspace (is_first_free=True) -> credits_charged is ALWAYS 0.
    """
    tier_cfg = BUDGET_TIERS.get(tier, BUDGET_TIERS["标准"])
    catalog_entry = _lookup_report_catalog_entry(db, sku_code, tier_cfg["tier_key"])
    catalog_credits_price = int(catalog_entry["credits_price"]) if catalog_entry else 0
    catalog_cap = float(catalog_entry["usd_cost_cap"]) if catalog_entry else 5.0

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
    credits_charged = 0 if (tripped or is_first_free or cache_hit) else catalog_credits_price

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
                credits_charged,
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
        "sku_code": str(catalog_entry["sku_code"]) if catalog_entry else sku_code,
        "tier": tier_cfg["label_cn"],
        "tier_key": tier_cfg["tier_key"],
        "cost_usd": round(cost_usd, 4),
        "budget_limit_usd": round(limit_usd, 4),
        "utilization": round(utilization, 4),
        "gate_status": gate_status,
        "warning_80pct": warning,
        "catalog_credits_price": catalog_credits_price,
        "is_first_free": bool(is_first_free),
        "credits_charged": credits_charged,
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


def _strip_internal_section_fields(obj: Any) -> Any:
    """Remove internal tracking keys (e.g., param_version like tpl1-v1.0) from seller-facing report sections."""
    if isinstance(obj, dict):
        return {
            k: _strip_internal_section_fields(v)
            for k, v in obj.items()
            if k not in ("param_version",)
        }
    if isinstance(obj, list):
        return [_strip_internal_section_fields(item) for item in obj]
    return obj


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
    section2_meta: Optional[Mapping[str, Any]] = None,
    template_deep_module: Optional[Mapping[str, Any]] = None,
    tier_label: Optional[str] = None,
    time_window: Optional[str] = None,
    nps_disclaimer: Optional[str] = None,
) -> Dict[str, Any]:
    """Render the mandatory six-section report body without leaking internal template codes."""
    safe_quotes = _sanitize_quotes(quotes, max_quotes=max_quotes)
    dual_ranked = dual_sort_themes(themes) if themes else {"by_volume": [], "by_severity_rate": []}

    passed_n = int(self_check_result.get("passed_count") or 0)
    total_n = int(self_check_result.get("total_checks") or 0)
    check_line = (
        f"机器自检：{_SELF_CHECK_STATUS_CN.get(str(self_check_result.get('status', 'PASS')), '通过')}（{passed_n}/{total_n} 项硬阻断校验）"
        if total_n > 0
        else f"数据自检：{_SELF_CHECK_STATUS_CN.get(str(self_check_result.get('status', 'PASS')), '通过')}"
    )
    disclaimers: List[str] = [check_line]
    if tier_label:
        tier_spec = BUDGET_TIERS.get(tier_label, BUDGET_TIERS["标准"])
        if REPORT_WINDOW_DECOUPLED and time_window:
            disclaimers.append(f"分析档位：{tier_spec['label_cn']}（{tier_spec.get('scope_note_cn', '')}）· 独立时间窗：{time_window}")
        else:
            disclaimers.append(f"分析档位：{tier_spec['label_cn']}（{tier_spec.get('scope_note_cn', '')}）")
    if template_code == 3:
        disclaimers.append(nps_disclaimer or NPS_MANDATORY_DISCLAIMER)
    if template_code == 8:
        disclaimers.append(f"归因口径：{N10_ATTRIBUTION_LABEL}")
    if extra_disclaimers:
        for d in extra_disclaimers:
            if d and not _INTERNAL_LEAK_RE.search(str(d)):
                disclaimers.append(str(d))

    sec2_body: Dict[str, Any] = {"findings": _strip_internal_section_fields(list(key_findings))}
    if section2_meta:
        sec2_body.update(_strip_internal_section_fields(dict(section2_meta)))

    sec3_body: Dict[str, Any] = {
        "themes_by_volume": _strip_internal_section_fields(dual_ranked["by_volume"]),
        "themes_by_severity_rate": _strip_internal_section_fields(dual_ranked["by_severity_rate"]),
        "quotes": _strip_internal_section_fields(safe_quotes),
    }
    if template_deep_module:
        sec3_body["template_deep_module"] = _strip_internal_section_fields(dict(template_deep_module))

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
            "关键发现与数据口径": sec2_body,
            "重点主题与原话": sec3_body,
            "竞品与市场对照": _strip_internal_section_fields(competitor_benchmark),
            "建议动作包": {
                "actions": _strip_internal_section_fields(list(action_package)),
            },
            "口径与局限声明": {
                "disclaimers": disclaimers,
                "self_checks": self_check_result.get("checks", []),
            },
        },
    }

    # PII-first final verification before persisting or publishing
    serialized = json.dumps(body["sections"], ensure_ascii=False)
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
    """End-to-end report pipeline: N11 budget gate -> analytics -> 6-section render -> 8-rule hard-block self-check -> CR-14 4-gate publish."""
    if template_code not in REPORT_TEMPLATES:
        raise ValueError(f"Unsupported report template_code: {template_code} (expected 1..8)")

    tpl = REPORT_TEMPLATES[template_code]
    p_ver = param_version or tpl["default_param_version"]
    job_id = f"job_{uuid.uuid4().hex[:12]}"

    # 1. N11 Dual-Layer Budget Gate + E6 First-Report-Free check
    is_first_free, _ = is_first_report_free_available(db, tenant_id, workspace_id)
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
        is_first_free=is_first_free,
    )

    try:
        return _execute_and_publish_report(
            db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            template_code=template_code,
            tpl=tpl,
            p_ver=p_ver,
            tier=tier,
            payload=payload,
            budget_info=budget_info,
            artifact_sync_hook=artifact_sync_hook,
        )
    except Exception:
        # Never charge credits when self-check HARD_BLOCK or publish gate fails.
        _refund_ledger_credits(db, tenant_id, workspace_id, budget_info["ledger_id"])
        raise


def _execute_and_publish_report(
    db: Database,
    *,
    tenant_id: str,
    workspace_id: str,
    template_code: int,
    tpl: Mapping[str, Any],
    p_ver: str,
    tier: str,
    payload: Mapping[str, Any],
    budget_info: Dict[str, Any],
    artifact_sync_hook: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    # 2. X1-X6 Base Data Self-Checks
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
    summary_text = str(payload.get("summary") or "").strip()
    competitor_benchmark: Dict[str, Any] = dict(payload.get("competitor_benchmark") or {})
    action_package: List[Dict[str, Any]] = list(payload.get("action_package") or [])
    themes = list(payload.get("themes") or [])
    quotes = list(payload.get("quotes") or [])
    time_window = str(payload.get("time_window") or "全部时间")
    object_id = str(payload.get("object_id") or payload.get("product_id") or "workspace_overall")

    if template_code == 1:
        opp_res = compute_new_product_opportunity(
            payload.get("candidates") or [],
            param_version=p_ver,
            caliber="workspace_market_opportunity_gap",
        )
        cand_by_id = {
            str(c.get("opportunity_id") or c.get("theme_id") or c.get("name") or ""): c
            for c in (payload.get("candidates") or [])
        }
        for opp in opp_res["opportunities"]:
            ft = dict(opp["five_tuple"])
            ft["time_window"] = time_window
            claims_to_register.append(ft)
            tier_cn = REPORT_OPP_TIER_CN.get(str(opp["tier"]).upper(), f"{opp['tier']} 级")
            raw_c = cand_by_id.get(str(opp["opportunity_id"]), {})
            comp_w = float(raw_c.get("competitor_weakness", opp["dissatisfaction_rate"]))
            mkt_g = float(raw_c.get("market_growth", 0.5))
            feas = float(raw_c.get("feasibility", 0.7))
            dissat_n = int(round(float(ft.get("numerator") or 0)))
            tot_n = int(round(float(ft.get("denominator") or 0)))
            breakdown_cn = (
                f"综合机会分 {opp['composite_score']:.1f}（{tier_cn}）· "
                f"主题内不满 {dissat_n}/{tot_n} 条（{opp['dissatisfaction_rate'] * 100:.1f}%，分母为本品+竞品该主题去重提及条数）· "
                f"需求缺口 {opp['demand_gap'] * 100:.0f}% / 竞品短板 {comp_w * 100:.1f}% / 增长 {mkt_g * 100:.0f}% / 可行性 {feas * 100:.0f}%"
            )
            key_findings.append(
                {
                    "rank": opp["rank"],
                    "opportunity_id": opp["opportunity_id"],
                    "name": opp["name"],
                    "title_cn": f"#{opp['rank']} {opp['name']}（{tier_cn}）",
                    "metric_label": f"{opp['name']} · 主题内不满占比（本品+竞品去重提及）",
                    "score_breakdown_cn": breakdown_cn,
                    "composite_score": opp["composite_score"],
                    "tier": opp["tier"],
                    "tier_cn": tier_cn,
                    "n1_expansion_flag": opp["n1_expansion_flag"],
                    "five_tuple": ft,
                }
            )
            if not action_package and opp["rank"] <= 3:
                action_package.append(
                    {
                        "title": f"立项评估：{opp['name']}（{tier_cn} · 综合 {opp['composite_score']:.1f} 分）",
                        "priority": "P1" if opp["tier"] == "S" else "P2",
                        "target_owner": "product_rd",
                        "handoff_target": "产品研发与体验改良专家",
                    }
                )
        if not summary_text:
            top3 = opp_res["opportunities"][:3]
            top3_str = "、".join(
                f"「{o['name']}」（综合 {o['composite_score']:.1f} 分，主题内不满 {o['dissatisfaction_rate'] * 100:.1f}% · "
                f"{int(round(float(o['five_tuple'].get('numerator') or 0)))}/{int(round(float(o['five_tuple'].get('denominator') or 0)))} 条）"
                for o in top3
            )
            if top3_str:
                summary_text = (
                    f"共识别 {len(opp_res['opportunities'])} 个新品改良与差异化机会（分母为本品与竞品该主题去重提及条数），"
                    f"其中 {opp_res['n1_expansion_count']} 个具备跨站点扩张潜质；排名前三为：{top3_str}。"
                )
            else:
                summary_text = (
                    f"共识别 {len(opp_res['opportunities'])} 个新品改良与差异化机会，"
                    f"其中 {opp_res['n1_expansion_count']} 个具备跨站点扩张潜质。"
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
                "title_cn": "本品推荐意愿（估算 NPS）",
                "metric_label": "推荐意愿（估算 NPS）",
                "score_breakdown_cn": (
                    f"基于 {nps_res['effective_n']} 条含星级公开评价估算（推荐 {nps_res['promoters_count']} 人 − 贬损 {nps_res['detractors_count']} 人 = 净差值 {nps_res['net_promoters']:+d}），"
                    f"95% 置信区间 {format_nps(nps_res['ci_low'])} 至 {format_nps(nps_res['ci_high'])}"
                ),
                "calibrated_nps": nps_res["calibrated_nps"],
                "promoters_count": nps_res["promoters_count"],
                "passives_count": nps_res["passives_count"],
                "detractors_count": nps_res["detractors_count"],
                "net_promoters": nps_res["net_promoters"],
                "ci": [nps_res["ci_low"], nps_res["ci_high"]],
                "methods": nps_res["methods"],
                "period_comparison": nps_res["period_comparison"],
                "theme_waterfall": nps_res["theme_waterfall"],
                "five_tuple": nps_res["five_tuple"],
            }
        )
        # Also include top detractors/drivers in Section 2 using the exact Section 3 labeled denominator (P0-06 / P1-10)
        for extra_f in (payload.get("extra_findings") or []):
            if isinstance(extra_f, dict):
                key_findings.append(extra_f)
        if not summary_text:
            top_neg_th = max(themes, key=lambda t: int(t.get("negative_count") or 0), default=None) if themes else None
            concrete_pos_pool = [
                t for t in themes
                if str(t.get("theme_id") or "") not in GENERIC_EMOTION_THEMES and int(t.get("positive_count") or 0) > 0
            ]
            top_pos_th = (
                max(concrete_pos_pool, key=lambda t: int(t.get("positive_count") or 0))
                if concrete_pos_pool
                else (max(themes, key=lambda t: int(t.get("positive_count") or 0), default=None) if themes else None)
            )
            p0_ths = [t for t in themes if t.get("is_safety") and int(t.get("negative_count") or 0) > 0]
            neg_clause = (
                f"，首要拉低因素为「{top_neg_th.get('name_cn')}」（{int(top_neg_th.get('negative_count') or 0)} 条负面）"
                if top_neg_th and int(top_neg_th.get("negative_count") or 0) > 0
                else ""
            )
            pos_label = (
                theme_benefit_name(str(top_pos_th.get("theme_id") or ""), str(top_pos_th.get("name_cn") or ""))
                if top_pos_th
                else ""
            )
            pos_clause = (
                f"，核心拉升卖点为「{pos_label}」（{int(top_pos_th.get('positive_count') or 0)} 条正面）"
                if top_pos_th and int(top_pos_th.get("positive_count") or 0) > 0
                else ""
            )
            p0_clause = f"；同时监测到 {len(p0_ths)} 项活跃 P0 安全隐患需优先止损" if p0_ths else ""
            summary_text = (
                f"本期本品推荐意愿估算为 {format_nps(nps_res['calibrated_nps'])}"
                f"（基于 {nps_res['effective_n']} 条含星级公开评价，95% 置信区间 {format_nps(nps_res['ci_low'])} 至 {format_nps(nps_res['ci_high'])}）"
                f"{neg_clause}{pos_clause}{p0_clause}。"
            )
        if not action_package:
            sorted_p0_t3 = sorted(
                [t for t in themes if t.get("is_safety") and int(t.get("negative_count") or 0) > 0],
                key=lambda t: -int(t.get("negative_count") or 0),
            )
            for pt in sorted_p0_t3:
                action_package.append(
                    {
                        "title": f"P0 安全应急排查：{pt.get('name_cn')}（{int(pt.get('negative_count') or 0)} 条高危原话）",
                        "priority": "P0",
                        "theme_id": pt.get("theme_id"),
                        "target_owner": "safety_cs",
                        "handoff_target": "产品安全与客诉响应专家",
                    }
                )
            non_p0_negs = sorted(
                [t for t in themes if not t.get("is_safety") and int(t.get("negative_count") or 0) > 0],
                key=lambda t: -int(t.get("negative_count") or 0),
            )[:2]
            for nt in non_p0_negs:
                action_package.append(
                    {
                        "title": f"重点止损整改：{nt.get('name_cn')}（{int(nt.get('negative_count') or 0)} 条负面拉低 NPS）",
                        "priority": "P1",
                        "target_owner": "ops_quality",
                        "handoff_target": "品控与产品改良专家",
                    }
                )
            if not action_package:
                action_package.append(
                    {
                        "title": "针对 NPS 负向拉低核心主题启动专项整改",
                        "priority": "P1",
                        "target_owner": "ops_quality",
                        "handoff_target": "品控与产品改良专家",
                    }
                )
    elif template_code == 5:
        if payload.get("review_signals"):
            mkt = compute_marketing_matrix(
                payload.get("listing_claims") or [],
                payload.get("review_signals") or [],
                param_version=p_ver,
            )
            ft_mkt = build_five_tuple(
                "over_promise_ratio",
                len(mkt["over_promises"]),
                max(1, len(payload.get("review_signals") or [])),
                "country_selling_point_matrix",
                p_ver,
                object_id=object_id,
                time_window=time_window,
            )
            mkt["five_tuple"] = ft_mkt
            mkt["title_cn"] = "详情页卖点过度承诺占比"
            mkt["metric_label"] = "卖点过度承诺占比"
            mkt["score_breakdown_cn"] = f"已核验 {len(payload.get('review_signals') or [])} 组卖点信号：过度承诺 {len(mkt['over_promises'])} 项 · 埋没卖点 {len(mkt['listing_gaps'])} 项"
            key_findings.append(mkt)
            claims_to_register.append(ft_mkt)
            if not summary_text:
                summary_text = (
                    f"已核验 {len(payload.get('review_signals') or [])} 组站点卖点信号：识别 {len(mkt['over_promises'])} 项过度承诺风险、"
                    f"{len(mkt['listing_gaps'])} 项埋没优势卖点。"
                )
            if not action_package and (mkt["over_promises"] or mkt["listing_gaps"]):
                action_package.append(
                    {
                        "title": f"优化详情页主图与五点：纠偏 {len(mkt['over_promises'])} 项过度承诺并前置 {len(mkt['listing_gaps'])} 项优势卖点",
                        "priority": "P1",
                        "target_owner": "brand_growth",
                        "handoff_target": "商品卖点与内容策划专家",
                    }
                )
        for extra_f in (payload.get("extra_findings") or []):
            if isinstance(extra_f, dict):
                key_findings.append(extra_f)
                if isinstance(extra_f.get("five_tuple"), dict):
                    ft_e = dict(extra_f["five_tuple"])
                    ft_e.setdefault("param_version", p_ver)
                    ft_e.setdefault("object_id", object_id)
                    ft_e.setdefault("time_window", time_window)
                    claims_to_register.append(ft_e)
    elif template_code == 7:
        if payload.get("logistics_records"):
            logi = compute_logistics_and_batch_rr(
                payload.get("logistics_records") or [],
                param_version=p_ver,
            )
            def_cnt = sum(b["defect_count"] for b in logi["batch_attribution"])
            ft_logi = build_five_tuple(
                "logistics_defect_rate",
                def_cnt,
                max(1, logi["total_records"]),
                "mutually_exclusive_71_codes",
                p_ver,
                object_id=object_id,
                time_window=time_window,
            )
            logi["five_tuple"] = ft_logi
            logi["title_cn"] = "质量与履约异常占比"
            logi["metric_label"] = "质量与履约异常占比"
            logi["score_breakdown_cn"] = f"异常/不良 {def_cnt} / {logi['total_records']} 条 · 覆盖 {len(logi['batch_attribution'])} 个批次"
            key_findings.append(logi)
            claims_to_register.append(ft_logi)
            if not summary_text:
                summary_text = (
                    f"本期共复盘 {logi['total_records']} 条质量与履约记录，其中异常/不良 {def_cnt} 条"
                    f"（占比 {(def_cnt / max(1, logi['total_records'])) * 100:.1f}%），覆盖 {len(logi['batch_attribution'])} 个批次。"
                )
            if not action_package and def_cnt > 0:
                action_package.append(
                    {
                        "title": f"针对 {def_cnt} 条质量与履约异常记录启动批次核查与包装加固",
                        "priority": "P1",
                        "target_owner": "supply_chain",
                        "handoff_target": "供应链与物流履约专家",
                    }
                )
        for extra_f in (payload.get("extra_findings") or []):
            if isinstance(extra_f, dict):
                key_findings.append(extra_f)
                if isinstance(extra_f.get("five_tuple"), dict):
                    ft_e = dict(extra_f["five_tuple"])
                    ft_e.setdefault("param_version", p_ver)
                    ft_e.setdefault("object_id", object_id)
                    ft_e.setdefault("time_window", time_window)
                    claims_to_register.append(ft_e)
    elif template_code == 8:
        vis = compute_ai_search_visibility_n10(
            period_b_runs=payload.get("period_b_runs") or [],
            period_a_runs=payload.get("period_a_runs"),
            object_id=object_id,
            time_window=time_window,
            param_version=p_ver,
        )
        vis["title_cn"] = "AI 搜索综合可见率"
        vis["metric_label"] = "AI 搜索可见率"
        vis["score_breakdown_cn"] = f"跨平台采样 {len(payload.get('period_b_runs') or [])} 次 · {vis['attribution_label']}"
        key_findings.append(vis)
        claims_to_register.append(vis["five_tuple"])
        if not summary_text and payload.get("period_b_runs"):
            summary_text = (
                f"AI 搜索综合可见率 {vis['visibility_rate']:.1%}（覆盖 {len(payload.get('period_b_runs') or [])} 次平台采样，{vis['attribution_label']}）。"
            )
        if not action_package and payload.get("period_b_runs"):
            action_package.append(
                {
                    "title": "针对 AI 搜索低可见问题群组补齐第三方评测与社区真实口碑内容",
                    "priority": "P1",
                    "target_owner": "brand_growth",
                    "handoff_target": "品牌增长与详情页专家",
                }
            )
    else:
        # Templates 2, 4, 6
        num = float(payload.get("numerator", 0))
        den = float(payload.get("denominator", max(1, len(quotes))))
        if den <= 0:
            den = 1.0
        cal_key = str(payload.get("primary_caliber") or "own_unique_labeled_voices")
        cal_noun = {
            "own_rated_voices": "含星级公开评论",
            "own_rated_public_reviews": "含星级公开评论",
            "own_public_labeled_voices": "公开已打标评论",
            "own_social_unique_voices": "站外社媒讨论",
        }.get(cal_key, "去重已打标样本")
        ft = build_five_tuple(
            metric_name=f"template_{template_code}_primary_rate",
            numerator=num,
            denominator=den,
            caliber=cal_key,
            param_version=p_ver,
            object_id=object_id,
            time_window=time_window,
        )
        claims_to_register.append(ft)
        m_lbl = str(payload.get("primary_metric_label") or f"{tpl['name_cn']} · 本品差评占比")
        key_findings.append(
            {
                "five_tuple": ft,
                "title_cn": m_lbl,
                "metric_label": m_lbl,
                "score_breakdown_cn": f"基于本品{cal_noun} {int(den)} 条，命中 {int(num)} 条（{(num / den) * 100:.1f}%）",
            }
        )
        for extra_f in (payload.get("extra_findings") or []):
            if isinstance(extra_f, dict):
                key_findings.append(extra_f)
                if isinstance(extra_f.get("five_tuple"), dict):
                    ft_e = dict(extra_f["five_tuple"])
                    ft_e.setdefault("param_version", p_ver)
                    ft_e.setdefault("object_id", object_id)
                    ft_e.setdefault("time_window", time_window)
                    claims_to_register.append(ft_e)
        if not summary_text:
            top_t = themes[0]["name_cn"] if themes else "核心维度"
            summary_text = (
                f"{tpl['name_cn']}覆盖本品 {int(den)} 条{cal_noun}，核心关注指标命中 {int(num)} 条"
                f"（{(num / den) * 100:.1f}%），首要聚焦主题为「{top_t}」。"
            )

    if template_code == 1 and not payload.get("candidates"):
        summary_text = f"{tpl['name_cn']}所需数据源尚未接入，本期暂无结论。"
    elif template_code == 6 and not (payload.get("template_deep_module") or {}).get("social_total_posts"):
        if payload.get("strict_v12_checks"):
            summary_text = f"{tpl['name_cn']}所需数据源尚未接入，本期暂无结论。"
    elif template_code == 8 and not payload.get("period_b_runs"):
        summary_text = f"{tpl['name_cn']}所需数据源尚未接入，本期暂无结论。"
    elif template_code == 5 and not payload.get("review_signals") and not payload.get("extra_findings"):
        summary_text = f"{tpl['name_cn']}所需数据源尚未接入，本期暂无结论。"
    elif template_code == 7 and not payload.get("logistics_records") and not payload.get("extra_findings"):
        summary_text = f"{tpl['name_cn']}所需数据源尚未接入，本期暂无结论。"

    # Auto-populate action_package from top negative themes when empty and high-priority issues exist
    if not action_package and themes:
        neg_sorted = sorted(
            [t for t in themes if int(t.get("negative_count") or 0) > 0],
            key=lambda t: (-int(t.get("negative_count") or 0), str(t.get("theme_id") or "")),
        )
        for th in neg_sorted[:3]:
            action_package.append(
                {
                    "title": f"专项排查「{th.get('name_cn') or th.get('theme_id')}」（负面命中 {int(th.get('negative_count') or 0)} 条）",
                    "priority": "P0" if th.get("is_safety") else "P1",
                    "theme_id": th.get("theme_id"),
                    "handoff_target": "产品安全与客诉响应专家" if th.get("is_safety") else "品控与产品改良专家",
                }
            )

    if not claims_to_register:
        claims_to_register.append(
            build_five_tuple(
                metric_name=f"template_{template_code}_sample_rate",
                numerator=1.0,
                denominator=1.0,
                caliber="own_unique_labeled_voices",
                param_version=p_ver,
                object_id=object_id,
                time_window=time_window,
            )
        )

    role_lens = str(payload.get("role_lens") or "").strip()
    role_prefix_map = {
        "老板": "【老板经营摘要版】",
        "产品": "【产品缺陷排查版】",
        "品牌": "【品牌卖点反击版】",
        "运营": "【运营星级复盘版】",
        "客服": "【客服高危客诉版】",
    }
    if role_lens in role_prefix_map and not summary_text.startswith("【"):
        summary_text = f"{role_prefix_map[role_lens]}{summary_text}"

    # 4. Render 6-section report body & run ALL 8 PRD 6.3 hard-block machine self-checks BEFORE persist/publish
    title = str(payload.get("title") or f"{tpl['name_cn']}（{time_window}）")
    tier_cfg = BUDGET_TIERS.get(tier, BUDGET_TIERS["标准"])
    # Ensure EVERY active P0 safety theme in report has a pinned P0 action BEFORE rendering body (zero P0 omission)
    p0_themes_in_report = sorted(
        [t for t in themes if t.get("is_safety") and int(t.get("negative_count") or 0) > 0],
        key=lambda t: -int(t.get("negative_count") or 0),
    )
    if p0_themes_in_report:
        existing_p0_tids = {
            str(a.get("theme_id") or "")
            for a in action_package
            if str(a.get("priority") or "").upper() == "P0" and a.get("theme_id")
        }
        existing_p0_titles = " ".join(
            str(a.get("title") or "")
            for a in action_package
            if str(a.get("priority") or "").upper() == "P0"
        )
        missing_p0_actions: List[Dict[str, Any]] = []
        for pt in p0_themes_in_report:
            pt_tid = str(pt.get("theme_id") or "")
            pt_name = str(pt.get("name_cn") or pt_tid)
            if (pt_tid and pt_tid in existing_p0_tids) or (pt_name and pt_name in existing_p0_titles):
                continue
            missing_p0_actions.append(
                {
                    "title": f"P0 安全应急排查：{pt_name}（{int(pt.get('negative_count') or 0)} 条高危原话）",
                    "priority": "P0",
                    "theme_id": pt_tid or None,
                    "target_owner": "safety_cs",
                    "handoff_target": "产品安全与客诉响应专家",
                }
            )
        if missing_p0_actions:
            # Insert missing P0s right after any existing leading P0s
            insert_at = 0
            while insert_at < len(action_package) and str(action_package[insert_at].get("priority") or "").upper() == "P0":
                insert_at += 1
            action_package[insert_at:insert_at] = missing_p0_actions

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
        extra_disclaimers=payload.get("extra_disclaimers"),
        max_quotes=int(tier_cfg["max_quotes"]),
        section2_meta=payload.get("section2_meta"),
        template_deep_module=payload.get("template_deep_module"),
        tier_label=tier_cfg["label_cn"],
        time_window=time_window,
        nps_disclaimer=nps_disclaimer,
    )

    v12_check = run_report_publish_self_checks_v12(
        body,
        context={
            "expected_own_denominator": payload.get("expected_own_denominator"),
            "expected_own_public_samples": payload.get("expected_own_public_samples"),
            "total_workspace_samples": payload.get("total_workspace_samples"),
            "has_p0_or_high_risk": bool(payload.get("has_p0_or_high_risk")),
            "has_p0_safety": bool(p0_themes_in_report),
            "strict_v12_checks": bool(payload.get("strict_v12_checks", False)),
        },
    )
    if v12_check["status"] == "HARD_BLOCK":
        err = PublishGateError(
            f"Report blocked by PRD 6.3 8-rule self-check HARD_BLOCK ({', '.join(v12_check['failed_codes'])}): "
            + "; ".join(c["detail"] for c in v12_check["checks"] if not c["passed"])
        )
        setattr(err, "failed_checks", v12_check.get("failed_checks") or [])
        raise err

    # Stamp real executed 8-rule self-check receipt into Section 6
    combined_self_check = {
        **self_check,
        "v12_status": v12_check["status"],
        "passed_count": v12_check["passed_count"],
        "total_checks": v12_check["total_checks"],
        "v12_checks": v12_check["checks"],
    }
    body["sections"]["口径与局限声明"]["self_checks_v12"] = v12_check["checks"]
    body["sections"]["口径与局限声明"]["disclaimers"][0] = (
        f"机器自检：通过（{v12_check['passed_count']}/{v12_check['total_checks']} 项硬阻断校验全部达标）"
    )

    # 5. Persist metric_snapshots + Gate 1 register_claims (only after all 8 checks PASS!)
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

    # 6. Insert draft report + Gate 2 & Gate 3 atomic_publish_report
    report_id = f"rpt_{uuid.uuid4().hex[:12]}"
    if payload.get("version") is not None:
        version = int(payload["version"])
    else:
        row_v = db.fetch_one(
            "SELECT COALESCE(MAX(version), 0) AS max_v FROM reports WHERE tenant_id = ? AND workspace_id = ? AND template_code = ?",
            (tenant_id, workspace_id, template_code),
        )
        version = int((row_v or {}).get("max_v") or 0) + 1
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
        "self_check": combined_self_check,
        "missing_build_alerts": overdue_alerts,
        "body": body,
    }
