"""6 Core VOC Applications + Extended Scenarios 7a-7h (including 7h AI Search Visibility N10)."""

from __future__ import annotations

import math
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .sound_base import build_five_tuple, dual_sort_themes, wilson_ci


# ============================================================================
# App 1: New Product Opportunity (Two-stage Opp + N1 + N4/N6 ranker)
# ============================================================================

def compute_new_product_opportunity(
    candidates: Sequence[Mapping[str, Any]],
    *,
    param_version: str = "opp-v1.0",
    caliber: str = "model_human_countable_only",
) -> Dict[str, Any]:
    """App 1: Two-stage Opp formula, N1 expansion flag, and N4/N6 opportunity ranker."""
    ranked: List[Dict[str, Any]] = []
    for item in candidates:
        cand_id = str(item.get("opportunity_id") or item.get("theme_id") or item.get("name") or "opp")
        name = str(item.get("name") or cand_id)

        # Stage 1: Opp = demand_gap * dissatisfaction_rate
        if "demand_gap" in item:
            demand_gap = max(0.0, min(1.0, float(item["demand_gap"])))
        else:
            demand_idx = float(item.get("demand_index", 0.5))
            supply_sat = float(item.get("supply_satisfaction", 0.3))
            demand_gap = max(0.0, min(1.0, demand_idx - supply_sat))

        neg_cnt = float(item.get("dissatisfied_count", item.get("negative_count", 0)))
        total_cnt = float(item.get("total_count", item.get("sample_size", 0)))
        if "dissatisfaction_rate" in item and item["dissatisfaction_rate"] is not None:
            dissat_rate = max(0.0, min(1.0, float(item["dissatisfaction_rate"])))
            if total_cnt <= 0:
                total_cnt = 100.0
                neg_cnt = round(dissat_rate * total_cnt, 2)
        else:
            dissat_rate, _, _ = wilson_ci(neg_cnt, total_cnt)

        stage1_opp = round(demand_gap * dissat_rate, 6)

        # Stage 2: Composite score (0-100) incorporating competitor weakness, growth, feasibility
        comp_weakness = max(0.0, min(1.0, float(item.get("competitor_weakness", dissat_rate))))
        market_growth = max(0.0, min(1.0, float(item.get("market_growth", 0.5))))
        feasibility = max(0.0, min(1.0, float(item.get("feasibility", 0.7))))

        composite_raw = (
            0.45 * stage1_opp
            + 0.25 * comp_weakness
            + 0.15 * market_growth
            + 0.15 * feasibility
        )
        composite_score = round(min(100.0, max(0.0, composite_raw * 100.0)), 2)

        # N1 Expansion Flag: cross-site / adjacent category expansion signal
        n1_expansion_flag = bool(
            item.get("adjacent_category_signal")
            or item.get("cross_site_gap")
            or (demand_gap >= 0.30 and dissat_rate >= 0.25)
        )

        # N4/N6 tiering
        if composite_score >= 60.0:
            tier = "S"
        elif composite_score >= 45.0:
            tier = "A"
        elif composite_score >= 30.0:
            tier = "B"
        else:
            tier = "C"

        five_tuple = build_five_tuple(
            metric_name="opportunity_dissatisfaction_rate",
            numerator=neg_cnt,
            denominator=total_cnt,
            caliber=caliber,
            param_version=param_version,
            object_id=cand_id,
            time_window=str(item.get("time_window") or "90d"),
        )

        ranked.append(
            {
                "opportunity_id": cand_id,
                "name": name,
                "demand_gap": round(demand_gap, 6),
                "dissatisfaction_rate": round(dissat_rate, 6),
                "stage1_opp": stage1_opp,
                "composite_score": composite_score,
                "tier": tier,
                "n1_expansion_flag": n1_expansion_flag,
                "five_tuple": five_tuple,
            }
        )

    ranked.sort(key=lambda x: (-x["composite_score"], -x["stage1_opp"], x["opportunity_id"]))
    for idx, entry in enumerate(ranked, start=1):
        entry["rank"] = idx

    return {
        "param_version": param_version,
        "caliber": caliber,
        "opportunities": ranked,
        "n1_expansion_count": sum(1 for r in ranked if r["n1_expansion_flag"]),
    }


# ============================================================================
# App 2: Product Health (0-100 score, 4 recommendation categories, 1-star gap)
# ============================================================================

def compute_product_health(
    product_metrics: Mapping[str, Any],
    *,
    param_version: str = "health-v1.0",
    caliber: str = "verified_reviews_plus_returns",
) -> Dict[str, Any]:
    """App 2: Composite health score (0-100), 4 recommendation categories, 1-star gap impact."""
    product_id = str(product_metrics.get("product_id") or "prod_unknown")
    total_reviews = max(0, int(product_metrics.get("total_reviews", 0)))
    positive_reviews = max(0, int(product_metrics.get("positive_reviews", 0)))
    negative_reviews = max(0, int(product_metrics.get("negative_reviews", 0)))
    one_star_reviews = max(0, int(product_metrics.get("one_star_reviews", 0)))
    avg_rating = float(product_metrics.get("avg_rating", 4.0))
    return_rate = max(0.0, min(1.0, float(product_metrics.get("return_rate", 0.03))))
    p0_count = max(0, int(product_metrics.get("p0_alerts", 0)))
    p1_count = max(0, int(product_metrics.get("p1_alerts", 0)))

    neg_rate, neg_ci_low, neg_ci_high = wilson_ci(negative_reviews, total_reviews)
    pos_rate, _, _ = wilson_ci(positive_reviews, total_reviews)

    # Composite health score (0-100)
    rating_component = max(0.0, min(1.0, (avg_rating - 1.0) / 4.0)) * 45.0
    sentiment_component = max(0.0, min(1.0, 1.0 - neg_rate)) * 35.0
    return_component = max(0.0, min(1.0, 1.0 - min(return_rate * 4.0, 1.0))) * 20.0
    risk_penalty = min(35.0, p0_count * 20.0 + p1_count * 8.0)

    health_score = round(
        max(0.0, min(100.0, rating_component + sentiment_component + return_component - risk_penalty)),
        2,
    )

    if p0_count > 0 or health_score < 55.0:
        overall_category = "立刻修补"
    elif p1_count > 0 or health_score < 72.0:
        overall_category = "重点改良"
    elif health_score >= 82.0:
        overall_category = "保持优势"
    else:
        overall_category = "持续观察"

    # Per-theme 4-category recommendations
    theme_recommendations: List[Dict[str, Any]] = []
    for t in product_metrics.get("themes", []):
        t_neg = float(t.get("negative_count", 0))
        t_pos = float(t.get("positive_count", 0))
        t_tot = float(t.get("total_count", max(t_neg + t_pos, 1)))
        t_neg_rate = t_neg / t_tot if t_tot > 0 else 0.0
        t_pos_rate = t_pos / t_tot if t_tot > 0 else 0.0
        t_sev = str(t.get("risk_level") or "P2").upper()

        if t_sev == "P0" or t_neg_rate >= 0.35:
            cat = "立刻修补"
        elif t_sev == "P1" or t_neg_rate >= 0.18:
            cat = "重点改良"
        elif t_pos_rate >= 0.70 and t_neg_rate <= 0.10:
            cat = "保持优势"
        else:
            cat = "持续观察"

        theme_recommendations.append(
            {
                "theme_id": str(t.get("theme_id") or "unknown"),
                "name": str(t.get("name") or t.get("theme_id") or "unknown"),
                "negative_rate": round(t_neg_rate, 6),
                "positive_rate": round(t_pos_rate, 6),
                "recommendation": cat,
            }
        )

    # 1-star gap impact estimator: lifting 50% of 1-star reviews from 1★ to 4★
    one_star_share = round(one_star_reviews / total_reviews, 6) if total_reviews > 0 else 0.0
    recoverable_one_star = one_star_reviews * 0.5
    estimated_star_lift = (
        round((recoverable_one_star * 3.0) / total_reviews, 4) if total_reviews > 0 else 0.0
    )
    projected_rating = round(min(5.0, avg_rating + estimated_star_lift), 4)

    five_tuple = build_five_tuple(
        metric_name="product_negative_rate",
        numerator=negative_reviews,
        denominator=total_reviews,
        caliber=caliber,
        param_version=param_version,
        object_id=product_id,
        time_window=str(product_metrics.get("time_window") or "30d"),
    )

    return {
        "product_id": product_id,
        "health_score": health_score,
        "recommendation_category": overall_category,
        "negative_rate": neg_rate,
        "negative_rate_ci": [neg_ci_low, neg_ci_high],
        "positive_rate": pos_rate,
        "one_star_gap_impact": {
            "one_star_reviews": one_star_reviews,
            "one_star_share": one_star_share,
            "current_rating": round(avg_rating, 4),
            "estimated_star_lift": estimated_star_lift,
            "projected_rating": projected_rating,
        },
        "theme_recommendations": theme_recommendations,
        "five_tuple": five_tuple,
    }


# ============================================================================
# App 3: Logistics 71-Code Mutual Exclusion Classifier + Batch Attribution RR
# ============================================================================

def _build_71_logistics_codes() -> List[Dict[str, Any]]:
    """Build the 71 mutually exclusive logistics taxonomy codes (L01..L71)."""
    groups: List[Tuple[str, List[Tuple[str, Tuple[str, ...]]]]] = [
        (
            "damage_packaging",
            [
                ("crushed_outer_box", ("crushed", "box crushed", "压扁", "外箱破损")),
                ("water_damaged", ("wet", "water damage", "soaked", "受潮", "进水")),
                ("broken_item_in_transit", ("broken in transit", "shattered", "运输摔坏", "碎了")),
                ("torn_seal_tampered", ("tampered", "seal broken", "拆封", "封条破损")),
                ("missing_cushioning", ("no bubble wrap", "no padding", "无缓冲", "缺少泡沫")),
                ("leaked_liquid", ("leaked", "spilled", "漏液", "洒漏")),
                ("scratched_surface", ("scratched in shipping", "刮花", "磨花")),
                ("bent_deformed", ("bent", "deformed", "弯曲", "变形")),
                ("punctured_carton", ("punctured", "hole in box", "破洞", "刺穿")),
                ("wrong_box_oversized", ("oversized box", "箱子过大")),
            ],
        ),
        (
            "lost_misdelivered",
            [
                ("lost_in_transit", ("lost in transit", "package lost", "丢件", "遗失")),
                ("delivered_wrong_address", ("wrong address", "neighbor", "错投", "送错地址")),
                ("marked_delivered_not_received", ("marked delivered", "not received", "显示签收未收到")),
                ("porch_theft_unattended", ("stolen", "porch", "门口被盗", "未经同意放门口")),
                ("missing_parts_in_parcel", ("missing item", "empty box", "少件", "空包")),
                ("wrong_sku_shipped", ("wrong item", "wrong color", "发错货", "错发")),
                ("duplicate_shipment", ("sent twice", "duplicate parcel", "重复发货")),
                ("partial_split_lost", ("split shipment", "分包漏发")),
                ("carrier_abandoned", ("abandoned", "弃件")),
                ("pod_signature_dispute", ("forged signature", "伪造签收")),
            ],
        ),
        (
            "carrier_delay",
            [
                ("late_delivery_sla", ("late", "delayed", "overdue", "延迟", "晚到", "超时")),
                ("stuck_no_tracking_update", ("stuck", "no tracking", "物流停滞", "无更新")),
                ("missed_delivery_window", ("missed window", "错过预约")),
                ("weather_delay", ("weather delay", "storm", "天气延误")),
                ("peak_season_congestion", ("peak congestion", "旺季爆仓")),
                ("linehaul_flight_delay", ("flight delay", "海运延误", "航班延误")),
                ("port_congestion", ("port congestion", "港口拥堵")),
                ("sorting_center_backlog", ("sorting backlog", "分拨积压")),
                ("misrouted_hub", ("misrouted", "错分网点")),
                ("carrier_pickup_delay", ("pickup delay", "揽收延迟")),
            ],
        ),
        (
            "customs_compliance",
            [
                ("customs_hold", ("customs hold", "海关扣留", "清关滞留")),
                ("unexpected_duty_tax", ("customs duty", "import tax", "关税", "税费")),
                ("missing_invoice_docs", ("commercial invoice", "缺少清关文件")),
                ("hs_code_dispute", ("hs code", "税号争议")),
                ("restricted_item_seized", ("seized", "海关没收")),
                ("battery_hazmat_hold", ("hazmat", "battery hold", "电池查验")),
                ("ce_fcc_compliance_hold", ("compliance hold", "认证查验")),
                ("broker_clearance_delay", ("broker delay", "报关行延误")),
                ("vat_eori_issue", ("vat", "eori", "税号异常")),
                ("quarantine_inspection", ("quarantine", "检疫")),
            ],
        ),
        (
            "warehouse_fba",
            [
                ("fba_receiving_discrepancy", ("fba discrepancy", "入仓差异")),
                ("fba_label_mismatch", ("fnsku", "barcode mismatch", "贴标错误")),
                ("warehouse_pick_error", ("pick error", "拣货错误")),
                ("warehouse_pack_error", ("pack error", "打包错误")),
                ("inventory_stockout_delay", ("out of stock", "缺货延迟")),
                ("aging_stock_shipped", ("expired stock", "临期库存")),
                ("returned_unit_resold_as_new", ("used item", "resold return", "退货翻新当新品")),
                ("warehouse_transfer_delay", ("fc transfer", "调拨延迟")),
                ("pallet_damage_inbound", ("pallet damage", "托盘损坏")),
                ("prep_service_omitted", ("prep omitted", "漏做预处理")),
            ],
        ),
        (
            "last_mile_delivery",
            [
                ("no_delivery_attempt", ("never attempted", "未派送")),
                ("rude_courier", ("rude driver", "态度恶劣")),
                ("refused_upstairs_delivery", ("upstairs", "不上楼")),
                ("locker_pickup_failed", ("locker", "自提柜异常")),
                ("access_code_ignored", ("gate code", "门禁未联系")),
                ("no_call_before_delivery", ("did not call", "派前未电联")),
                ("rain_exposed_dropoff", ("left in rain", "雨天露天放置")),
                ("address_not_found_excuse", ("address not found", "地址不详")),
                ("redelivery_failed", ("redelivery", "二次派送失败")),
                ("business_hours_mismatch", ("business hours", "营业时间不符")),
            ],
        ),
        (
            "returns_reverse_logistics",
            [
                ("return_label_unavailable", ("return label", "退货面单失败")),
                ("return_pickup_missed", ("return pickup", "上门取件爽约")),
                ("return_lost_in_transit", ("return lost", "退件丢失")),
                ("return_refund_delayed", ("refund delayed", "退货退款慢")),
                ("return_restocking_dispute", ("restocking fee", "退货折旧费")),
                ("return_address_overseas", ("overseas return", "跨境退货难")),
                ("return_dropoff_rejected", ("dropoff rejected", "网点拒收退件")),
                ("return_inspection_mismatch", ("inspection mismatch", "退货质检争议")),
                ("exchange_shipment_delayed", ("exchange delay", "换货发货慢")),
                ("rma_code_missing", ("rma", "缺少退货码")),
                ("other_logistics_issue", ("logistics", "shipping", "delivery", "物流", "快递")),
            ],
        ),
    ]

    codes: List[Dict[str, Any]] = []
    idx = 1
    for group_name, items in groups:
        for slug, keywords in items:
            codes.append(
                {
                    "code": f"L{idx:02d}",
                    "group": group_name,
                    "slug": slug,
                    "keywords": keywords,
                }
            )
            idx += 1
    return codes


LOGISTICS_71_CODES: List[Dict[str, Any]] = _build_71_logistics_codes()
_CODE_BY_ID: Dict[str, Dict[str, Any]] = {c["code"]: c for c in LOGISTICS_71_CODES}


def classify_logistics_code(record: Mapping[str, Any]) -> str:
    """Mutually exclusive 71-code logistics classifier (exactly 1 code per record)."""
    explicit = str(record.get("logistics_code") or "").upper().strip()
    if explicit in _CODE_BY_ID:
        return explicit

    text = " ".join(
        str(record.get(k) or "")
        for k in ("content_redacted", "text", "reason", "issue_type")
    ).lower()
    for entry in LOGISTICS_71_CODES:
        for kw in entry["keywords"]:
            if kw.lower() in text:
                return entry["code"]
    return "L71"


def compute_logistics_and_batch_rr(
    records: Sequence[Mapping[str, Any]],
    *,
    param_version: str = "logistics-rr-v1.0",
    caliber: str = "mutually_exclusive_71_codes",
) -> Dict[str, Any]:
    """App 3: 71-code mutually exclusive logistics distribution + Batch Attribution Relative Risk."""
    code_counts: Counter = Counter()
    batch_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"defect": 0, "ok": 0})
    classified_records: List[Dict[str, Any]] = []

    for rec in records:
        code = classify_logistics_code(rec)
        code_counts[code] += 1
        batch_id = str(rec.get("batch_id") or "default_batch")
        is_defect = bool(rec.get("is_defect", rec.get("has_issue", True)))
        if is_defect:
            batch_stats[batch_id]["defect"] += 1
        else:
            batch_stats[batch_id]["ok"] += 1
        classified_records.append(
            {
                "record_id": rec.get("record_id") or rec.get("voice_id"),
                "batch_id": batch_id,
                "logistics_code": code,
                "group": _CODE_BY_ID[code]["group"],
                "is_defect": is_defect,
            }
        )

    total_defects = sum(s["defect"] for s in batch_stats.values())
    total_ok = sum(s["ok"] for s in batch_stats.values())

    batch_rr: List[Dict[str, Any]] = []
    for batch_id, stats in sorted(batch_stats.items()):
        a = float(stats["defect"])
        b = float(stats["ok"])
        c = float(total_defects - stats["defect"])
        d = float(total_ok - stats["ok"])

        # Haldane-Anscombe 0.5 correction when any cell is zero
        if min(a, b, c, d) <= 0:
            a_c, b_c, c_c, d_c = a + 0.5, b + 0.5, c + 0.5, d + 0.5
        else:
            a_c, b_c, c_c, d_c = a, b, c, d

        p_batch = a_c / (a_c + b_c)
        p_other = c_c / (c_c + d_c)
        rr = p_batch / p_other if p_other > 0 else 1.0
        se_log_rr = math.sqrt(
            max(0.0, (1.0 / a_c) - (1.0 / (a_c + b_c)) + (1.0 / c_c) - (1.0 / (c_c + d_c)))
        )
        ci_low = math.exp(math.log(max(rr, 1e-12)) - 1.96 * se_log_rr)
        ci_high = math.exp(math.log(max(rr, 1e-12)) + 1.96 * se_log_rr)
        is_significant = (ci_low > 1.0) or (ci_high < 1.0)

        batch_rr.append(
            {
                "batch_id": batch_id,
                "defect_count": int(a),
                "non_defect_count": int(b),
                "defect_rate": round(a / (a + b), 6) if (a + b) > 0 else 0.0,
                "relative_risk": round(rr, 4),
                "ci_low": round(ci_low, 4),
                "ci_high": round(ci_high, 4),
                "is_significant": is_significant,
                "is_elevated_risk": bool(ci_low > 1.0 and rr >= 1.5),
            }
        )

    batch_rr.sort(key=lambda x: (-x["relative_risk"], x["batch_id"]))

    return {
        "taxonomy_size": len(LOGISTICS_71_CODES),
        "total_records": len(records),
        "mutually_exclusive_sum": sum(code_counts.values()),
        "code_distribution": [
            {
                "code": code,
                "group": _CODE_BY_ID[code]["group"],
                "slug": _CODE_BY_ID[code]["slug"],
                "count": cnt,
            }
            for code, cnt in code_counts.most_common()
        ],
        "batch_attribution": batch_rr,
        "param_version": param_version,
        "caliber": caliber,
    }


# ============================================================================
# App 4: Marketing Matrix (Country x Selling-Point + Listing Gap & Over-Promise)
# ============================================================================

def compute_marketing_matrix(
    listing_claims: Sequence[Mapping[str, Any]],
    review_signals: Sequence[Mapping[str, Any]],
    *,
    param_version: str = "mkt-v1.0",
) -> Dict[str, Any]:
    """App 4: Country-by-selling-point matrix, listing gap & over-promise detector."""
    listing_map: Dict[Tuple[str, str], float] = {}
    for lc in listing_claims:
        country = str(lc.get("country_code") or "US").upper()
        sp = str(lc.get("selling_point") or "unknown")
        prom = float(lc.get("listing_prominence", 1.0 if lc.get("in_listing", True) else 0.0))
        listing_map[(country, sp)] = max(listing_map.get((country, sp), 0.0), prom)

    matrix: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(dict)
    listing_gaps: List[Dict[str, Any]] = []
    over_promises: List[Dict[str, Any]] = []

    for sig in review_signals:
        country = str(sig.get("country_code") or "US").upper()
        sp = str(sig.get("selling_point") or "unknown")
        mentions = max(0, int(sig.get("mentions", 0)))
        pos = max(0, int(sig.get("positive_mentions", 0)))
        neg = max(0, int(sig.get("negative_mentions", 0)))
        total_country_reviews = max(mentions, int(sig.get("total_reviews", max(mentions, 1))))

        mention_rate, _, _ = wilson_ci(mentions, total_country_reviews)
        pos_rate, pos_ci_low, pos_ci_high = wilson_ci(pos, mentions)
        neg_rate, neg_ci_low, neg_ci_high = wilson_ci(neg, mentions)
        prominence = listing_map.get((country, sp), 0.0)

        is_listing_gap = mention_rate >= 0.10 and pos_rate >= 0.65 and prominence < 0.30
        is_over_promise = prominence >= 0.50 and neg_rate >= 0.25

        cell = {
            "country_code": country,
            "selling_point": sp,
            "mentions": mentions,
            "mention_rate": mention_rate,
            "positive_rate": pos_rate,
            "positive_ci": [pos_ci_low, pos_ci_high],
            "negative_rate": neg_rate,
            "negative_ci": [neg_ci_low, neg_ci_high],
            "listing_prominence": round(prominence, 4),
            "is_listing_gap": is_listing_gap,
            "is_over_promise": is_over_promise,
        }
        matrix[country][sp] = cell
        if is_listing_gap:
            listing_gaps.append(cell)
        if is_over_promise:
            over_promises.append(cell)

    return {
        "param_version": param_version,
        "matrix": dict(matrix),
        "listing_gaps": listing_gaps,
        "over_promises": over_promises,
    }


# ============================================================================
# App 5: Calibrated NPS (3-method vote, z-test, theme waterfall, CR-03 disclaimer)
# ============================================================================

NPS_MANDATORY_DISCLAIMER = (
    "口径声明：本 NPS 为基于含星级公开评论的估算值（公式：5★ 推荐者占比 − 1–3★ 贬损者占比，未接入售后调研问卷锚点），"
    "非全量标准问卷实测值，仅供趋势对标与改进优先级参考。"
)

NPS_SURVEY_CALIBRATED_DISCLAIMER = (
    "口径声明：本 NPS 为基于公开星级代理、情感模型与已接入售后调研锚点加权校准的估算值，"
    "非全量标准问卷实测值，仅供趋势对标与改进优先级参考。"
)


def compute_calibrated_nps(
    star_counts: Mapping[Any, int],
    sentiment_counts: Mapping[str, int],
    survey_anchor: Optional[Mapping[str, int]] = None,
    *,
    prev_nps: Optional[float] = None,
    prev_n: Optional[int] = None,
    theme_contributions: Optional[Sequence[Mapping[str, Any]]] = None,
    object_id: str = "brand_overall",
    time_window: str = "30d",
    param_version: str = "nps-v1.0",
    caliber: str = "3_method_calibrated_nps_estimate",
) -> Dict[str, Any]:
    """App 5: 3-method NPS vote, calibration, two-period z-test, theme waterfall, CR-03 disclaimer."""
    # Method 1: Star-proxy NPS (5★ promoter, 4★ passive, 1-3★ detractor)
    s5 = float(star_counts.get(5, star_counts.get("5", 0)))
    s4 = float(star_counts.get(4, star_counts.get("4", 0)))
    s3 = float(star_counts.get(3, star_counts.get("3", 0)))
    s2 = float(star_counts.get(2, star_counts.get("2", 0)))
    s1 = float(star_counts.get(1, star_counts.get("1", 0)))
    star_total = s5 + s4 + s3 + s2 + s1
    star_nps = ((s5 - (s1 + s2 + s3)) / star_total * 100.0) if star_total > 0 else 0.0

    # Method 2: Sentiment-proxy NPS
    pos = float(sentiment_counts.get("positive", 0))
    neu = float(sentiment_counts.get("neutral", 0))
    neg = float(sentiment_counts.get("negative", 0))
    sent_total = pos + neu + neg
    sent_nps = ((pos - neg) / sent_total * 100.0) if sent_total > 0 else 0.0

    # Method 3: Survey anchor NPS (optional)
    survey_nps: Optional[float] = None
    survey_total = 0.0
    if survey_anchor:
        sp = float(survey_anchor.get("promoters", 0))
        sd = float(survey_anchor.get("detractors", 0))
        spass = float(survey_anchor.get("passives", 0))
        survey_total = float(survey_anchor.get("total", sp + sd + spass))
        if survey_total > 0:
            survey_nps = (sp - sd) / survey_total * 100.0

    if survey_nps is not None:
        weights = {"star_proxy": 0.35, "sentiment_proxy": 0.25, "survey_anchor": 0.40}
        calibrated_nps = (
            weights["star_proxy"] * star_nps
            + weights["sentiment_proxy"] * sent_nps
            + weights["survey_anchor"] * survey_nps
        )
        method_values = [star_nps, sent_nps, survey_nps]
        formula_cn = "星级代理 35% + 情感代理 25% + 调研锚点 40%"
    elif star_total > 0:
        # Transparent single arithmetic formula when no survey anchor is connected:
        # 5★ promoter % minus (1-3★) detractor %, matching mental arithmetic 100% across all pages.
        weights = {"star_proxy": 1.0, "sentiment_proxy": 0.0, "survey_anchor": 0.0}
        calibrated_nps = star_nps
        method_values = [star_nps]
        formula_cn = "5★ 推荐者占比 - (1~3★) 贬损者占比"
    else:
        weights = {"star_proxy": 0.0, "sentiment_proxy": 1.0, "survey_anchor": 0.0}
        calibrated_nps = sent_nps
        method_values = [sent_nps]
        formula_cn = "正面情感占比 - 负面情感占比"

    calibrated_nps = round(calibrated_nps, 1)
    effective_n = max(1.0, star_total if star_total > 0 else sent_total)

    # Approximate standard error of NPS in [-100, 100] (conservative upper bound var <= 100^2)
    p_prom = (s5 / star_total) if star_total > 0 else (pos / sent_total if sent_total > 0 else 0.5)
    p_det = ((s1 + s2 + s3) / star_total) if star_total > 0 else (neg / sent_total if sent_total > 0 else 0.2)
    nps_var = max(1e-6, (p_prom + p_det - (p_prom - p_det) ** 2)) * (100.0 ** 2)
    se = math.sqrt(nps_var / effective_n)
    ci_low = round(max(-100.0, calibrated_nps - 1.96 * se), 2)
    ci_high = round(min(100.0, calibrated_nps + 1.96 * se), 2)

    # Two-period z-test significance
    period_comparison: Optional[Dict[str, Any]] = None
    if prev_nps is not None and prev_n is not None and prev_n > 0:
        delta = round(calibrated_nps - float(prev_nps), 2)
        se_prev = math.sqrt(nps_var / float(prev_n))
        se_diff = math.sqrt(se * se + se_prev * se_prev)
        z_stat = delta / se_diff if se_diff > 0 else 0.0
        p_val = math.erfc(abs(z_stat) / math.sqrt(2.0))
        period_comparison = {
            "prev_nps": round(float(prev_nps), 2),
            "current_nps": calibrated_nps,
            "delta": delta,
            "z_score": round(z_stat, 4),
            "p_value": round(p_val, 6),
            "is_significant": bool(p_val < 0.05),
        }

    # Theme waterfall contribution
    waterfall: List[Dict[str, Any]] = []
    if theme_contributions:
        for tc in theme_contributions:
            t_pos = float(tc.get("positive_count", 0))
            t_neg = float(tc.get("negative_count", 0))
            contrib = round(((t_pos - t_neg) / effective_n) * 100.0, 2)
            waterfall.append(
                {
                    "theme_id": str(tc.get("theme_id") or "unknown"),
                    "name": str(tc.get("name") or tc.get("theme_id") or "unknown"),
                    "positive_count": int(t_pos),
                    "negative_count": int(t_neg),
                    "nps_impact_points": contrib,
                }
            )
        waterfall.sort(key=lambda x: x["nps_impact_points"])

    five_tuple = build_five_tuple(
        metric_name="calibrated_nps",
        numerator=round(s5 - (s1 + s2 + s3), 2) if star_total > 0 else round(pos - neg, 2),
        denominator=effective_n,
        caliber=caliber,
        param_version=param_version,
        object_id=object_id,
        time_window=time_window,
        value_override=calibrated_nps,
        ci_override=(ci_low, ci_high),
    )

    promoters_int = int(round(s5)) if star_total > 0 else int(round(pos))
    passives_int = int(round(s4)) if star_total > 0 else int(round(neu))
    detractors_int = int(round(s1 + s2 + s3)) if star_total > 0 else int(round(neg))
    net_promoters_int = promoters_int - detractors_int
    disclaimer_cn = NPS_SURVEY_CALIBRATED_DISCLAIMER if survey_nps is not None else NPS_MANDATORY_DISCLAIMER

    return {
        "calibrated_nps": calibrated_nps,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "methods": {
            "star_proxy": round(star_nps, 2),
            "sentiment_proxy": round(sent_nps, 2),
            "survey_anchor": round(survey_nps, 2) if survey_nps is not None else None,
        },
        "weights": weights,
        "formula_cn": formula_cn,
        "method_spread": round(max(method_values) - min(method_values), 2),
        "effective_n": int(effective_n),
        "promoters_count": promoters_int,
        "passives_count": passives_int,
        "detractors_count": detractors_int,
        "net_promoters": net_promoters_int,
        "period_comparison": period_comparison,
        "theme_waterfall": waterfall,
        "estimate_disclaimer": disclaimer_cn,
        "five_tuple": five_tuple,
    }


# ============================================================================
# App 6: Risk Alerts (P0 safety, P1 3-condition / EWMA, P2/P3, 72h dedup)
# ============================================================================

_P0_SAFETY_RE = re.compile(
    r"\b(burn|burned|burning|fire|smoke|smoking|explode|exploded|explosion|"
    r"shock|electric\s+shock|electrocut|choke|choking|injury|injured|bleed|bleeding|"
    r"toxic|poison|poisoned|overheat\s+burn)\b|"
    r"(起火|燃烧|自燃|冒烟|爆炸|触电|电击|窒息|割伤|烫伤|受伤|流血|中毒)",
    re.IGNORECASE,
)


def _parse_iso(ts: Any) -> datetime:
    if isinstance(ts, datetime):
        return ts.astimezone(timezone.utc) if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
    if isinstance(ts, str) and ts.strip():
        cleaned = ts.strip()
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        if " " in cleaned and "T" not in cleaned:
            cleaned = cleaned.replace(" ", "T", 1)
        try:
            dt = datetime.fromisoformat(cleaned)
            return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def _ewma_surge(series: Sequence[float], alpha: float = 0.3, sigma: float = 2.5) -> Tuple[bool, float, float]:
    if len(series) < 4:
        return False, 0.0, 0.0
    baseline = [float(x) for x in series[:-1]]
    mean_b = statistics.mean(baseline)
    std_b = statistics.pstdev(baseline)
    ewma = mean_b
    for val in series:
        ewma = alpha * float(val) + (1.0 - alpha) * ewma
    ucl = mean_b + sigma * max(std_b, 1e-6) * math.sqrt(alpha / (2.0 - alpha))
    return bool(ewma > ucl and float(series[-1]) > mean_b), round(ewma, 6), round(ucl, 6)


def evaluate_risk_alerts(
    events: Sequence[Mapping[str, Any]],
    *,
    existing_alerts: Optional[Sequence[Mapping[str, Any]]] = None,
    dedup_window_hours: float = 72.0,
    ewma_alpha: float = 0.3,
    ewma_sigma: float = 2.5,
) -> Dict[str, Any]:
    """App 6: P0 single-item safety trigger, P1 3-condition/EWMA surge, P2/P3, 72h dedup/merge."""
    raw_alerts: List[Dict[str, Any]] = []

    for ev in events:
        product_id = str(ev.get("product_id") or "prod_unknown")
        theme_id = str(ev.get("theme_id") or "safety_or_quality")
        ts = _parse_iso(ev.get("occurred_at") or ev.get("timestamp"))
        text = str(ev.get("content_redacted") or ev.get("text") or "")

        # 1. P0 single-item safety immediate trigger
        safety_match = _P0_SAFETY_RE.search(text)
        if safety_match or bool(ev.get("is_safety_incident")):
            raw_alerts.append(
                {
                    "severity": "P0",
                    "trigger_type": "P0_SINGLE_ITEM_SAFETY",
                    "product_id": product_id,
                    "theme_id": theme_id,
                    "matched_keyword": safety_match.group(0) if safety_match else "explicit_safety_flag",
                    "voice_id": ev.get("voice_id"),
                    "occurred_at": ts.isoformat(),
                    "sla_hours": 2,
                    "merged_count": 1,
                }
            )
            continue

        # 2. P1 3-condition / EWMA surge detector
        count = int(ev.get("count", ev.get("volume", 1)))
        rate = float(ev.get("rate", 0.0))
        baseline_rate = float(ev.get("baseline_rate", 0.0))
        intensity = float(ev.get("intensity", 1.0))
        series = ev.get("series")

        three_cond = (
            count >= 5
            and (rate >= max(baseline_rate * 2.0, baseline_rate + 0.10))
            and intensity >= 4.0
        )
        ewma_triggered = False
        ewma_val, ucl_val = 0.0, 0.0
        if isinstance(series, Sequence) and not isinstance(series, (str, bytes)):
            ewma_triggered, ewma_val, ucl_val = _ewma_surge(
                series, alpha=ewma_alpha, sigma=ewma_sigma
            )

        if three_cond or ewma_triggered:
            raw_alerts.append(
                {
                    "severity": "P1",
                    "trigger_type": "P1_EWMA_SURGE" if ewma_triggered else "P1_THREE_CONDITION",
                    "product_id": product_id,
                    "theme_id": theme_id,
                    "count": count,
                    "rate": round(rate, 6),
                    "ewma": ewma_val,
                    "ucl": ucl_val,
                    "occurred_at": ts.isoformat(),
                    "sla_hours": 24,
                    "merged_count": 1,
                }
            )
            continue

        # 3. P2 / P3 routine alerts
        if count >= 3 and (rate >= baseline_rate + 0.05 or intensity >= 3.0):
            raw_alerts.append(
                {
                    "severity": "P2",
                    "trigger_type": "P2_MODERATE_RISE",
                    "product_id": product_id,
                    "theme_id": theme_id,
                    "count": count,
                    "rate": round(rate, 6),
                    "occurred_at": ts.isoformat(),
                    "sla_hours": 72,
                    "merged_count": 1,
                }
            )
        elif count >= 2 and rate > baseline_rate:
            raw_alerts.append(
                {
                    "severity": "P3",
                    "trigger_type": "P3_WATCHLIST",
                    "product_id": product_id,
                    "theme_id": theme_id,
                    "count": count,
                    "rate": round(rate, 6),
                    "occurred_at": ts.isoformat(),
                    "sla_hours": 168,
                    "merged_count": 1,
                }
            )

    # 72-hour deduplication / merge
    merged: List[Dict[str, Any]] = []
    if existing_alerts:
        for ea in existing_alerts:
            item = dict(ea)
            item.setdefault("merged_count", 1)
            item.setdefault("first_seen_at", item.get("occurred_at"))
            item.setdefault("last_seen_at", item.get("occurred_at"))
            merged.append(item)

    dedup_delta = timedelta(hours=float(dedup_window_hours))
    merged_events_count = 0

    for alert in sorted(raw_alerts, key=lambda a: a["occurred_at"]):
        alert_ts = _parse_iso(alert["occurred_at"])
        found_target: Optional[Dict[str, Any]] = None
        for existing in merged:
            if (
                existing.get("product_id") == alert["product_id"]
                and existing.get("theme_id") == alert["theme_id"]
                and existing.get("severity") == alert["severity"]
            ):
                ex_ts = _parse_iso(existing.get("last_seen_at") or existing.get("occurred_at"))
                if abs(alert_ts - ex_ts) <= dedup_delta:
                    found_target = existing
                    break

        if found_target is not None:
            found_target["merged_count"] = int(found_target.get("merged_count", 1)) + 1
            ex_first = _parse_iso(found_target.get("first_seen_at") or found_target.get("occurred_at"))
            ex_last = _parse_iso(found_target.get("last_seen_at") or found_target.get("occurred_at"))
            found_target["first_seen_at"] = min(ex_first, alert_ts).isoformat()
            found_target["last_seen_at"] = max(ex_last, alert_ts).isoformat()
            merged_events_count += 1
        else:
            new_alert = dict(alert)
            new_alert["first_seen_at"] = alert["occurred_at"]
            new_alert["last_seen_at"] = alert["occurred_at"]
            merged.append(new_alert)

    severity_rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    merged.sort(key=lambda a: (severity_rank.get(str(a["severity"]), 9), a["first_seen_at"]))

    return {
        "alerts": merged,
        "counts_by_severity": {
            sev: sum(1 for a in merged if a["severity"] == sev)
            for sev in ("P0", "P1", "P2", "P3")
        },
        "dedup_merged_count": merged_events_count,
        "dedup_window_hours": dedup_window_hours,
    }


# ============================================================================
# Extended Scenarios 7a-7h (including 7h AI Search Visibility N10 + McNemar)
# ============================================================================

AI_VISIBILITY_PLATFORMS: Tuple[str, ...] = (
    "ChatGPT",
    "Perplexity",
    "Gemini",
    "Google AI Overview",
)

_PLATFORM_CANONICAL: Dict[str, str] = {
    "chatgpt": "ChatGPT",
    "perplexity": "Perplexity",
    "gemini": "Gemini",
    "google_ai_overview": "Google AI Overview",
    "google ai overview": "Google AI Overview",
}

N10_ATTRIBUTION_LABEL = "8周观测窗 · 弱归因"


def _exact_mcnemar_pvalue(b: int, c: int) -> float:
    """Exact two-sided binomial McNemar test p-value."""
    n_disc = b + c
    if n_disc == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n_disc, i) for i in range(k + 1)) * (0.5 ** n_disc)
    return min(1.0, 2.0 * tail)


def _majority_grid(runs: Sequence[Mapping[str, Any]]) -> Dict[Tuple[str, str], int]:
    """Apply >= 2/3 majority rule per (question_id, platform)."""
    grouped: Dict[Tuple[str, str], List[int]] = defaultdict(list)
    for r in runs:
        qid = str(r.get("question_id") or r.get("prompt_id") or "q")
        raw_plat = str(r.get("platform") or "ChatGPT").strip().lower()
        plat = _PLATFORM_CANONICAL.get(raw_plat, str(r.get("platform") or "ChatGPT"))
        hit = 1 if (r.get("brand_mentioned") or r.get("brand_cited") or r.get("visible")) else 0
        grouped[(qid, plat)].append(hit)

    grid: Dict[Tuple[str, str], int] = {}
    for key, hits in grouped.items():
        # Majority rule >= 2/3
        grid[key] = 1 if sum(hits[:3]) >= 2 else 0
    return grid


def compute_ai_search_visibility_n10(
    period_b_runs: Sequence[Mapping[str, Any]],
    period_a_runs: Optional[Sequence[Mapping[str, Any]]] = None,
    *,
    object_id: str = "brand_overall",
    time_window: str = "8w",
    param_version: str = "n10-v1.0",
) -> Dict[str, Any]:
    """Scenario 7h (N10): 30 frozen questions x 4 platforms x 3 runs, >=2/3 majority, exact McNemar."""
    grid_b = _majority_grid(period_b_runs)
    total_cells_b = len(grid_b)
    visible_b = sum(grid_b.values())
    rate_b, ci_low_b, ci_high_b = wilson_ci(visible_b, total_cells_b)

    by_platform: Dict[str, Dict[str, Any]] = {}
    for plat in AI_VISIBILITY_PLATFORMS:
        plat_vals = [v for (_, p), v in grid_b.items() if p == plat]
        p_vis = sum(plat_vals)
        p_tot = len(plat_vals)
        p_rate, p_lo, p_hi = wilson_ci(p_vis, p_tot)
        by_platform[plat] = {
            "visible_questions": p_vis,
            "total_questions": p_tot,
            "visibility_rate": p_rate,
            "ci_low": p_lo,
            "ci_high": p_hi,
        }

    mcnemar_result: Optional[Dict[str, Any]] = None
    if period_a_runs is not None:
        grid_a = _majority_grid(period_a_runs)
        shared_keys = sorted(set(grid_a.keys()) & set(grid_b.keys()))
        n_paired = len(shared_keys)
        vis_a = sum(grid_a[k] for k in shared_keys)
        vis_b = sum(grid_b[k] for k in shared_keys)
        rate_a = vis_a / n_paired if n_paired > 0 else 0.0
        rate_b_paired = vis_b / n_paired if n_paired > 0 else 0.0

        b_gained = sum(1 for k in shared_keys if grid_a[k] == 0 and grid_b[k] == 1)
        c_lost = sum(1 for k in shared_keys if grid_a[k] == 1 and grid_b[k] == 0)
        p_value = _exact_mcnemar_pvalue(b_gained, c_lost)
        delta_pp = round((rate_b_paired - rate_a) * 100.0, 2)
        is_significant = bool(p_value < 0.05 and abs(delta_pp) >= 5.0)

        mcnemar_result = {
            "paired_cells": n_paired,
            "period_a_rate": round(rate_a, 6),
            "period_b_rate": round(rate_b_paired, 6),
            "gained_0_to_1": b_gained,
            "lost_1_to_0": c_lost,
            "delta_pp": delta_pp,
            "p_value": round(p_value, 6),
            "is_significant": is_significant,
        }

    five_tuple = build_five_tuple(
        metric_name="ai_search_visibility_rate",
        numerator=visible_b,
        denominator=total_cells_b,
        caliber="n10_30q_4plat_3run_majority_2of3",
        param_version=param_version,
        object_id=object_id,
        time_window=time_window,
    )

    return {
        "scenario": "7h",
        "attribution_label": N10_ATTRIBUTION_LABEL,
        "platforms": list(AI_VISIBILITY_PLATFORMS),
        "majority_rule": ">=2/3",
        "total_evaluated_cells": total_cells_b,
        "visible_cells": visible_b,
        "visibility_rate": rate_b,
        "ci_low": ci_low_b,
        "ci_high": ci_high_b,
        "by_platform": by_platform,
        "mcnemar_test": mcnemar_result,
        "five_tuple": five_tuple,
    }


def compute_extended_scenarios(
    scenario_code: str,
    payload: Mapping[str, Any],
) -> Dict[str, Any]:
    """Unified evaluator for Extended Scenarios 7a-7h."""
    code = scenario_code.strip().lower()

    if code == "7a":
        # Competitor intel: compare own vs competitor negative rates per theme
        own = payload.get("own_themes") or {}
        comp = payload.get("competitor_themes") or {}
        all_themes = sorted(set(own.keys()) | set(comp.keys()))
        attack_angles = []
        for t in all_themes:
            o_rate = float(own.get(t, 0.0))
            c_rate = float(comp.get(t, 0.0))
            advantage = round(c_rate - o_rate, 4)
            attack_angles.append(
                {
                    "theme_id": t,
                    "own_negative_rate": round(o_rate, 4),
                    "competitor_negative_rate": round(c_rate, 4),
                    "advantage_gap": advantage,
                    "recommended_move": "attack_selling_point" if advantage >= 0.08 else ("defend_fix" if advantage <= -0.08 else "monitor"),
                }
            )
        attack_angles.sort(key=lambda x: -x["advantage_gap"])
        return {"scenario": "7a", "attack_angles": attack_angles}

    if code == "7b":
        # New market entry
        markets = []
        for m in payload.get("markets", []):
            demand = float(m.get("demand_score", 0.5))
            loc_gap = float(m.get("localization_gap", 0.2))
            comp_sat = float(m.get("competitor_saturation", 0.5))
            readiness = round(max(0.0, min(100.0, (0.5 * demand + 0.3 * (1.0 - comp_sat) + 0.2 * (1.0 - loc_gap)) * 100.0)), 2)
            markets.append({"site": m.get("site"), "readiness_score": readiness, "go_decision": "GO" if readiness >= 60.0 else "PILOT"})
        markets.sort(key=lambda x: -x["readiness_score"])
        return {"scenario": "7b", "markets": markets}

    if code == "7c":
        # Bundle affinity
        bundles = []
        for b in payload.get("co_mentions", []):
            co = float(b.get("co_mention_count", 0))
            base = max(1.0, float(b.get("base_count", 1)))
            expected = max(1e-6, float(b.get("expected_rate", 0.05)))
            lift = round((co / base) / expected, 3)
            bundles.append({"accessory": b.get("accessory"), "co_mention_count": int(co), "lift": lift, "recommend_bundle": lift >= 1.5})
        bundles.sort(key=lambda x: -x["lift"])
        return {"scenario": "7c", "bundles": bundles}

    if code == "7d":
        # Brand mindshare
        mentions = payload.get("brand_mentions") or {}
        total = max(1.0, sum(float(v) for v in mentions.values()))
        sov = {k: round(float(v) / total, 4) for k, v in mentions.items()}
        return {"scenario": "7d", "share_of_voice": sov, "total_mentions": int(total)}

    if code == "7e":
        # Counterfeit / hijack signals
        signals = payload.get("voices") or []
        fake_re = re.compile(r"\b(fake|counterfeit|knockoff|not\s+genuine|hijack)\b|(假货|仿品|山寨|非正品)", re.IGNORECASE)
        hits = [s for s in signals if fake_re.search(str(s.get("content_redacted") or s.get("text") or ""))]
        rate, lo, hi = wilson_ci(len(hits), len(signals))
        return {
            "scenario": "7e",
            "suspect_count": len(hits),
            "total_checked": len(signals),
            "suspect_rate": rate,
            "ci": [lo, hi],
            "alert_triggered": bool(len(hits) >= 3 or rate >= 0.05),
        }

    if code == "7f":
        # Q&A gap fusing Zendesk D18 (service_ticket) + public Q&A D08 (qa)
        d18 = payload.get("zendesk_tickets") or []
        d08 = payload.get("public_qa") or []
        topic_counts: Dict[str, Dict[str, int]] = defaultdict(lambda: {"d18_ticket": 0, "d08_qa": 0})
        for t in d18:
            topic_counts[str(t.get("topic") or t.get("theme_id") or "general")]["d18_ticket"] += int(t.get("count", 1))
        for q in d08:
            topic_counts[str(q.get("topic") or q.get("theme_id") or "general")]["d08_qa"] += int(q.get("count", 1))
        gaps = []
        for topic, cnts in topic_counts.items():
            total = cnts["d18_ticket"] + cnts["d08_qa"]
            gaps.append(
                {
                    "topic": topic,
                    "d18_ticket_count": cnts["d18_ticket"],
                    "d08_qa_count": cnts["d08_qa"],
                    "combined_volume": total,
                    "needs_faq_update": total >= 5,
                }
            )
        gaps.sort(key=lambda x: -x["combined_volume"])
        return {"scenario": "7f", "fused_sources": ["D18_zendesk", "D08_public_qa"], "qa_gaps": gaps}

    if code == "7g":
        # Seasonal / event decomposition
        baseline = float(payload.get("baseline_rate", 0.0))
        event_rate = float(payload.get("event_rate", 0.0))
        delta = round(event_rate - baseline, 6)
        return {
            "scenario": "7g",
            "event_name": payload.get("event_name", "promo_event"),
            "baseline_rate": round(baseline, 6),
            "event_rate": round(event_rate, 6),
            "event_lift": delta,
            "is_event_driven_spike": delta >= 0.05,
        }

    if code == "7h":
        return compute_ai_search_visibility_n10(
            period_b_runs=payload.get("period_b_runs") or payload.get("runs") or [],
            period_a_runs=payload.get("period_a_runs"),
            object_id=str(payload.get("object_id") or "brand_overall"),
            time_window=str(payload.get("time_window") or "8w"),
            param_version=str(payload.get("param_version") or "n10-v1.0"),
        )

    raise ValueError(f"Unsupported extended scenario code: {scenario_code}")
