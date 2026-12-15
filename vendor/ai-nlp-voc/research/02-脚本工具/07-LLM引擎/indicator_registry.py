"""Indicator Registry — canonical 26-indicator contract for VOC insight storylines.

Each indicator has:
  - canonical_id, name, aliases
  - tag_mapping (which tag_ids feed into this indicator)
  - SQL template
  - min_sample_size, time_window
  - story_trigger (which storylines this indicator triggers, with SRAC thresholds)
  - Superset_dataset (which dataset this indicator is computed from)
  - owner_dept

Usage:
  from indicator_registry import INDICATOR_REGISTRY, get_indicators_for_storyline
  indicators = get_indicators_for_storyline('S01')

Canonical source: system_data/main_dim/governance/10_voc_analysis_dimension_catalog.md
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class IndicatorDef:
    canonical_id: str          # e.g. "BM-1"
    name: str                  # e.g. "VOC_NPS_adjusted"
    name_cn: str               # e.g. "加权净推荐值"
    indicator_type: str        # "基础监控" | "诊断归因" | "预测预警" | "行动分发"
    formula: str
    tag_filter: str            # SQL WHERE clause fragment for tag filtering
    time_window: str           # e.g. "7d", "30d"
    min_sample_size: int = 30
    story_triggers: list[str] = field(default_factory=list)  # e.g. ["S01", "S18"]
    srac_threshold: float = 6.0
    owner_dept: str = ""
    superset_dataset: str = ""
    external_deps: list[str] = field(default_factory=list)


# ── Canonical Indicator Registry ──────────────────────────────────

INDICATOR_REGISTRY: dict[str, IndicatorDef] = {
    # === 品牌与市场 (5 indicators) ===
    "BM-1": IndicatorDef(
        canonical_id="BM-1", name="VOC_NPS_adjusted", name_cn="加权净推荐值",
        indicator_type="基础监控",
        formula="(SUM(promoter_score * w) - SUM(detractor_score * w)) / (2.925 * COUNT(*))",
        tag_filter="proxy_nps_role IN ('promoter','detractor')",
        time_window="7d",
        story_triggers=["S01"],
        srac_threshold=7.5,
        owner_dept="品牌市场中心",
        superset_dataset="v_review_overview",
    ),
    "BM-2": IndicatorDef(
        canonical_id="BM-2", name="ATI", name_cn="广告信任指数",
        indicator_type="诊断归因",
        formula="1.0 - COUNT(tag IN A_negative)::float / NULLIF(COUNT(tag IN A_all), 0)",
        tag_filter="aipl_node='A'",
        time_window="7d",
        story_triggers=["S02"],
        owner_dept="品牌市场中心",
        superset_dataset="v_review_overview",
    ),
    "BM-3": IndicatorDef(
        canonical_id="BM-3", name="ITI", name_cn="信息透明度指数",
        indicator_type="诊断归因",
        formula="COUNT(tag IN I_positive)::float / NULLIF(COUNT(tag IN I_all), 0)",
        tag_filter="aipl_node='I'",
        time_window="30d",
        story_triggers=["S03"],
        owner_dept="品牌市场中心",
        superset_dataset="v_review_overview",
    ),
    "BM-4": IndicatorDef(
        canonical_id="BM-4", name="CEG", name_cn="竞品情感差距",
        indicator_type="预测预警",
        formula="AVG(CASE WHEN is_own THEN sentiment_score END) - AVG(CASE WHEN NOT is_own THEN sentiment_score END)",
        tag_filter="competitor_mentioned IS NOT NULL",
        time_window="30d",
        story_triggers=["S04"],
        srac_threshold=6.5,
        owner_dept="品牌市场中心",
        superset_dataset="v_label_brand",
        external_deps=["brand_id", "competitor_mentioned"],
    ),
    "BM-5": IndicatorDef(
        canonical_id="BM-5", name="SLI", name_cn="社媒先兆指数",
        indicator_type="预测预警",
        formula="MIN(review_date WHERE source IN ('reddit','meltwater')) - MIN(review_date WHERE source IN ('amazon','zendesk'))",
        tag_filter="same_theme cross-platform",
        time_window="realtime",
        min_sample_size=5,
        story_triggers=["S05"],
        srac_threshold=7.0,
        owner_dept="品牌市场中心",
        superset_dataset="v_review_overview",
        external_deps=["cross-platform theme alignment"],
    ),

    # === 营销与获客 (3 indicators) ===
    "MK-1": IndicatorDef(
        canonical_id="MK-1", name="SCI", name_cn="种草转化信心",
        indicator_type="基础监控",
        formula="(COUNT(A_promoter)::float / NULLIF(COUNT(A_all),0)) * ITI_score",
        tag_filter="aipl_node='A' AND proxy_nps_role='promoter'",
        time_window="30d",
        story_triggers=["S06"],
        owner_dept="电商运营部",
        superset_dataset="v_review_overview",
    ),
    "MK-2": IndicatorDef(
        canonical_id="MK-2", name="PPD", name_cn="价格感知偏差",
        indicator_type="诊断归因",
        formula="SUM(price_negative)::float / NULLIF(SUM(price_total), 0)",
        tag_filter="tag_id IN (price_tags)",
        time_window="7d",
        story_triggers=["S07", "S08"],
        owner_dept="电商运营部",
        superset_dataset="v_label_with_dept",
    ),
    "MK-3": IndicatorDef(
        canonical_id="MK-3", name="PFR", name_cn="承诺兑现率",
        indicator_type="行动分发",
        formula="1.0 - COUNT(L1_unfulfilled)::float / NULLIF(COUNT(P2_promise), 0)",
        tag_filter="P2 promise tags → L1 fulfillment check",
        time_window="30d",
        story_triggers=["S08"],
        owner_dept="电商运营部",
        superset_dataset="v_label_with_dept",
        external_deps=["P2→L1 tag pair mapping"],
    ),

    # === 销售与转化 (3 indicators) ===
    "SL-1": IndicatorDef(
        canonical_id="SL-1", name="PMF", name_cn="购买动机转化力",
        indicator_type="基础监控",
        formula="SUM(P1_P2_promoter)::float / NULLIF(SUM(P1_P2_total), 0)",
        tag_filter="aipl_node IN ('P1','P2')",
        time_window="30d",
        story_triggers=["S09"],
        owner_dept="电商运营部",
        superset_dataset="v_review_overview",
    ),
    "SL-2": IndicatorDef(
        canonical_id="SL-2", name="PAI", name_cn="促销真实性",
        indicator_type="诊断归因",
        formula="1.0 - COUNT(promo_false)::float / NULLIF(COUNT(promo_total), 0)",
        tag_filter="price_tags AND sentiment='negative'",
        time_window="30d",
        story_triggers=["S10"],
        owner_dept="电商运营部",
        superset_dataset="v_label_with_dept",
    ),
    "SL-3": IndicatorDef(
        canonical_id="SL-3", name="ICL", name_cn="库存投诉延迟",
        indicator_type="预测预警",
        formula="PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY complaint_days) FROM oos_to_complaint",
        tag_filter="logistics tags WITH external inventory data",
        time_window="7d",
        story_triggers=["S11"],
        owner_dept="仓储物流部",
        superset_dataset="v_label_with_dept",
        external_deps=["external_inventory_data"],
    ),

    # === 产品与研发 (6 indicators) ===
    "PD-1": IndicatorDef(
        canonical_id="PD-1", name="PLH", name_cn="品线健康度",
        indicator_type="基础监控",
        formula="SUM(positive * urgency_weight) / NULLIF(SUM(negative * urgency_weight), 0)",
        tag_filter="L1 AND L2S tags",
        time_window="7d",
        min_sample_size=50,
        story_triggers=["S12", "S14"],
        srac_threshold=6.5,
        owner_dept="产品中心",
        superset_dataset="v_dept_topic_summary",
    ),
    "PD-2": IndicatorDef(
        canonical_id="PD-2", name="TUI", name_cn="标签紧急度指数",
        indicator_type="诊断归因",
        formula="P0*1.0 + P1*0.7 + P2*0.3 * risk_multiplier * sentiment_multiplier",
        tag_filter="ALL tags",
        time_window="realtime",
        story_triggers=["S13"],
        srac_threshold=8.0,
        owner_dept="产品中心",
        superset_dataset="v_dept_topic_summary",
    ),
    "PD-3": IndicatorDef(
        canonical_id="PD-3", name="SPH", name_cn="SPU问题热力",
        indicator_type="诊断归因",
        formula="SUM(L2S_negative * TUI) / NULLIF(SUM(SPU_mentions), 0)",
        tag_filter="L2S tags with negative sentiment",
        time_window="30d",
        story_triggers=["S14"],
        srac_threshold=7.0,
        owner_dept="产品中心",
        superset_dataset="v_label_with_dept",
    ),
    "PD-4": IndicatorDef(
        canonical_id="PD-4", name="DA", name_cn="衰退加速度",
        indicator_type="预测预警",
        formula="d2(volume)/dt2 WHERE < 0 → alert",
        tag_filter="ALL tags time-series",
        time_window="7d",
        story_triggers=["S15"],
        owner_dept="产品中心",
        superset_dataset="v_dept_topic_summary",
    ),
    "PD-5": IndicatorDef(
        canonical_id="PD-5", name="SPC", name_cn="策略包修复周期",
        indicator_type="行动分发",
        formula="DATEDIFF(day, strategy_assigned, volume_decreased_50pct)",
        tag_filter="strategy_package IS NOT NULL",
        time_window="30d",
        min_sample_size=10,
        story_triggers=["S16"],
        owner_dept="产品中心",
        superset_dataset="v_label_with_dept",
        external_deps=["strategy_package assignment log"],
    ),
    "PD-6": IndicatorDef(
        canonical_id="PD-6", name="QVC", name_cn="品质波动系数",
        indicator_type="预测预警",
        formula="STDDEV(monthly_volume) / NULLIF(AVG(monthly_volume), 0)",
        tag_filter="problem_type='产品性能' AND sentiment='negative'",
        time_window="30d",
        story_triggers=["S17"],
        owner_dept="产品中心",
        superset_dataset="v_dept_topic_summary",
    ),

    # === 供应链与物流 (4 indicators) ===
    "SC-1": IndicatorDef(
        canonical_id="SC-1", name="LSS", name_cn="物流满意度",
        indicator_type="基础监控",
        formula="SUM(logistics_positive)::float / NULLIF(SUM(logistics_total), 0)",
        tag_filter="dept_owner='仓储物流部'",
        time_window="7d",
        story_triggers=["S18"],
        owner_dept="仓储物流部",
        superset_dataset="v_label_with_dept",
    ),
    "SC-2": IndicatorDef(
        canonical_id="SC-2", name="CLCR", name_cn="跨境物流投诉率",
        indicator_type="诊断归因",
        formula="SUM(non_US_logistics_negative)::float / NULLIF(SUM(non_US_total), 0)",
        tag_filter="logistics AND country_code != 'US'",
        time_window="30d",
        story_triggers=["S19"],
        owner_dept="仓储物流部",
        superset_dataset="v_label_with_dept",
        external_deps=["country_code"],
    ),
    "SC-3": IndicatorDef(
        canonical_id="SC-3", name="PCR", name_cn="包装投诉率",
        indicator_type="诊断归因",
        formula="SUM(packaging_negative)::float / NULLIF(SUM(packaging_total), 0)",
        tag_filter="packaging tags",
        time_window="30d",
        story_triggers=["S20"],
        owner_dept="仓储物流部",
        superset_dataset="v_label_with_dept",
    ),
    "SC-4": IndicatorDef(
        canonical_id="SC-4", name="LTD", name_cn="物流时效偏差",
        indicator_type="行动分发",
        formula="SUM(CASE WHEN actual_days > promised_days THEN 1 ELSE 0 END)::float / NULLIF(COUNT(*), 0)",
        tag_filter="logistics AND tracking_available",
        time_window="7d",
        story_triggers=["S21"],
        owner_dept="仓储物流部",
        superset_dataset="v_label_with_dept",
        external_deps=["tracking_delivery_times"],
    ),

    # === 客服与售后 (4 indicators) ===
    "CS-1": IndicatorDef(
        canonical_id="CS-1", name="CSS", name_cn="客服满意度",
        indicator_type="基础监控",
        formula="SUM(cs_positive)::float / NULLIF(SUM(cs_total), 0)",
        tag_filter="dept_owner='全球客服中心'",
        time_window="7d",
        story_triggers=["S22"],
        owner_dept="全球客服中心",
        superset_dataset="v_label_with_dept",
    ),
    "CS-2": IndicatorDef(
        canonical_id="CS-2", name="RPI", name_cn="退换货痛苦指数",
        indicator_type="诊断归因",
        formula="SUM(return_negative * P0_weight) / NULLIF(SUM(return_total), 0)",
        tag_filter="return/exchange tags",
        time_window="30d",
        story_triggers=["S23"],
        owner_dept="全球客服中心",
        superset_dataset="v_label_with_dept",
    ),
    "CS-3": IndicatorDef(
        canonical_id="CS-3", name="EUR", name_cn="投诉升级率",
        indicator_type="诊断归因",
        formula="COUNT(L2_negative → L1_same_topic)::float / NULLIF(COUNT(L2_negative), 0)",
        tag_filter="L2 negative → L1 same-theme check",
        time_window="30d",
        story_triggers=["S24"],
        owner_dept="全球客服中心",
        superset_dataset="v_label_with_dept",
        external_deps=["user-level tracking"],
    ),
    "CS-4": IndicatorDef(
        canonical_id="CS-4", name="TRR", name_cn="信任恢复率",
        indicator_type="行动分发",
        formula="COUNT(L2_complaint → L3_promoter)::float / NULLIF(COUNT(L2_complaint), 0)",
        tag_filter="L2 complaint → same-user L3 promoter",
        time_window="30d",
        story_triggers=["S25"],
        owner_dept="全球客服中心",
        superset_dataset="v_label_with_dept",
        external_deps=["user-level tracking"],
    ),

    # === 客户体验与忠诚 (5 indicators) ===
    "CL-1": IndicatorDef(
        canonical_id="CL-1", name="RWI", name_cn="推荐意愿",
        indicator_type="基础监控",
        formula="SUM(recommend_positive)::float / NULLIF(SUM(recommend_total), 0)",
        tag_filter="recommendation intent tags",
        time_window="30d",
        story_triggers=["S26"],
        owner_dept="品牌市场中心",
        superset_dataset="v_review_overview",
    ),
    "CL-2": IndicatorDef(
        canonical_id="CL-2", name="RSS", name_cn="复购信号消失",
        indicator_type="诊断归因",
        formula="1.0 - SUM(repurchase_intent)::float / NULLIF(SUM(P2_total), 0)",
        tag_filter="P2 AND repurchase tags",
        time_window="30d",
        story_triggers=["S27"],
        owner_dept="电商运营部",
        superset_dataset="v_review_overview",
    ),
    "CL-3": IndicatorDef(
        canonical_id="CL-3", name="NMPI", name_cn="新手流失指数",
        indicator_type="诊断归因",
        formula="SUM(non_returning_new_mom)::float / NULLIF(SUM(new_mom_total), 0)",
        tag_filter="persona='first_time_parent' AND sentiment='negative'",
        time_window="30d",
        story_triggers=["S28"],
        owner_dept="产品中心",
        superset_dataset="v_review_overview",
        external_deps=["persona_tags"],
    ),
    "CL-4": IndicatorDef(
        canonical_id="CL-4", name="CAS", name_cn="高价值用户沉默信号",
        indicator_type="预测预警",
        formula="SUM(L1_negative AND 30d_no_L3)::float / NULLIF(SUM(high_value_users), 0)",
        tag_filter="L1 negative + 30d absence of L3 positive",
        time_window="30d",
        story_triggers=["S29"],
        owner_dept="电商运营部",
        superset_dataset="v_review_overview",
        external_deps=["user-level cohort tracking", "user_value_segmentation"],
    ),

    # === 运营与质量 (5 indicators) ===
    "OQ-1": IndicatorDef(
        canonical_id="OQ-1", name="P0R", name_cn="P0问题触发率",
        indicator_type="基础监控",
        formula="COUNT(P0_tags)::float / NULLIF(COUNT(all), 0)",
        tag_filter="priority='P0'",
        time_window="7d",
        story_triggers=["S30"],
        srac_threshold=8.0,
        owner_dept="品质管理中心",
        superset_dataset="v_dept_topic_summary",
    ),
    "OQ-2": IndicatorDef(
        canonical_id="OQ-2", name="SSR", name_cn="安全问题信号率",
        indicator_type="诊断归因",
        formula="COUNT(safety_tags)::float / NULLIF(COUNT(all), 0)",
        tag_filter="risk_level='high' AND safety_related",
        time_window="7d",
        story_triggers=["S31"],
        srac_threshold=9.0,  # safety requires highest threshold
        owner_dept="品质管理中心",
        superset_dataset="v_dept_topic_summary",
    ),
    "OQ-3": IndicatorDef(
        canonical_id="OQ-3", name="DSR", name_cn="部门SLA达标率",
        indicator_type="行动分发",
        formula="COUNT(SLA_met)::float / NULLIF(COUNT(SLA_total), 0)",
        tag_filter="dept_owner-specific SLA tags",
        time_window="30d",
        story_triggers=["S32"],
        owner_dept="品质管理中心",
        superset_dataset="v_dept_kpi",
        external_deps=["dept_SLA_definitions"],
    ),
    "OQ-4": IndicatorDef(
        canonical_id="OQ-4", name="REE", name_cn="风险暴露度",
        indicator_type="预测预警",
        formula="SUM(risk_score * volume) / NULLIF(SUM(volume), 0)",
        tag_filter="dynamic_risk_level IS NOT NULL",
        time_window="7d",
        story_triggers=["S33"],
        owner_dept="品质管理中心",
        superset_dataset="v_dept_topic_summary",
    ),
}


# ── Storyline-to-Indicator Mapping ────────────────────────────────

def get_indicators_for_storyline(storyline_id: str) -> list[IndicatorDef]:
    """Return all indicators that trigger a given storyline."""
    return [
        ind for ind in INDICATOR_REGISTRY.values()
        if storyline_id in ind.story_triggers
    ]


def get_storylines_for_indicator(indicator_id: str) -> list[str]:
    """Return all storylines triggered by a given indicator."""
    ind = INDICATOR_REGISTRY.get(indicator_id)
    return ind.story_triggers if ind else []


def verify_registry() -> dict:
    """Verify registry integrity: no dangling references, all storylines covered."""
    report = {
        "total_indicators": len(INDICATOR_REGISTRY),
        "total_storylines_covered": 0,
        "storylines_not_covered": [],
        "indicators_missing_dept": [],
        "indicators_missing_dataset": [],
        "indicators_with_external_deps": [],
    }

    all_storylines = {f"S{s:02d}" for s in range(1, 38)}
    covered = set()
    for ind in INDICATOR_REGISTRY.values():
        covered.update(ind.story_triggers)
        if not ind.owner_dept:
            report["indicators_missing_dept"].append(ind.canonical_id)
        if not ind.superset_dataset:
            report["indicators_missing_dataset"].append(ind.canonical_id)
        if ind.external_deps:
            report["indicators_with_external_deps"].append({
                "id": ind.canonical_id,
                "deps": ind.external_deps,
            })

    report["total_storylines_covered"] = len(covered)
    report["storylines_not_covered"] = sorted(all_storylines - covered)

    return report


# ── Self-test ─────────────────────────────────────────────────────

if __name__ == "__main__":
    report = verify_registry()
    print(f"Indicator Registry Verification:")
    print(f"  Total indicators: {report['total_indicators']}")
    print(f"  Storylines covered: {report['total_storylines_covered']}/37")
    if report['storylines_not_covered']:
        print(f"  ⚠️  Not covered: {report['storylines_not_covered']}")
    if report['indicators_missing_dept']:
        print(f"  ⚠️  Missing dept: {report['indicators_missing_dept']}")
    if report['indicators_missing_dataset']:
        print(f"  ⚠️  Missing dataset: {report['indicators_missing_dataset']}")
    print(f"  With external deps: {len(report['indicators_with_external_deps'])}")
    for d in report['indicators_with_external_deps']:
        print(f"    {d['id']}: {d['deps']}")

    # Verify: BM-1 triggers S01
    s01_indicators = get_indicators_for_storyline("S01")
    print(f"\n  S01 indicators: {[i.canonical_id for i in s01_indicators]}")
    assert len(s01_indicators) > 0, "S01 must have at least one indicator!"
    print(f"  ✅ Registry self-test passed")
