"""Centralized PRD v1.2 configuration, canonical 60-theme dictionary, and shared scoring/polarity rules.

All pending-decision parameters (【待定-01】~【待定-05】) are converged in this single backend
config module using the PRD v1.2 recommended baseline defaults so any threshold can be
adjusted in one place without touching business logic.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, FrozenSet, Mapping, Optional, Sequence, Tuple

# ============================================================================
# 【待定-01】~【待定-05】 Converged Configurable Parameters (PRD v1.2 Baseline)
# ============================================================================

# 【待定-01】 Production workspaces NEVER expose calibrated/derived preview switches.
# In non-production environments, calibrated tables stay OFF by default and may only be
# previewed via explicit internal debug flag (?debug_preview=calibrated).
ALLOW_HIDDEN_CALIBRATED_PREVIEW_IN_NON_PROD: bool = True

# 【待定-02】 Unified Product Health Score Weights (0-100)
HEALTH_SCORE_CONFIG: Dict[str, Any] = {
    "rating_weight": 30.0,
    "nps_weight": 15.0,
    "base_reputation_weight": 45.0,  # rating (30) + nps (15)
    "negative_control_weight": 35.0,
    "core_negative_rate_cap": 0.40,
    "safety_weight": 12.0,
    "return_weight": 8.0,
    "return_rate_cap": 0.20,
    "p0_per_theme_deduction": 6.0,
    "p0_open_score_cap": 69.0,
    "tier_healthy_min": 75.0,
    "tier_watch_min": 55.0,
}

# 【待定-03】 Unified 3-State Theme Polarity & Brand-Compliance Routing
# Negative concentration formula (Scheme B — strict polar denominator): neg / (pos + neg) <= 25%.
POLARITY_CONFIG: Dict[str, Any] = {
    "within_neg_denominator_mode": "polar_only",     # 'polar_only' = neg/(pos+neg); 'all_mentions' = neg/total
    "pure_selling_point_max_within_neg_rate": 0.25,  # within-theme neg <= 25%
    "pure_selling_point_min_positive": 5,            # normal workspace >= 5
    "pure_selling_point_min_positive_small": 3,      # small-sample workspace (< 100 labeled) >= 3
    "small_sample_workspace_threshold": 100,
    "polarized_min_total": 5,
    "polarized_min_pos_share": 0.30,
    "polarized_min_neg_share": 0.30,
}

# PRD v1.2 Unified Effect-Review Retest Schedule (§1.3 / §2.3 / §3.4 / §5.4: +7 / +21 / +30 days)
RETEST_SCHEDULE_CONFIG: Dict[str, Any] = {
    "offsets_days": (7, 21, 30),
    "label": "+7/+21/+30d",
    "label_cn": "+7 / +21 / +30 天",
}

# 【待定-04】 Report Tiers Decoupled from Time Window (Scheme A Recommended)
REPORT_WINDOW_DECOUPLED: bool = True
REPORT_TIER_SPECS: Dict[str, Dict[str, Any]] = {
    "标准": {
        "tier_key": "standard",
        "label_cn": "标准",
        "max_competitors": 3,
        "max_samples": 2000,
        "max_quotes": 15,
        "estimated_usd": 1.2,
        "scope_note_cn": "1 本品 + 至多 3 竞品 · 上限 2,000 条样本 · 核心 6 段与 15 条原话",
    },
    "深度": {
        "tier_key": "deep",
        "label_cn": "深度",
        "max_competitors": 6,
        "max_samples": 10000,
        "max_quotes": 40,
        "estimated_usd": 2.8,
        "scope_note_cn": "1 本品 + 至多 6 竞品 · 上限 10,000 条样本 · 含多站点细分与 40 条原话",
    },
    "全量": {
        "tier_key": "full",
        "label_cn": "全量",
        "max_competitors": 10,
        "max_samples": None,
        "max_quotes": 100,
        "estimated_usd": 4.2,
        "scope_note_cn": "1 本品 + 10 竞品 · 不限样本 · 全维深度模块与 100 条原话",
    },
}

# 【待定-05】 Default Expanded Opportunity Count per Role Lens
DEFAULT_OPPORTUNITY_EXPAND_COUNT: Dict[str, int] = {
    "老板": 3,
    "产品": 2,
    "品牌": 5,
    "运营": 5,
    "客服": 0,  # CS collapses positive opportunities to single summary strip
}

# P0 guarantees at least this many regular non-P0 focus risks remain visible below pinned P0s
MIN_REGULAR_RISKS_BELOW_P0: int = 3

# Effect-Review Weekly Competitor Guardrail (prevents 1-2 review/SKU median snapping to 100%)
EFFECT_WEEKLY_CONFIG: Dict[str, int] = {
    "min_own_samples_per_week": 5,
    "min_per_comp_samples_per_week": 3,
    "min_comp_products_for_weekly_median": 3,
    "min_weekly_control_samples": 15,
}

# Regular Theme Risk Grading & Batch RR Guardrails (PRD 6.4 #6)
REGULAR_RISK_CONFIG: Dict[str, Any] = {
    "high_priority_min_neg_rate_pct": 5.0,
    "high_priority_min_comp_gap_pp": 1.5,
    "high_priority_comp_ratio": 2.0,
    "high_priority_comp_ratio_min_count": 15,
    "country_min_samples_for_pct": 10,
    "batch_rr_flag_min_rr": 1.3,
    "batch_rr_flag_min_defects": 5,
    "batch_rr_flag_max_p": 0.05,
    "batch_rr_watch_min_rr": 1.2,
}

# Opportunity Score Weights (PRD 6.4 #2)
OPPORTUNITY_SCORE_CONFIG: Dict[str, float] = {
    "w_own_pos": 0.45,
    "w_comp_neg_gap": 0.40,
    "w_growth_21d": 0.15,
    "bayesian_prior": 10.0,
}

# Sub-Issue / Sub-Selling-Point Clustering Guardrails (PRD 6.2 #3)
SUBCLUSTER_CONFIG: Dict[str, Any] = {
    "min_theme_voices": 5,
    "min_cluster_voices": 2,
    "max_clusters": 5,
    "max_other_share": 0.25,
}

# ============================================================================
# P0 Hardware/Personal Safety Whitelist vs P1 Brand & Compliance Risk
# ============================================================================

# Strictly hardware / bodily / electrical / chemical safety ONLY.
P0_HARDWARE_SAFETY_THEME_IDS: FrozenSet[str] = frozenset(
    {
        "THM-PQ-01",  # 电气与过热安全隐患
        "THM-PQ-02",  # 物理伤害与尖锐风险
        "THM-PQ-03",  # 异味与有害化学残留
    }
)

# Brand trust / authenticity / white-label / certification claims -> P1 Brand & Compliance Risk
BRAND_COMPLIANCE_P1_THEME_IDS: FrozenSet[str] = frozenset(
    {
        "THM-ME-07",  # 正品疑虑与品牌信任度
        "THM-ME-09",  # 合规认证与宣称真实性
    }
)

# Core hardware & quality themes used for health score negative-control component
CORE_QUALITY_THEME_PREFIXES: Tuple[str, ...] = ("THM-PQ-", "THM-UD-")

# Ops Listing-compliant opportunity exclusion list (no coupons/pricing/shipping/support/generic advocacy)
NON_LISTING_OPPORTUNITY_THEMES: FrozenSet[str] = frozenset(
    {
        "THM-VP-02",
        "THM-VP-03",
        "THM-VP-05",
        "THM-VP-06",
        "THM-LP-01",
        "THM-LP-02",
        "THM-LP-03",
        "THM-LP-04",
        "THM-LP-05",
        "THM-LP-06",
        "THM-LP-07",
        "THM-LP-09",
        "THM-LP-10",
        "THM-CS-01",
        "THM-CS-02",
        "THM-CS-03",
        "THM-CS-04",
        "THM-CS-05",
        "THM-CS-06",
        "THM-CS-07",
        "THM-CS-08",
        "THM-CS-09",
        "THM-CS-10",
    }
)

# Generic emotional advocacy themes filtered out when picking concrete product attributes per country
GENERIC_EMOTION_THEMES: FrozenSet[str] = frozenset({"THM-ME-10", "THM-CS-10"})


def is_production_env(env: Optional[Mapping[str, str]] = None) -> bool:
    env_map = os.environ if env is None else env
    return str(env_map.get("VOC_ENV") or "development").strip().lower() == "production"


def is_calibrated_preview_allowed(
    params: Optional[Mapping[str, Any]] = None,
    *,
    env: Optional[Mapping[str, str]] = None,
) -> bool:
    """PRD 【待定-01】: Formal workspaces ALWAYS run pure real data.

    Calibrated preview tables may ONLY be enabled in non-production environments when an
    explicit hidden debug flag (`debug_preview=calibrated` or legacy internal `data_mode=calibrated_debug`)
    is passed. Default is ALWAYS False (100% real data).
    """
    if is_production_env(env) or not ALLOW_HIDDEN_CALIBRATED_PREVIEW_IN_NON_PROD:
        return False
    if not params:
        return False
    dbg = str(params.get("debug_preview") or "").strip().lower()
    if dbg in ("1", "true", "calibrated", "full"):
        return True
    mode = str(params.get("data_mode") or "").strip().lower()
    if mode in ("calibrated_debug", "debug_full"):
        return True
    return False


# ============================================================================
# Unified 100% Chinese Enum Dictionaries (PRD 7.3 Redline 1)
# ============================================================================

PUBLIC_SOURCE_DOMAINS: FrozenSet[str] = frozenset({"review", "social", "qa", "ai_visibility"})

DOMAIN_LABELS_CN: Dict[str, str] = {
    "review": "公开评论",
    "social": "社区讨论",
    "qa": "站内问答",
    "return": "退货原因",
    "service_ticket": "客服工单",
    "buyer_message": "买家消息",
    "seller_feedback": "卖家反馈",
    "order": "订单备注",
    "fulfillment": "履约异常",
    "ai_visibility": "AI 搜索采样",
}

LANG_LABELS_CN: Dict[str, str] = {
    "en": "英语",
    "de": "德语",
    "ja": "日语",
    "fr": "法语",
    "es": "西班牙语",
    "it": "意大利语",
    "zh": "中文",
    "sv": "瑞典语",
    "nl": "荷兰语",
    "pl": "波兰语",
    "pt": "葡萄牙语",
    "ko": "韩语",
    "ru": "俄语",
    "da": "丹麦语",
    "no": "挪威语",
    "fi": "芬兰语",
    "tr": "土耳其语",
    "ar": "阿拉伯语",
    "unknown": "其他语种",
}

PLATFORM_LABELS_CN: Dict[str, str] = {
    "amazon": "Amazon",
    "shopify": "Shopify",
    "walmart": "Walmart",
    "zendesk": "Zendesk",
    "edesk": "eDesk",
    "tiktok": "TikTok Shop",
    "reddit": "Reddit",
}

CARRIER_LABELS_CN: Dict[str, str] = {
    "UPS_FBA": "UPS（FBA 配送）",
    "TBA_AMZL": "亚马逊自营物流（AMZL）",
    "AMZL_US": "亚马逊自营物流（AMZL）",
    "FEDEX_FBA": "联邦快递（FBA 配送）",
    "FBA": "亚马逊 FBA 配送",
    "AMZL": "亚马逊自营物流（AMZL）",
    "UPS": "UPS 快递",
    "FEDEX": "联邦快递（FedEx）",
    "USPS": "美国邮政（USPS）",
    "DHL": "DHL 快递",
    "DPD": "DPD 欧洲快递",
    "HERMES": "Hermes 配送",
    "EVRI": "Evri 快递",
    "ROYAL_MAIL": "英国皇家邮政",
    "COLISSIMO": "法国邮政（Colissimo）",
    "POSTE_ITALIANE": "意大利邮政",
    "CORREOS": "西班牙邮政",
    "CANADA_POST": "加拿大邮政",
    "YAMATO": "日本黑猫宅急便",
    "SAGAWA": "日本佐川急便",
    "3PL": "第三方海外仓履约",
}

FACTORY_LABELS_CN: Dict[str, str] = {
    "DG-LineA": "东莞产线 A",
    "DG-LineB": "东莞产线 B",
    "DG-LineC": "东莞产线 C",
    "SZ-LineA": "深圳产线 A",
    "SZ-LineB": "深圳产线 B",
    "NB-LineA": "宁波产线 A",
    "NB-LineB": "宁波产线 B",
    "GD-OEM-01": "广东代工厂 1 号线",
    "GD-OEM-02": "广东代工厂 2 号线",
    "Plant-A": "华南合作产线 A",
    "Plant-B": "华南合作产线 B",
    "Plant-C": "华东合作产线 C",
}

# Canonical 8 Sage App Experts (PRD 2.2)
CANONICAL_EIGHT_EXPERTS: Tuple[str, ...] = (
    "产品安全与客诉响应专家",
    "品控与产品改良专家",
    "产品研发与体验改良专家",
    "商品卖点与内容策划专家",
    "品牌增长与详情页专家",
    "定价与转化优化专家",
    "供应链与物流履约专家",
    "客服体验与退货减损专家",
)

REPORT_OPP_TIER_CN: Dict[str, str] = {
    "S": "S 级（优先立项）",
    "A": "A 级（重点推进）",
    "B": "B 级（持续观察）",
    "C": "C 级（暂缓观察）",
}


def localize_domain(domain: Optional[str]) -> str:
    key = str(domain or "review").strip().lower()
    return DOMAIN_LABELS_CN.get(key, "其他渠道")


def localize_lang(lang: Optional[str]) -> str:
    key = str(lang or "en").strip().lower().split("-")[0]
    return LANG_LABELS_CN.get(key, "其他语种")


def localize_carrier(raw_carrier: Optional[str]) -> str:
    raw = str(raw_carrier or "").strip()
    if not raw or raw == "未标注承运商":
        return "未标注承运商"
    norm = raw.upper().replace("-", "_").replace(" ", "_")
    if norm in CARRIER_LABELS_CN:
        return CARRIER_LABELS_CN[norm]
    for code, label in sorted(CARRIER_LABELS_CN.items(), key=lambda kv: -len(kv[0])):
        if code in norm:
            return label
    return raw


def localize_factory(raw_factory: Optional[str]) -> str:
    raw = str(raw_factory or "").strip()
    if not raw:
        return "未标注产线"
    if raw in FACTORY_LABELS_CN:
        return FACTORY_LABELS_CN[raw]
    m = re.match(r"^([A-Z]{2,6})[-_]?Line[-_]?([A-Z0-9]+)$", raw, re.I)
    if m:
        region_map = {"DG": "东莞", "SZ": "深圳", "NB": "宁波", "GD": "广东", "ZJ": "浙江", "JS": "江苏", "PLANT": "合作"}
        reg = region_map.get(m.group(1).upper(), m.group(1).upper())
        return f"{reg}产线 {m.group(2).upper()}"
    m_plant = re.match(r"^Plant[-_\s]?([A-Z0-9]+)$", raw, re.I)
    if m_plant:
        return f"合作产线 {m_plant.group(1).upper()}"
    return raw


# ============================================================================
# Canonical 60-Theme 4-Field Dictionary (canonical / short <=6 / risk / benefit)
# Zero legacy bottle-warmer hardcoding!
# ============================================================================

_CORE_THEMES_PATH = Path(__file__).resolve().parent.parent / "nlp" / "themes_60_core.json"


def load_core_themes() -> Dict[str, Dict[str, Any]]:
    raw = json.loads(_CORE_THEMES_PATH.read_text(encoding="utf-8"))
    items = raw["themes"] if isinstance(raw, dict) else raw
    out: Dict[str, Dict[str, Any]] = {}
    for t in items:
        item = dict(t)
        tid = str(item["theme_id"])
        # PRD v1.2 Item 4: enforce hardware-only P0 vs brand-compliance P1 in loaded metadata
        if tid in P0_HARDWARE_SAFETY_THEME_IDS:
            item["risk_level"] = "P0"
        elif tid in BRAND_COMPLIANCE_P1_THEME_IDS:
            item["risk_level"] = "P1"
            item["dept_owner"] = "Brand & Growth"
        out[tid] = item
    return out


# ≤ 6-character concise short names for KPI pills & narrow tags (PRD 6.2 & 7.3 Redline 3)
THEME_SHORT_NAMES: Dict[str, str] = {
    "THM-PQ-01": "电气过热安全",
    "THM-PQ-02": "物理尖锐隐患",
    "THM-PQ-03": "异味化学残留",
    "THM-PQ-04": "开箱即损",
    "THM-PQ-05": "核心功能故障",
    "THM-PQ-06": "耐用性与磨损",
    "THM-PQ-07": "续航与充电",
    "THM-PQ-08": "做工与外观",
    "THM-PQ-09": "材质与手感",
    "THM-PQ-10": "密封防漏",
    "THM-PQ-11": "噪音与震动",
    "THM-PQ-12": "批次品控",
    "THM-UD-01": "安装与设置",
    "THM-UD-02": "说明书指引",
    "THM-UD-03": "使用舒适度",
    "THM-UD-04": "交互与按键",
    "THM-UD-05": "App 与连接",
    "THM-UD-06": "尺寸与适配",
    "THM-UD-07": "清洁与维护",
    "THM-UD-08": "便携与收纳",
    "THM-UD-09": "外观设计",
    "THM-UD-10": "配件与扩展",
    "THM-VP-01": "整体性价比",
    "THM-VP-02": "价格与保价",
    "THM-VP-03": "促销与折扣",
    "THM-VP-04": "耗材与成本",
    "THM-VP-05": "订阅与收费",
    "THM-VP-06": "运费与税费",
    "THM-VP-07": "竞品比价",
    "THM-VP-08": "套装与规格",
    "THM-LP-01": "配送时效",
    "THM-LP-02": "丢件与未达",
    "THM-LP-03": "包装与破损",
    "THM-LP-04": "错发与混淆",
    "THM-LP-05": "少发漏配件",
    "THM-LP-06": "疑似二手",
    "THM-LP-07": "物流轨迹",
    "THM-LP-08": "开箱与礼盒",
    "THM-LP-09": "库存与断货",
    "THM-LP-10": "末端派送",
    "THM-CS-01": "客服响应",
    "THM-CS-02": "客服专业度",
    "THM-CS-03": "退货流程",
    "THM-CS-04": "退款处理",
    "THM-CS-05": "质保与保修",
    "THM-CS-06": "换货与补发",
    "THM-CS-07": "售前与选型",
    "THM-CS-08": "订单服务",
    "THM-CS-09": "技术支持",
    "THM-CS-10": "优质售后",
    "THM-ME-01": "图文一致性",
    "THM-ME-02": "外观色差",
    "THM-ME-03": "参数真实性",
    "THM-ME-04": "规格标注",
    "THM-ME-05": "场景说明",
    "THM-ME-06": "清单透明度",
    "THM-ME-07": "正品与信任",
    "THM-ME-08": "种草预期差",
    "THM-ME-09": "认证与合规",
    "THM-ME-10": "口碑与复购",
}

# Category-agnostic neutral canonical labels for all 60 themes (filter dropdowns & tables)
THEME_CANONICAL_LABELS: Dict[str, str] = {
    "THM-PQ-01": "电气与温控安全",
    "THM-PQ-02": "结构与物理安全",
    "THM-PQ-03": "材质气味与洁净度",
    "THM-PQ-04": "开箱开机表现",
    "THM-PQ-05": "核心功能表现",
    "THM-PQ-06": "耐用性与使用寿命",
    "THM-PQ-07": "电池续航与充电",
    "THM-PQ-08": "做工与外观品控",
    "THM-PQ-09": "材质与手感质感",
    "THM-PQ-10": "密封与防漏表现",
    "THM-PQ-11": "运行噪音与震动",
    "THM-PQ-12": "批次一致与品控",
    "THM-UD-01": "安装与初次设置",
    "THM-UD-02": "说明书与使用指引",
    "THM-UD-03": "人体工学与舒适度",
    "THM-UD-04": "交互控件与界面",
    "THM-UD-05": "App 与连接稳定性",
    "THM-UD-06": "尺寸与适配兼容性",
    "THM-UD-07": "清洁与日常维护",
    "THM-UD-08": "便携性与收纳设计",
    "THM-UD-09": "工业设计与外观审美",
    "THM-UD-10": "配件完整性与扩展",
    "THM-VP-01": "整体性价比",
    "THM-VP-02": "价格稳定与保价",
    "THM-VP-03": "促销优惠与折扣",
    "THM-VP-04": "耗材与后续成本",
    "THM-VP-05": "订阅与付费权益",
    "THM-VP-06": "运费关税与结算",
    "THM-VP-07": "竞品价格对比",
    "THM-VP-08": "套装组合与规格",
    "THM-LP-01": "配送时效表现",
    "THM-LP-02": "包裹送达可靠性",
    "THM-LP-03": "包装防护与运输",
    "THM-LP-04": "配货与规格准确度",
    "THM-LP-05": "发货件数与配件",
    "THM-LP-06": "原封品相与全新度",
    "THM-LP-07": "物流轨迹透明度",
    "THM-LP-08": "开箱与礼盒质感",
    "THM-LP-09": "库存与供货稳定",
    "THM-LP-10": "承运商派送服务",
    "THM-CS-01": "客服响应效率",
    "THM-CS-02": "客服态度与专业度",
    "THM-CS-03": "退货流程体验",
    "THM-CS-04": "退款时效与金额",
    "THM-CS-05": "质保与保修服务",
    "THM-CS-06": "换货与补发效率",
    "THM-CS-07": "售前咨询与选型",
    "THM-CS-08": "订单修改与取消",
    "THM-CS-09": "故障排查与技术支持",
    "THM-CS-10": "售后关怀与服务口碑",
    "THM-ME-01": "详情页图文一致性",
    "THM-ME-02": "主图视觉与实物颜色",
    "THM-ME-03": "参数与性能达标度",
    "THM-ME-04": "规格与尺寸标注",
    "THM-ME-05": "适用场景与限制说明",
    "THM-ME-06": "套装内容物清单",
    "THM-ME-07": "正品保障与品牌信任",
    "THM-ME-08": "社媒种草与实际体验",
    "THM-ME-09": "合规认证与宣称",
    "THM-ME-10": "超预期与口碑推荐",
}

THEME_BENEFIT_LABELS: Dict[str, str] = {
    "THM-PQ-01": "温控与用电安全表现",
    "THM-PQ-02": "结构与边角安全设计",
    "THM-PQ-03": "材质洁净与安全无味",
    "THM-PQ-04": "开箱即用与稳定开机",
    "THM-PQ-05": "核心功能稳定表现",
    "THM-PQ-06": "坚固耐用与长效品质",
    "THM-PQ-07": "电池续航与充电表现",
    "THM-PQ-08": "精细做工与外观品控",
    "THM-PQ-09": "优质材质与出色手感",
    "THM-PQ-10": "严密防漏与密封表现",
    "THM-PQ-11": "静音平稳运行表现",
    "THM-PQ-12": "稳定品控与批次一致",
    "THM-UD-01": "安装便捷与上手顺畅",
    "THM-UD-02": "清晰指引与说明书体验",
    "THM-UD-03": "人体工学与使用舒适度",
    "THM-UD-04": "交互控件与界面易用性",
    "THM-UD-05": "App与稳定连接体验",
    "THM-UD-06": "尺寸贴合与广泛兼容",
    "THM-UD-07": "易清洁与省心维护",
    "THM-UD-08": "便携性与收纳设计",
    "THM-UD-09": "工业设计与外观审美",
    "THM-UD-10": "丰富配件与扩展实用性",
    "THM-VP-01": "高性价比口碑认可",
    "THM-VP-02": "价格公道与定价透明",
    "THM-VP-03": "优惠活动与折扣体验",
    "THM-VP-04": "经济耐用与低耗材成本",
    "THM-VP-05": "透明付费与权益认可",
    "THM-VP-06": "包邮与透明结算体验",
    "THM-VP-07": "同级高质价比优势",
    "THM-VP-08": "套装组合与规格实用性",
    "THM-LP-01": "快速配送与准时送达",
    "THM-LP-02": "可靠履约与安全送达",
    "THM-LP-03": "稳固包装与运输防护",
    "THM-LP-04": "精准配货与规格准确",
    "THM-LP-05": "配件齐全与完整交付",
    "THM-LP-06": "全新原封与品相完好",
    "THM-LP-07": "物流轨迹清晰透明",
    "THM-LP-08": "开箱体验与礼盒包装质感",
    "THM-LP-09": "现货充足与供应稳定",
    "THM-LP-10": "贴心派送与履约体验",
    "THM-CS-01": "客服高效响应体验",
    "THM-CS-02": "专业友善的客服支持",
    "THM-CS-03": "省心顺畅的退换保障",
    "THM-CS-04": "快速透明的退款服务",
    "THM-CS-05": "可靠质保与售后承诺",
    "THM-CS-06": "高效换货与补发履约",
    "THM-CS-07": "贴心售前与选型指导",
    "THM-CS-08": "灵活便捷的订单服务",
    "THM-CS-09": "专业高效的技术支持",
    "THM-CS-10": "优质售后与主动关怀表扬",
    "THM-ME-01": "实物与描述高度一致",
    "THM-ME-02": "外观配色与实拍一致",
    "THM-ME-03": "性能参数扎实达标",
    "THM-ME-04": "规格尺码标注精准",
    "THM-ME-05": "场景说明清晰实用",
    "THM-ME-06": "清单清晰与所见即所得",
    "THM-ME-07": "正品保障与品牌信赖",
    "THM-ME-08": "口碑体验不负种草期待",
    "THM-ME-09": "权威认证与品质背书",
    "THM-ME-10": "超预期惊喜与口碑推荐",
}

_NEG_STEM_SANITIZE_RE = re.compile(
    r"(安全隐患|风险|异常|失效|故障|破损|渗漏|差评|瑕疵|缺陷|问题|不便|困难|不足|延迟|超期|缺失|不满|劣势|争议|不符|误导|虚标|夸大|不准|歧义|疑虑|落差|不佳)"
)


def theme_short_name(theme_id: str, fallback: str = "") -> str:
    mapped = THEME_SHORT_NAMES.get(str(theme_id))
    if mapped:
        return mapped
    base = THEME_CANONICAL_LABELS.get(str(theme_id)) or str(fallback or "未命名")
    return base[:6]


def theme_canonical_name(theme_id: str, fallback: str = "") -> str:
    mapped = THEME_CANONICAL_LABELS.get(str(theme_id))
    if mapped:
        return mapped
    cleaned = _NEG_STEM_SANITIZE_RE.sub("", str(fallback or "")).strip("与和及 ")
    return cleaned or str(fallback or "未命名主题")


def theme_benefit_name(theme_id: str, fallback: str = "") -> str:
    mapped = THEME_BENEFIT_LABELS.get(str(theme_id))
    if mapped:
        return mapped
    cleaned = _NEG_STEM_SANITIZE_RE.sub("", str(fallback or "")).strip("与和及 ")
    return f"{cleaned}优势表现" if cleaned else "体验优势亮点"


# Explicit negative/risk labels for neutral-phrased themes when displayed inside negative-rate rankings/tables
THEME_RISK_LABELS: Dict[str, str] = {
    "THM-VP-01": "性价比不及预期与价格偏高",
    "THM-VP-02": "售价偏高与定价敏感",
    "THM-VP-03": "优惠活动与折扣体验落差",
    "THM-VP-04": "耗材与后续使用成本偏高",
    "THM-VP-07": "竞品价格对比偏弱",
    "THM-UD-04": "交互控件与界面操作不便",
    "THM-UD-07": "日常清洁与维护繁琐",
    "THM-UD-08": "便携性与收纳设计不便",
    "THM-UD-09": "外观设计与质感争议",
    "THM-LP-01": "配送时效延迟与履约慢",
    "THM-LP-08": "开箱体验与包装质感不佳",
    "THM-CS-06": "换货与补发效率偏慢",
    "THM-CS-10": "售后关怀与服务体验落差",
    "THM-ME-10": "整体体验未达预期",
}


def theme_risk_name(theme_id: str, fallback: Optional[str] = None) -> str:
    """Return canonical negative/risk-oriented theme name for negative-rate tables & diagnostics."""
    mapped = THEME_RISK_LABELS.get(str(theme_id))
    if mapped:
        return mapped
    return str(fallback or theme_id)


def summarize_private_channel_voices(
    voices: Sequence[Mapping[str, Any]],
    labels: Sequence[Mapping[str, Any]],
    *,
    own_product_ids: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Single shared backend counter for own private after-sales voices (Actions & Reports 100% closed).

    Voice-level priority rule on countable labels (excludes rule-fallback labels):
    - Any voice with >= 1 countable negative label -> `negative`
    - Else if >= 1 countable positive label -> `positive`
    - Else if >= 1 countable label -> `neutral`
    - Else -> `unlabeled`
    """
    from collections import Counter

    own_set = {str(p) for p in own_product_ids} if own_product_ids is not None else None
    priv_voices = [
        v
        for v in voices
        if str(v.get("source_domain") or "review").lower() not in PUBLIC_SOURCE_DOMAINS
        and (own_set is None or str(v.get("product_id") or "") in own_set)
    ]
    priv_vids = {str(v["voice_id"]) for v in priv_voices}

    sents_by_vid: Dict[str, set] = {}
    for lb in labels:
        if int(lb.get("is_countable") or 0) != 1 or str(lb.get("label_method") or "") == "rule":
            continue
        vid = str(lb.get("voice_id") or "")
        if vid not in priv_vids:
            continue
        sents_by_vid.setdefault(vid, set()).add(str(lb.get("sentiment") or "neutral").lower())

    neg_n = pos_n = neu_n = unlab_n = 0
    for vid in priv_vids:
        sents = sents_by_vid.get(vid)
        if not sents:
            unlab_n += 1
        elif "negative" in sents:
            neg_n += 1
        elif "positive" in sents:
            pos_n += 1
        else:
            neu_n += 1

    labeled_n = neg_n + pos_n + neu_n
    total_n = len(priv_voices)
    neg_rate_pct = round((neg_n / labeled_n) * 100.0, 1) if labeled_n > 0 else None

    dom_counts: Counter = Counter(str(v.get("source_domain") or "service_ticket").lower() for v in priv_voices)
    channels_cn = "、".join(localize_domain(d) for d, _ in dom_counts.most_common()) or "私有售后渠道"
    other_n = neu_n + unlab_n
    rate_clause = f" / {neg_rate_pct:.1f}%" if neg_rate_pct is not None else ""
    note_cn = (
        f"本品{channels_cn}共 {total_n} 条（已打标 {labeled_n} 条，其中负面 {neg_n} 条{rate_clause}；"
        f"正面 {pos_n} 条；中性 {neu_n} 条；待归类 {unlab_n} 条），单独追踪改前与改后，不混入公开评论竞品对标曲线"
    )
    return {
        "samples": total_n,
        "total_records": total_n,
        "labeled_count": labeled_n,
        "unlabeled_count": unlab_n,
        "negative_count": neg_n,
        "positive_count": pos_n,
        "neutral_count": neu_n,
        "neutral_or_unlabeled_count": other_n,
        "negative_rate_pct": neg_rate_pct,
        "channels_label_cn": channels_cn,
        "note_cn": note_cn,
    }


# ============================================================================
# Unified Shared 3-State Polarity State Machine (PRD 3.2 #6 & 【待定-03】)
# ============================================================================

def classify_theme_polarity(
    pos_count: int,
    neg_count: int,
    neutral_count: int = 0,
    *,
    workspace_labeled_total: int = 200,
) -> Dict[str, Any]:
    """Single shared 3-state polarity classifier used by Overview, Brand KPI 1, Matrix, Tab 1/2, and Reports.

    Strict PRD v1.2/v1.3 rules (single source of truth):
    - `pure_advantage`: pos > neg AND effective_neg_conc <= 25% AND pos >= min_pos (5 normal / 3 small-sample)
    - `polarized`: NOT pure_advantage AND total >= 5 AND within_pos_rate >= 30% AND within_neg_rate >= 30%
    - `weakness`: neg > 0 and neg >= pos
    - `watch_positive`: pos > neg (not pure_advantage and not polarized, e.g. 25% < neg_conc < 30%)
    - `neutral`: insufficient or neutral-only
    """
    pos = max(0, int(pos_count))
    neg = max(0, int(neg_count))
    neu = max(0, int(neutral_count))
    total = pos + neg + neu
    polarized_base = pos + neg  # within-theme positive vs negative ratio base

    within_neg_rate = (neg / total) if total > 0 else 0.0
    within_pos_rate = (pos / total) if total > 0 else 0.0
    pos_neg_share_neg = (neg / polarized_base) if polarized_base > 0 else 0.0
    pos_neg_share_pos = (pos / polarized_base) if polarized_base > 0 else 0.0

    is_small_ws = int(workspace_labeled_total) < int(POLARITY_CONFIG["small_sample_workspace_threshold"])
    min_pos = (
        int(POLARITY_CONFIG["pure_selling_point_min_positive_small"])
        if is_small_ws
        else int(POLARITY_CONFIG["pure_selling_point_min_positive"])
    )
    max_neg = float(POLARITY_CONFIG["pure_selling_point_max_within_neg_rate"])
    pol_min_total = int(POLARITY_CONFIG["polarized_min_total"])
    pol_min_pos = float(POLARITY_CONFIG["polarized_min_pos_share"])
    pol_min_neg = float(POLARITY_CONFIG["polarized_min_neg_share"])

    neg_conc_denom_mode = str(POLARITY_CONFIG.get("within_neg_denominator_mode") or "polar_only")
    effective_neg_conc = pos_neg_share_neg if neg_conc_denom_mode == "polar_only" else within_neg_rate

    is_pure_advantage = bool(pos > neg and effective_neg_conc <= max_neg and pos >= min_pos)
    # Strict PRD rule: ONLY classify as `polarized` (两极分化) when BOTH pos_share >= 30% AND neg_share >= 30%
    # (never lower the polarized floor to 25%, so 21.3% / 28.6% themes are NEVER mis-tagged as polarized).
    is_polarized = bool(
        (not is_pure_advantage)
        and total >= pol_min_total
        and within_pos_rate >= pol_min_pos
        and within_neg_rate >= pol_min_neg
    )

    if is_pure_advantage:
        state = "pure_advantage"
        label_cn = "纯净正向"
    elif is_polarized:
        state = "polarized"
        label_cn = "两极分化"
    elif neg > 0 and neg >= pos:
        state = "weakness"
        label_cn = "显著短板"
    elif pos > 0:
        state = "watch_positive"
        label_cn = "正面占优 · 待稳固" if pos >= min_pos else "正向待积累"
    else:
        state = "neutral"
        label_cn = "中性观察"

    return {
        "state": state,
        "label_cn": label_cn,
        "is_pure_advantage": is_pure_advantage,
        "is_polarized": is_polarized,
        "within_neg_rate_pct": round(within_neg_rate * 100.0, 1),
        "within_pos_rate_pct": round(within_pos_rate * 100.0, 1),
        "pos_neg_within_neg_pct": round(pos_neg_share_neg * 100.0, 1),
        "effective_neg_conc_pct": round(effective_neg_conc * 100.0, 1),
    }


def classify_selling_point_advantage(
    polarity_state: str,
    delta_vs_comp_pos_pp: Optional[float],
    *,
    fallback_label_cn: str = "纯净正向",
) -> Dict[str, Any]:
    """Single source of truth separating polarity (`纯净正向`) from competitor differentiation (`差异化`).

    `差异化` is ONLY permitted when polarity is `pure_advantage` AND own public positive rate
    strictly exceeds competitor public positive median (`delta_vs_comp_pos_pp > 0`).
    """
    if polarity_state != "pure_advantage":
        return {"is_differentiated": False, "label_cn": fallback_label_cn}
    if delta_vs_comp_pos_pp is not None and float(delta_vs_comp_pos_pp) > 0.05:
        return {"is_differentiated": True, "label_cn": "纯净差异化优势"}
    if delta_vs_comp_pos_pp is not None:
        return {"is_differentiated": False, "label_cn": "纯净正向 · 未领先竞品"}
    return {"is_differentiated": False, "label_cn": "纯净正向"}


def compute_comparison_delta(
    own_pct: Optional[float],
    comp_median_pct: Optional[float],
    *,
    higher_is_better: bool = False,
    flat_threshold_pp: float = 0.05,
) -> Dict[str, Any]:
    """Single backend formula for `own - comp_median = delta_pp` and sign-free quality wording."""
    if own_pct is None or comp_median_pct is None:
        return {
            "delta_pp": None,
            "direction": "unknown",
            "quality": "neutral",
            "text_cn": None,
        }
    # Compute delta strictly from 1-decimal displayed values so own_1d - comp_1d == delta_pp with 0.0pp drift
    own_1d = round(float(own_pct), 1)
    comp_1d = round(float(comp_median_pct), 1)
    delta = round(own_1d - comp_1d, 1)
    if abs(delta) <= flat_threshold_pp:
        return {
            "delta_pp": 0.0,
            "direction": "flat",
            "quality": "neutral",
            "text_cn": "与竞品中位持平",
        }
    is_higher = delta > 0
    is_good = is_higher if higher_is_better else (not is_higher)
    dir_cn = "高于竞品" if is_higher else "低于竞品"
    qual_cn = "较好" if is_good else "较差"
    return {
        "delta_pp": delta,
        "direction": "higher" if is_higher else "lower",
        "quality": "good" if is_good else "bad",
        "text_cn": f"{dir_cn} {abs(delta):.1f}pp（{qual_cn}）",
    }


def compute_opportunity_score(
    *,
    own_pos_rate_pct: float,
    comp_neg_gap_pp: float,
    growth_21d_pp: float,
    positive_count: int,
) -> float:
    """PRD 6.4 #2 Opportunity Score with Bayesian shrinkage for <10 positive mentions."""
    w1 = OPPORTUNITY_SCORE_CONFIG["w_own_pos"]
    w2 = OPPORTUNITY_SCORE_CONFIG["w_comp_neg_gap"]
    w3 = OPPORTUNITY_SCORE_CONFIG["w_growth_21d"]
    prior = OPPORTUNITY_SCORE_CONFIG["bayesian_prior"]

    norm_pos = max(0.0, min(1.0, own_pos_rate_pct / 40.0))
    norm_gap = max(0.0, min(1.0, max(0.0, comp_neg_gap_pp) / 40.0))
    norm_growth = max(0.0, min(1.0, (growth_21d_pp + 10.0) / 30.0))
    raw = (w1 * norm_pos + w2 * norm_gap + w3 * norm_growth) * 100.0
    if positive_count < 10:
        raw *= positive_count / (positive_count + prior)
    return round(raw, 2)


def compute_v12_health_score(
    *,
    avg_rating: float,
    nps_estimate: float,
    core_negative_rate: float,
    p0_theme_count: int,
    return_rate: Optional[float] = None,
) -> Dict[str, Any]:
    """PRD 6.4 #1 Unified Product Health Score (0-100) with proportional no-return backfill & P0 cap."""
    cfg = HEALTH_SCORE_CONFIG
    has_return = return_rate is not None

    base_rep_w = float(cfg["base_reputation_weight"])
    neg_ctrl_w = float(cfg["negative_control_weight"])
    safety_w = float(cfg["safety_weight"])
    ret_w = float(cfg["return_weight"])

    if not has_return:
        # Proportionally redistribute 8 return points by 45:35
        scale = (base_rep_w + neg_ctrl_w + ret_w) / (base_rep_w + neg_ctrl_w)
        eff_rating_w = float(cfg["rating_weight"]) * scale
        eff_nps_w = float(cfg["nps_weight"]) * scale
        eff_neg_w = neg_ctrl_w * scale
        eff_ret_w = 0.0
        weight_note = (
            f"基础口碑 {eff_rating_w + eff_nps_w:.1f}% + 负面控制 {eff_neg_w:.1f}% + 安全保障 {safety_w:.0f}%（无退货数据已等比回补）"
        )
    else:
        eff_rating_w = float(cfg["rating_weight"])
        eff_nps_w = float(cfg["nps_weight"])
        eff_neg_w = neg_ctrl_w
        eff_ret_w = ret_w
        weight_note = (
            f"基础口碑 {base_rep_w:.0f}% + 负面控制 {neg_ctrl_w:.0f}% + 安全 {safety_w:.0f}% + 退货履约 {ret_w:.0f}%"
        )

    rating_norm = max(0.0, min(1.0, (float(avg_rating) - 1.0) / 4.0))
    nps_norm = max(0.0, min(1.0, (float(nps_estimate) + 100.0) / 200.0))
    s_rep = rating_norm * eff_rating_w + nps_norm * eff_nps_w

    neg_cap = float(cfg["core_negative_rate_cap"])
    s_neg = eff_neg_w * max(0.0, 1.0 - max(0.0, float(core_negative_rate)) / neg_cap)

    p0_cnt = max(0, int(p0_theme_count))
    s_safety = max(0.0, safety_w - min(safety_w, p0_cnt * float(cfg["p0_per_theme_deduction"])))

    if has_return:
        ret_cap = float(cfg["return_rate_cap"])
        s_ret = eff_ret_w * max(0.0, 1.0 - min(1.0, max(0.0, float(return_rate)) / ret_cap))
    else:
        s_ret = 0.0

    raw_score = max(0.0, min(100.0, s_rep + s_neg + s_safety + s_ret))
    capped = False
    if p0_cnt > 0 and raw_score > float(cfg["p0_open_score_cap"]):
        raw_score = float(cfg["p0_open_score_cap"])
        capped = True
    score = round(raw_score, 1)

    if p0_cnt > 0 or score < float(cfg["tier_watch_min"]):
        tier_cn = "高危"
        recommendation = "立刻修补"
    elif score < float(cfg["tier_healthy_min"]):
        tier_cn = "需关注"
        recommendation = "重点改良"
    else:
        tier_cn = "健康"
        recommendation = "保持优势"

    return {
        "health_score": score,
        "tier_cn": tier_cn,
        "recommendation_category": recommendation,
        "p0_capped": capped,
        "has_return_data": has_return,
        "weight_note_cn": weight_note,
        "components": {
            "base_reputation": round(s_rep, 1),
            "negative_control": round(s_neg, 1),
            "safety": round(s_safety, 1),
            "return_fulfillment": round(s_ret, 1) if has_return else None,
        },
    }


def classify_regular_risk_tier(
    *,
    is_safety: bool,
    neg_count: int,
    pos_count: int,
    overall_neg_rate_pct: float,
    comp_median_neg_rate_pct: Optional[float],
    delta_vs_comp_neg_pp: Optional[float],
    workspace_labeled_total: int = 200,
) -> str:
    """PRD 6.4 #6 Regular Theme Grading: P0 立刻阻断 / 高优修补 / 两极分化观察 / 持续观察 / 保持优势."""
    if is_safety and neg_count > 0:
        return "P0 立刻阻断"
    pol = classify_theme_polarity(pos_count, neg_count, workspace_labeled_total=workspace_labeled_total)
    if neg_count <= 0:
        return "保持优势"
    cfg = REGULAR_RISK_CONFIG
    cond_abs = overall_neg_rate_pct >= float(cfg["high_priority_min_neg_rate_pct"])
    cond_gap = delta_vs_comp_neg_pp is not None and delta_vs_comp_neg_pp >= float(cfg["high_priority_min_comp_gap_pp"])
    cond_ratio = (
        comp_median_neg_rate_pct is not None
        and comp_median_neg_rate_pct > 0
        and overall_neg_rate_pct >= comp_median_neg_rate_pct * float(cfg["high_priority_comp_ratio"])
        and neg_count >= int(cfg["high_priority_comp_ratio_min_count"])
    )
    if pol["is_polarized"] and not (cond_gap or cond_ratio or overall_neg_rate_pct >= 10.0):
        return "两极分化观察"
    if cond_abs or cond_gap or cond_ratio:
        return "高优修补"
    if pol["is_polarized"]:
        return "两极分化观察"
    return "持续观察"
