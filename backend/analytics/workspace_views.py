"""Seller-facing product views built from a workspace's stored voices and labels."""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from .applications import _P0_SAFETY_RE, _parse_iso, compute_calibrated_nps, compute_product_health
from .effect_review import STATUS_CN_MAP
from .sound_base import wilson_ci

_CORE_THEMES_PATH = Path(__file__).resolve().parent.parent / "nlp" / "themes_60_core.json"


def _load_core_themes() -> Dict[str, Dict[str, Any]]:
    raw = json.loads(_CORE_THEMES_PATH.read_text(encoding="utf-8"))
    items = raw["themes"] if isinstance(raw, dict) else raw
    return {str(t["theme_id"]): dict(t) for t in items}


_CORE_THEMES_BY_ID: Dict[str, Dict[str, Any]] = _load_core_themes()

MATRIX_MIN_SAMPLES = 3
MATRIX_DIMENSIONS = 6
FINDING_MIN_SAMPLES = 10
_LANG_CN = {"en": "英语", "de": "德语", "ja": "日语", "fr": "法语", "es": "西班牙语", "it": "意大利语", "zh": "中文"}
_PLATFORM_CN = {
    "amazon": "Amazon",
    "shopify": "Shopify",
    "walmart": "Walmart",
    "zendesk": "Zendesk",
    "edesk": "eDesk",
    "tiktok": "TikTok Shop",
    "reddit": "Reddit",
}
_DOMAIN_CN = {
    "review": "公开评论",
    "social": "社区讨论",
    "return": "退货原因",
    "buyer_message": "买家消息",
    "service_ticket": "客服工单",
    "order": "订单备注",
    "qa": "站内问答",
}
_PUBLIC_SOURCE_DOMAINS = frozenset({"review", "social", "qa", "ai_visibility"})
_SAFETY_THEME_IDS = {"THM-PQ-01", "THM-PQ-02", "THM-PQ-03"}
# Dual-state positive labels for all 60 core themes so Layer-2 opportunity cards never leak negative stems.
THEME_POSITIVE_LABELS: Dict[str, str] = {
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


THEME_NEUTRAL_LABELS: Dict[str, str] = {
    "THM-PQ-01": "电气与充电安全",
    "THM-PQ-05": "温控与核心加热功能",
    "THM-PQ-07": "电池续航与充电",
    "THM-PQ-10": "密封与防漏表现",
    "THM-UD-04": "交互控件与屏幕显示",
    "THM-UD-06": "尺寸与奶瓶适配性",
    "THM-UD-07": "清洁与日常维护",
    "THM-UD-08": "便携性与收纳设计",
    "THM-LP-03": "包装防护与运输状态",
    "THM-CS-08": "订单服务与备注处理",
    "THM-ME-10": "综合口碑与复购推荐",
}


def positive_theme_label(theme_id: str, fallback_name: str) -> str:
    """Return a clean positive-polarity display label for a theme (zero negative-stem leakage)."""
    mapped = THEME_POSITIVE_LABELS.get(str(theme_id))
    if mapped:
        return mapped
    cleaned = _NEG_STEM_SANITIZE_RE.sub("", str(fallback_name or "")).strip("与和及 ")
    return f"{cleaned}优势表现" if cleaned else "体验优势亮点"


def neutral_theme_label(theme_id: str, fallback_name: str) -> str:
    """Return a neutral theme label suitable for filter dropdowns across positive & negative voices."""
    mapped = THEME_NEUTRAL_LABELS.get(str(theme_id))
    if mapped:
        return mapped
    cleaned = _NEG_STEM_SANITIZE_RE.sub("", str(fallback_name or "")).strip("与和及 ")
    return cleaned if cleaned else str(fallback_name or "未命名主题")


def display_theme_for_sentiment(theme_id: Optional[str], fallback_name: Optional[str], sentiment: Optional[str]) -> Optional[str]:
    """Return positive label for positive voices, negative label for negative voices, neutral for neutral."""
    if not fallback_name:
        return None
    s = str(sentiment or "").lower()
    tid = str(theme_id or "")
    if s == "positive":
        return positive_theme_label(tid, fallback_name)
    if s == "neutral":
        return neutral_theme_label(tid, fallback_name)
    return fallback_name


_ROLES = ("老板", "产品", "品牌", "运营", "客服")
_DEPT_EXPERT_URGENT = {
    "Quality & Compliance": "品控与产品改良专家",
    "Product & R&D": "产品研发与体验改良专家",
    "Supply Chain & Fulfillment": "供应链与物流履约专家",
    "Customer Support": "客服体验与退货减损专家",
    "Pricing & Merchandising": "定价与转化优化专家",
    "Brand & Growth": "品牌增长与详情页专家",
}
_DEPT_EXPERT_OPP = {
    "Product & R&D": "商品卖点与内容策划专家",
    "Brand & Growth": "品牌增长与详情页专家",
    "Pricing & Merchandising": "定价与转化优化专家",
}
_ROLE_DEPT_PRIORITY = {
    "老板": ("Quality & Compliance", "Product & R&D", "Supply Chain & Fulfillment", "Pricing & Merchandising", "Brand & Growth", "Customer Support"),
    "产品": ("Product & R&D", "Quality & Compliance", "Customer Support", "Brand & Growth", "Supply Chain & Fulfillment", "Pricing & Merchandising"),
    "品牌": ("Brand & Growth", "Product & R&D", "Quality & Compliance", "Pricing & Merchandising", "Customer Support", "Supply Chain & Fulfillment"),
    "运营": ("Pricing & Merchandising", "Brand & Growth", "Supply Chain & Fulfillment", "Quality & Compliance", "Product & R&D", "Customer Support"),
    "客服": ("Customer Support", "Quality & Compliance", "Supply Chain & Fulfillment", "Product & R&D", "Brand & Growth", "Pricing & Merchandising"),
}


def countable_labels(labels: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    """Rule-fallback labels never count toward metrics, even if flagged countable."""
    return [
        lb
        for lb in labels
        if int(lb.get("is_countable") or 0) == 1 and str(lb.get("label_method") or "") != "rule"
    ]


def filter_voices(
    voices: Sequence[Mapping[str, Any]],
    *,
    include_vine: bool = False,
    window_days: Optional[int] = None,
    country_code: Optional[str] = None,
    source_domain: Optional[str] = None,
) -> Tuple[List[Mapping[str, Any]], Dict[str, Any]]:
    """Apply consistent global governance & slicing filters (Vine isolation, window, country, source).

    By default (`include_vine=False`), Amazon Vine incentivized reviews (`is_vine=1`) are excluded
    from primary scores per PRD 8.1 while reporting `vine_excluded_count` for transparent comparison.
    """
    all_voices = list(voices)
    countries = sorted({str(v.get("country_code") or "").upper() for v in all_voices if v.get("country_code")})
    source_counts: Counter = Counter(str(v.get("source_domain") or "review").lower() for v in all_voices)
    sources = [
        {"domain": dom, "label_cn": _DOMAIN_CN.get(dom, dom), "count": cnt}
        for dom, cnt in sorted(source_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    vine_total = sum(1 for v in all_voices if int(v.get("is_vine") or 0) == 1)

    anchor_dt = None
    if window_days is not None and int(window_days) > 0:
        dts = [_parse_iso(v["occurred_at"]) for v in all_voices if v.get("occurred_at")]
        anchor_dt = max(dts) if dts else None

    country_norm = str(country_code or "").strip().upper()
    if country_norm in ("", "ALL"):
        country_norm = ""
    source_norm = str(source_domain or "").strip().lower()
    if source_norm in ("", "all"):
        source_norm = ""

    filtered: List[Mapping[str, Any]] = []
    vine_excluded = 0
    for v in all_voices:
        if not include_vine and int(v.get("is_vine") or 0) == 1:
            vine_excluded += 1
            continue
        if country_norm and str(v.get("country_code") or "").upper() != country_norm:
            continue
        if source_norm == "private_all":
            if str(v.get("source_domain") or "review").lower() in _PUBLIC_SOURCE_DOMAINS:
                continue
        elif source_norm and str(v.get("source_domain") or "").lower() != source_norm:
            continue
        if anchor_dt is not None and window_days is not None:
            raw_ts = v.get("occurred_at")
            if not raw_ts or _parse_iso(raw_ts) < anchor_dt - timedelta(days=int(window_days)):
                continue
        filtered.append(v)

    meta = {
        "available_filters": {
            "countries": countries,
            "sources": sources,
            "vine_count": vine_total,
            "windows": [30, 90, 180],
        },
        "active_filters": {
            "window_days": int(window_days) if (window_days is not None and int(window_days) > 0) else None,
            "country": country_norm or None,
            "source_domain": source_norm or None,
            "include_vine": bool(include_vine),
        },
        "vine_excluded_count": vine_excluded,
        "total_before_filter": len(all_voices),
    }
    return filtered, meta


def product_nps_inputs(
    voices: Iterable[Mapping[str, Any]], labels: Iterable[Mapping[str, Any]]
) -> tuple:
    """Star and sentiment counts for one product; every page and report must use this same rule."""
    own_voices = list(voices)
    ids = {v["voice_id"] for v in own_voices}
    stars = {k: 0 for k in range(1, 6)}
    for v in own_voices:
        if v.get("rating") is not None:
            stars[max(1, min(5, int(round(float(v["rating"])))))] += 1
    sents = {"positive": 0, "neutral": 0, "negative": 0}
    for lb in countable_labels(labels):
        if lb["voice_id"] in ids and lb.get("sentiment") in sents:
            sents[str(lb["sentiment"])] += 1
    return stars, sents


def product_nps(
    product_id: str,
    voices: Iterable[Mapping[str, Any]],
    labels: Iterable[Mapping[str, Any]],
    **kwargs: Any,
) -> Optional[Dict[str, Any]]:
    scoped = [v for v in voices if str(v.get("product_id")) == product_id]
    stars, sents = product_nps_inputs(scoped, labels)
    if not sum(stars.values()):
        return None
    return compute_calibrated_nps(stars, sents, object_id=product_id, **kwargs)


def _pct(value: float) -> float:
    return round(value * 100.0, 2)


def _quote(v: Mapping[str, Any], theme_name: Optional[str] = None) -> Dict[str, Any]:
    lang = str(v.get("source_lang") or "en")
    return {
        "voice_id": v["voice_id"],
        "lang": lang,
        "lang_cn": _LANG_CN.get(lang, lang),
        "rating": int(round(float(v["rating"]))) if v.get("rating") is not None else None,
        "original": v.get("content_redacted") or "",
        "zh": v.get("translated_zh") or "",
        "occurred_at": str(v.get("occurred_at") or "")[:10],
        "source_domain": v.get("source_domain"),
        "platform": v.get("platform"),
        "theme_name": theme_name,
    }


def _sort_quotes(voices: Sequence[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    return sorted(
        voices,
        key=lambda v: (
            float(v["rating"]) if v.get("rating") is not None else 3.0,
            str(v.get("voice_id")),
        ),
    )


class _Index:
    def __init__(
        self,
        products: Sequence[Mapping[str, Any]],
        voices: Sequence[Mapping[str, Any]],
        labels: Sequence[Mapping[str, Any]],
        themes: Sequence[Mapping[str, Any]],
        actions: Sequence[Mapping[str, Any]],
    ) -> None:
        self.products = sorted(products, key=lambda p: (int(p["slot_index"]), str(p["product_id"])))
        self.voice_by_id = {v["voice_id"]: v for v in voices}
        self.voices_by_product: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
        for v in voices:
            self.voices_by_product[str(v["product_id"])].append(v)
        merged_themes = {**_CORE_THEMES_BY_ID, **{str(t["theme_id"]): t for t in themes}}
        self.theme_meta = merged_themes
        self.theme_names = {tid: str(t["name_cn"]) for tid, t in merged_themes.items()}
        self.theme_risk = {tid: str(t.get("risk_level") or "P2") for tid, t in merged_themes.items()}
        self.labels = countable_labels(labels)
        self.labels_by_product: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
        for lb in self.labels:
            v = self.voice_by_id.get(lb["voice_id"])
            if v is not None:
                self.labels_by_product[str(v["product_id"])].append(lb)
        self.open_p0: Counter = Counter()
        self.open_p1: Counter = Counter()
        self.open_actions: Counter = Counter()
        for a in actions:
            if a.get("status") == "closed":
                continue
            pid = str(a.get("product_id"))
            self.open_actions[pid] += 1
            if a.get("severity") == "P0":
                self.open_p0[pid] += 1
            elif a.get("severity") == "P1":
                self.open_p1[pid] += 1

    def theme_stats(self, product_id: str) -> List[Dict[str, Any]]:
        stats: Dict[str, Dict[str, Any]] = {}
        for lb in self.labels_by_product.get(product_id, []):
            tid = str(lb["theme_id"])
            st = stats.setdefault(
                tid,
                {
                    "theme_id": tid,
                    "name": self.theme_names.get(tid, "未命名主题"),
                    "risk_level": self.theme_risk.get(tid, "P2"),
                    "total_count": 0,
                    "negative_count": 0,
                    "positive_count": 0,
                },
            )
            st["total_count"] += 1
            if lb.get("sentiment") == "negative":
                st["negative_count"] += 1
            elif lb.get("sentiment") == "positive":
                st["positive_count"] += 1
        return sorted(stats.values(), key=lambda s: (-s["total_count"], s["theme_id"]))

    def summary(self, product: Mapping[str, Any]) -> Dict[str, Any]:
        pid = str(product["product_id"])
        voices = self.voices_by_product.get(pid, [])
        rated = [float(v["rating"]) for v in voices if v.get("rating") is not None]
        n = len(rated)
        total_voices = len(voices)
        prod_labels = self.labels_by_product.get(pid, [])
        countable_n = len(prod_labels)
        negative = sum(1 for r in rated if r <= 2.0)
        positive = sum(1 for r in rated if r >= 4.0)
        one_star = sum(1 for r in rated if r < 1.5)
        avg = round(sum(rated) / n, 2) if n else None
        neg_rate, neg_lo, neg_hi = wilson_ci(negative, n)
        themes = self.theme_stats(pid)

        # Count active safety themes / voices even before any handoff action is created.
        # In multi-label datasets, a review already tagged under a dedicated P0 safety theme
        # (e.g. THM-PQ-01/02/03) must NOT promote co-labeled non-safety themes (like value/refund)
        # into fake P0 alerts.
        dedicated_safety_vids = {
            str(lb["voice_id"])
            for lb in prod_labels
            if str(lb.get("sentiment") or "").lower() != "positive"
            and (
                str(lb["theme_id"]) in _SAFETY_THEME_IDS
                or self.theme_risk.get(str(lb["theme_id"]), "P2").upper() == "P0"
            )
        }
        has_dedicated_safety = len(dedicated_safety_vids) > 0
        safety_theme_ids = {
            str(lb["theme_id"])
            for lb in prod_labels
            if str(lb.get("sentiment") or "").lower() != "positive"
            and (
                str(lb["theme_id"]) in _SAFETY_THEME_IDS
                or self.theme_risk.get(str(lb["theme_id"]), "P2").upper() == "P0"
            )
        }
        # D20 keyword fallback ONLY for non-positive voices not already captured by a dedicated safety theme
        keyword_safety_vids: Set[str] = set()
        for lb in prod_labels:
            if str(lb.get("sentiment") or "").lower() == "positive":
                continue
            vid_s = str(lb["voice_id"])
            tid_s = str(lb["theme_id"])
            if vid_s in dedicated_safety_vids:
                continue
            v_obj = self.voice_by_id.get(vid_s) or {}
            txt = f"{v_obj.get('content_redacted') or ''} {v_obj.get('translated_zh') or ''}"
            if _P0_SAFETY_RE.search(txt):
                keyword_safety_vids.add(vid_s)
                if not has_dedicated_safety and tid_s.startswith("THM-PQ-"):
                    safety_theme_ids.add(tid_s)
        safety_voice_count = len(dedicated_safety_vids | keyword_safety_vids)
        effective_p0_alerts = max(self.open_p0[pid], len(safety_theme_ids))

        return_count = sum(1 for v in voices if str(v.get("source_domain") or "") == "return")
        order_count = sum(1 for v in voices if str(v.get("source_domain") or "") == "order")
        ticket_count = sum(
            1 for v in voices if str(v.get("source_domain") or "") in ("service_ticket", "buyer_message")
        )
        return_den = max(order_count, total_voices) if total_voices > 0 else 0
        return_rate = (
            round(min(1.0, return_count / return_den), 4)
            if (return_count > 0 and return_den > 0)
            else 0.0
        )

        stars, sents = product_nps_inputs(voices, prod_labels)

        health = None
        nps = None
        if n:
            health = compute_product_health(
                {
                    "product_id": pid,
                    "total_reviews": n,
                    "positive_reviews": positive,
                    "negative_reviews": negative,
                    "one_star_reviews": one_star,
                    "avg_rating": avg,
                    "return_rate": return_rate,
                    "p0_alerts": effective_p0_alerts,
                    "p1_alerts": self.open_p1[pid],
                    "themes": themes,
                }
            )
            nps = compute_calibrated_nps(stars, sents, object_id=pid)

        negatives = [t for t in themes if t["negative_count"] > 0]
        # Safety P0 theme always wins as top_issue when present
        safety_negatives = [t for t in negatives if str(t["theme_id"]) in safety_theme_ids]
        top_issue = (
            safety_negatives[0]
            if safety_negatives
            else max(negatives, key=lambda t: (t["negative_count"], t["total_count"]), default=None)
        )
        positives = [t for t in themes if t["positive_count"] > 0]
        top_strength = max(positives, key=lambda t: (t["positive_count"], t["total_count"]), default=None)

        return {
            "product_id": pid,
            "title": product["title"],
            "is_own": int(product["is_own_product"]) == 1,
            "slot_index": int(product["slot_index"]),
            "platform": product["platform"],
            "site": product["site"],
            "country_code": product["country_code"],
            "sku": product["external_sku_or_asin"],
            "category": product.get("category"),
            "samples": n,
            "total_voices": total_voices,
            "countable_samples": countable_n,
            "return_count": return_count,
            "return_rate_numerator": return_count,
            "return_rate_denominator": return_den,
            "ticket_count": ticket_count,
            "return_rate_pct": _pct(return_rate) if return_count > 0 else None,
            "avg_rating": avg,
            "negative_count": negative,
            "negative_rate_pct": _pct(neg_rate),
            "negative_rate_ci_pct": [_pct(neg_lo), _pct(neg_hi)],
            "health_score": health["health_score"] if health else None,
            "recommendation": health["recommendation_category"] if health else None,
            "nps_estimate": nps["calibrated_nps"] if nps else None,
            "nps_ci": [nps["ci_low"], nps["ci_high"]] if nps else None,
            "nps_formula_cn": nps.get("formula_cn") if nps else None,
            "top_issue": top_issue["name"] if top_issue else None,
            "top_strength": positive_theme_label(str(top_strength["theme_id"]), str(top_strength["name"])) if top_strength else None,
            "safety_alerts": effective_p0_alerts,
            "safety_voice_count": safety_voice_count,
            "open_actions": self.open_actions[pid],
            "_health": health,
            "_nps": nps,
            "_stars": stars,
            "_themes": themes,
            "_safety_theme_ids": safety_theme_ids,
        }


def _public(summary: Mapping[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in summary.items() if not k.startswith("_")}


def product_health(
    product_id: str,
    products: Sequence[Mapping[str, Any]],
    voices: Sequence[Mapping[str, Any]],
    labels: Sequence[Mapping[str, Any]],
    themes: Sequence[Mapping[str, Any]],
    actions: Sequence[Mapping[str, Any]],
    *,
    include_vine: bool = False,
) -> Optional[Dict[str, Any]]:
    """The product page's health result, so capabilities and pages never disagree."""
    filtered, _ = filter_voices(voices, include_vine=include_vine)
    idx = _Index(products, filtered, labels, themes, actions)
    product = next((p for p in idx.products if str(p["product_id"]) == product_id), None)
    if product is None:
        return None
    return idx.summary(product)["_health"]


def build_products_view(
    products: Sequence[Mapping[str, Any]],
    voices: Sequence[Mapping[str, Any]],
    labels: Sequence[Mapping[str, Any]],
    themes: Sequence[Mapping[str, Any]],
    actions: Sequence[Mapping[str, Any]],
    *,
    include_vine: bool = False,
    window_days: Optional[int] = None,
    country_code: Optional[str] = None,
    source_domain: Optional[str] = None,
) -> Dict[str, Any]:
    filtered_voices, filter_meta = filter_voices(
        voices,
        include_vine=include_vine,
        window_days=window_days,
        country_code=country_code,
        source_domain=source_domain,
    )
    idx = _Index(products, filtered_voices, labels, themes, actions)
    summaries = [idx.summary(p) for p in idx.products]

    # Compute real rankings across all monitored products (health_score DESC, avg_rating DESC)
    ranked_health = sorted(
        [s for s in summaries if s["health_score"] is not None],
        key=lambda s: (-float(s["health_score"]), s["product_id"]),
    )
    health_rank_map = {s["product_id"]: idx_i + 1 for idx_i, s in enumerate(ranked_health)}
    ranked_rating = sorted(
        [s for s in summaries if s["avg_rating"] is not None],
        key=lambda s: (-float(s["avg_rating"]), s["product_id"]),
    )
    rating_rank_map = {s["product_id"]: idx_i + 1 for idx_i, s in enumerate(ranked_rating)}
    comp_ratings = [float(s["avg_rating"]) for s in summaries if not s["is_own"] and s["avg_rating"] is not None]
    comp_rating_med = round(float(statistics.median(comp_ratings)), 2) if comp_ratings else None
    total_ranked = len(ranked_health)
    for s in summaries:
        s["health_rank"] = health_rank_map.get(s["product_id"])
        s["total_ranked"] = total_ranked
        s["rating_rank"] = rating_rank_map.get(s["product_id"])
        s["competitor_avg_rating_median"] = comp_rating_med

    volume: Counter = Counter()
    safety_dims_present: set = set()
    for lb in idx.labels:
        if lb["voice_id"] in idx.voice_by_id:
            tid_s = str(lb["theme_id"])
            volume[tid_s] += 1
            if str(lb.get("sentiment") or "").lower() != "positive" and (
                tid_s in _SAFETY_THEME_IDS or idx.theme_risk.get(tid_s, "P2").upper() == "P0"
            ):
                safety_dims_present.add(tid_s)
    theme_dept_map = {
        str(t["theme_id"]): str(t.get("dept_owner") or "Product & R&D") for t in themes
    }
    # Force P0 safety themes to slot #0 regardless of total mention volume (Redline 2)
    ordered_tids: List[str] = sorted(safety_dims_present)
    for tid, _ in sorted(volume.items(), key=lambda kv: (-kv[1], kv[0])):
        if tid not in ordered_tids:
            ordered_tids.append(tid)
        if len(ordered_tids) >= MATRIX_DIMENSIONS + len(safety_dims_present):
            break
    dims = []
    for tid in ordered_tids[: max(MATRIX_DIMENSIONS, len(safety_dims_present) + 6)]:
        cnt = volume.get(tid, 0)
        tname = idx.theme_names.get(tid, "未命名主题")
        dept = theme_dept_map.get(tid, "Product & R&D")
        is_safe = tid in _SAFETY_THEME_IDS or tid in safety_dims_present
        dims.append(
            {
                "theme_id": tid,
                "name": tname,
                "positive_label": positive_theme_label(tid, tname),
                "neutral_label": neutral_theme_label(tid, tname),
                "is_safety": is_safe,
                "total_mentions": int(cnt),
                "handoff_target_risk": (
                    "产品安全与客诉响应专家"
                    if is_safe
                    else _DEPT_EXPERT_URGENT.get(dept, "品控与产品改良专家")
                ),
                "handoff_target_opp": _DEPT_EXPERT_OPP.get(dept, "商品卖点与内容策划专家"),
            }
        )

    rows = []
    # Primary caliber (Redline 1): overall mention rate (neg / prod_total_labels, pos / prod_total_labels)
    # across ALL labeled competitors (missing theme = 0.0%), 100% identical to Overview!
    comp_overall_neg_vals: Dict[str, List[float]] = defaultdict(list)
    comp_overall_pos_vals: Dict[str, List[float]] = defaultdict(list)
    comp_overall_mention_vals: Dict[str, List[float]] = defaultdict(list)
    comp_nonzero_count: Counter = Counter()
    # Secondary auxiliary caliber: within-theme concentration (explicitly named 主题内负面浓度)
    comp_within_neg_vals: Dict[str, List[float]] = defaultdict(list)
    comp_within_pos_vals: Dict[str, List[float]] = defaultdict(list)

    for s in summaries:
        pid = s["product_id"]
        prod_labels = idx.labels_by_product.get(pid, [])
        prod_total_labels = len(prod_labels)
        by_theme: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
        for lb in prod_labels:
            by_theme[str(lb["theme_id"])].append(lb)
        cells: Dict[str, Any] = {}
        for d in dims:
            tid = d["theme_id"]
            is_safe_dim = bool(d["is_safety"])
            lbs = by_theme.get(tid, [])
            n = len(lbs)
            neg = sum(1 for lb in lbs if lb.get("sentiment") == "negative")
            pos = sum(1 for lb in lbs if lb.get("sentiment") == "positive")

            # Every labeled competitor contributes to the apples-to-apples overall mention-rate median
            if not s["is_own"] and prod_total_labels > 0:
                comp_overall_neg_vals[tid].append(_pct(neg / prod_total_labels))
                comp_overall_pos_vals[tid].append(_pct(pos / prod_total_labels))
                comp_overall_mention_vals[tid].append(_pct(n / prod_total_labels))
                if n > 0:
                    comp_nonzero_count[tid] += 1

            if n == 0:
                cells[tid] = {
                    "samples": 0,
                    "product_total_labels": prod_total_labels,
                    "overall_neg_rate_pct": 0.0,
                    "overall_pos_rate_pct": 0.0,
                    "mention_rate_pct": 0.0,
                    "empty_reason": "暂无相关评论",
                }
                continue

            overall_neg_rate, overall_neg_lo, overall_neg_hi = wilson_ci(neg, prod_total_labels)
            overall_pos_rate, overall_pos_lo, overall_pos_hi = wilson_ci(pos, prod_total_labels)
            overall_neg_pct = _pct(overall_neg_rate) if prod_total_labels > 0 else 0.0
            overall_pos_pct = _pct(overall_pos_rate) if prod_total_labels > 0 else 0.0
            mention_rate_pct = _pct(n / prod_total_labels) if prod_total_labels > 0 else 0.0

            # P0 safety theme is NEVER hidden by the <3 sample threshold (Redline 2)
            if n < MATRIX_MIN_SAMPLES and not is_safe_dim:
                few = _sort_quotes([idx.voice_by_id[lb["voice_id"]] for lb in lbs])
                cells[tid] = {
                    "samples": n,
                    "product_total_labels": prod_total_labels,
                    "negative_count": neg,
                    "positive_count": pos,
                    "overall_neg_rate_pct": overall_neg_pct,
                    "overall_pos_rate_pct": overall_pos_pct,
                    "mention_rate_pct": mention_rate_pct,
                    "empty_reason": f"样本不足（{n} 条）",
                    "insufficient": True,
                    "quotes": [_quote(v, d["name"]) for v in few],
                }
                continue

            within_neg_rate, within_neg_lo, within_neg_hi = wilson_ci(neg, n)
            within_pos_rate, within_pos_lo, within_pos_hi = wilson_ci(pos, n)
            within_neg_pct = _pct(within_neg_rate)
            within_pos_pct = _pct(within_pos_rate)
            tone = (
                "bad"
                if (is_safe_dim and neg > 0) or overall_neg_pct >= 12.0
                else "warn"
                if overall_neg_pct >= 6.0
                else "ok"
            )
            pos_tone = "good" if overall_pos_pct >= 10.0 else "ok" if overall_pos_pct >= 5.0 else "low"
            quote_voices = _sort_quotes([idx.voice_by_id[lb["voice_id"]] for lb in lbs])
            cells[tid] = {
                "samples": n,
                "product_total_labels": prod_total_labels,
                "is_safety": is_safe_dim,
                "negative_count": neg,
                "positive_count": pos,
                # Primary apples-to-apples overall mention-rate caliber (matches Overview 100%)
                "overall_neg_rate_pct": overall_neg_pct,
                "overall_neg_ci_pct": [_pct(overall_neg_lo), _pct(overall_neg_hi)],
                "overall_pos_rate_pct": overall_pos_pct,
                "overall_pos_ci_pct": [_pct(overall_pos_lo), _pct(overall_pos_hi)],
                "mention_rate_pct": mention_rate_pct,
                # Explicit auxiliary within-theme concentration (never overrides primary judgment)
                "within_theme_neg_rate_pct": within_neg_pct,
                "within_theme_pos_rate_pct": within_pos_pct,
                # Backward-compatible aliases kept aligned to primary overall caliber
                "negative_rate_pct": overall_neg_pct,
                "positive_rate_pct": overall_pos_pct,
                "ci_pct": [_pct(overall_neg_lo), _pct(overall_neg_hi)],
                "positive_ci_pct": [_pct(overall_pos_lo), _pct(overall_pos_hi)],
                "tone": tone,
                "positive_tone": pos_tone,
                "quotes": [_quote(v, d["name"]) for v in quote_voices[:5]],
            }
            if not s["is_own"]:
                comp_within_neg_vals[tid].append(within_neg_pct)
                comp_within_pos_vals[tid].append(within_pos_pct)
        rows.append(
            {
                "product_id": pid,
                "title": s["title"],
                "is_own": s["is_own"],
                "avg_rating": s["avg_rating"],
                "samples": s["countable_samples"] or s["samples"],
                "rated_samples": s["samples"],
                "cells": cells,
            }
        )

    # Competitor median baseline on the SAME overall-mention-rate denominator (matches Overview 100%)
    competitor_median: Dict[str, Any] = {}
    for d in dims:
        tid = d["theme_id"]
        c_all_neg = comp_overall_neg_vals.get(tid, [])
        c_all_pos = comp_overall_pos_vals.get(tid, [])
        c_all_men = comp_overall_mention_vals.get(tid, [])
        nonzero_cnt = int(comp_nonzero_count.get(tid, 0))
        d["has_competitor_data"] = nonzero_cnt > 0 or bool(d["is_safety"])
        d["comp_nonzero_count"] = nonzero_cnt
        if len(c_all_neg) < 3 or (nonzero_cnt == 0 and not d["is_safety"]):
            competitor_median[tid] = {
                "insufficient": True,
                "competitor_count": nonzero_cnt,
                "empty_reason": f"有提及竞品仅 {nonzero_cnt} 款（需 ≥ 3 款）",
            }
        else:
            med_overall_neg = round(float(statistics.median(c_all_neg)), 2)
            med_overall_pos = round(float(statistics.median(c_all_pos)), 2)
            med_overall_men = round(float(statistics.median(c_all_men)), 2)
            med_within_neg = (
                round(float(statistics.median(comp_within_neg_vals[tid])), 2)
                if len(comp_within_neg_vals.get(tid, [])) >= 3
                else None
            )
            competitor_median[tid] = {
                "insufficient": False,
                "competitor_count": len(c_all_neg),
                "overall_neg_rate_pct": med_overall_neg,
                "overall_pos_rate_pct": med_overall_pos,
                "negative_rate_pct": med_overall_neg,
                "positive_rate_pct": med_overall_pos,
                "mention_rate_pct": med_overall_men,
                "within_theme_neg_rate_pct": med_within_neg,
            }

    # Annotate own product cells & dimension summaries with relative gap vs competitor median
    for row in rows:
        if not row["is_own"]:
            continue
        for d in dims:
            tid = d["theme_id"]
            cell = row["cells"].get(tid)
            med = competitor_median.get(tid)
            if cell and not cell.get("insufficient") and not cell.get("empty_reason"):
                d.setdefault("own_neg_rate_pct", float(cell["overall_neg_rate_pct"]))
                d.setdefault("own_pos_rate_pct", float(cell["overall_pos_rate_pct"]))
                d.setdefault("own_neg_count", int(cell.get("negative_count", 0)))
                d.setdefault("own_pos_count", int(cell.get("positive_count", 0)))
                d.setdefault("own_samples", int(cell["samples"]))
                d.setdefault("own_total_labels", int(cell.get("product_total_labels", 0)))
                d.setdefault("own_within_neg_rate_pct", float(cell.get("within_theme_neg_rate_pct", 0.0)))
                d.setdefault("own_within_pos_rate_pct", float(cell.get("within_theme_pos_rate_pct", 0.0)))
            elif cell and cell.get("samples"):
                d.setdefault("own_samples", int(cell["samples"]))
                d.setdefault("own_neg_count", int(cell.get("negative_count", 0)))
                d.setdefault("own_pos_count", int(cell.get("positive_count", 0)))
                d.setdefault("own_total_labels", int(cell.get("product_total_labels", 0)))
            if med and not med.get("insufficient"):
                d.setdefault("comp_median_neg_rate_pct", float(med["overall_neg_rate_pct"]))
                d.setdefault("comp_median_pos_rate_pct", float(med["overall_pos_rate_pct"]))
                d.setdefault("comp_within_neg_rate_pct", med.get("within_theme_neg_rate_pct"))
                d.setdefault("comp_count", int(med["competitor_count"]))
            if not cell or cell.get("insufficient") or cell.get("empty_reason") or not med or med.get("insufficient"):
                continue
            delta_neg = round(float(cell["overall_neg_rate_pct"]) - float(med["overall_neg_rate_pct"]), 1)
            delta_pos = round(float(cell["overall_pos_rate_pct"]) - float(med["overall_pos_rate_pct"]), 1)
            cell["delta_vs_comp_neg_pp"] = delta_neg
            cell["delta_vs_comp_pos_pp"] = delta_pos
            d.setdefault("delta_vs_comp_neg_pp", delta_neg)
            d.setdefault("delta_vs_comp_pos_pp", delta_pos)

    return {
        "own_products": [_public(s) for s in summaries if s["is_own"]],
        "competitor_products": [_public(s) for s in summaries if not s["is_own"]],
        "matrix": {
            "metric": "全量样本负面提及率",
            "caliber_note": "主口径为占全量可计数样本提及率 vs 10 款竞品中位（与总览 100% 一致）；主题内负面浓度仅作辅助参考",
            "min_samples": MATRIX_MIN_SAMPLES,
            "dimensions": dims,
            "competitor_median": competitor_median,
            "rows": rows,
        },
        **filter_meta,
    }


def build_product_detail(
    product_id: str,
    products: Sequence[Mapping[str, Any]],
    voices: Sequence[Mapping[str, Any]],
    labels: Sequence[Mapping[str, Any]],
    themes: Sequence[Mapping[str, Any]],
    actions: Sequence[Mapping[str, Any]],
    *,
    include_vine: bool = False,
    window_days: Optional[int] = None,
    country_code: Optional[str] = None,
    source_domain: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    product = next((p for p in products if str(p["product_id"]) == product_id), None)
    if product is None:
        return None
    # Filter workspace voices for competitor benchmark context, AND compute product-only available_filters
    filtered_voices, _ = filter_voices(
        voices,
        include_vine=include_vine,
        window_days=window_days,
        country_code=country_code,
        source_domain=source_domain,
    )
    own_raw_voices = [v for v in voices if str(v.get("product_id")) == product_id]
    _, own_filter_meta = filter_voices(
        own_raw_voices,
        include_vine=include_vine,
        window_days=window_days,
        country_code=country_code,
        source_domain=source_domain,
    )
    idx = _Index(products, filtered_voices, labels, themes, actions)
    all_summaries = [idx.summary(p) for p in idx.products]
    s = next(sm for sm in all_summaries if sm["product_id"] == product_id)
    health = s["_health"]
    nps = s["_nps"]

    # Rankings & competitor medians across monitored products
    ranked_health = sorted(
        [sm for sm in all_summaries if sm["health_score"] is not None],
        key=lambda sm: (-float(sm["health_score"]), sm["product_id"]),
    )
    health_rank = next((i + 1 for i, sm in enumerate(ranked_health) if sm["product_id"] == product_id), None)
    ranked_rating = sorted(
        [sm for sm in all_summaries if sm["avg_rating"] is not None],
        key=lambda sm: (-float(sm["avg_rating"]), sm["product_id"]),
    )
    rating_rank = next((i + 1 for i, sm in enumerate(ranked_rating) if sm["product_id"] == product_id), None)
    comp_summaries = [sm for sm in all_summaries if not sm["is_own"] and sm["product_id"] != product_id]
    comp_ratings = [float(sm["avg_rating"]) for sm in comp_summaries if sm["avg_rating"] is not None]
    comp_rating_med = round(float(statistics.median(comp_ratings)), 2) if comp_ratings else None
    comp_nps_vals = [float(sm["nps_estimate"]) for sm in comp_summaries if sm["nps_estimate"] is not None]
    comp_nps_med = round(float(statistics.median(comp_nps_vals)), 1) if len(comp_nps_vals) >= 3 else None

    # Same-denominator competitor median mention rates (matches Overview & Matrix 100%)
    comp_overall_neg_map: Dict[str, List[float]] = defaultdict(list)
    comp_overall_pos_map: Dict[str, List[float]] = defaultdict(list)
    comp_ids = [sm["product_id"] for sm in comp_summaries]
    all_theme_ids_in_product = {str(t["theme_id"]) for t in s["_themes"]}
    for cpid in comp_ids:
        c_lbs = idx.labels_by_product.get(cpid, [])
        c_tot = len(c_lbs)
        if c_tot <= 0:
            continue
        c_neg_by_t: Counter = Counter(str(lb["theme_id"]) for lb in c_lbs if lb.get("sentiment") == "negative")
        c_pos_by_t: Counter = Counter(str(lb["theme_id"]) for lb in c_lbs if lb.get("sentiment") == "positive")
        for tid in all_theme_ids_in_product:
            comp_overall_neg_map[tid].append(_pct(c_neg_by_t.get(tid, 0) / c_tot))
            comp_overall_pos_map[tid].append(_pct(c_pos_by_t.get(tid, 0) / c_tot))

    label_meta_by_vid: Dict[str, Mapping[str, Any]] = {}
    neg_voices_by_theme: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for lb in idx.labels_by_product.get(product_id, []):
        vid = lb["voice_id"]
        label_meta_by_vid.setdefault(vid, lb)
        if vid in idx.voice_by_id and str(lb.get("sentiment") or "").lower() == "negative":
            neg_voices_by_theme[str(lb["theme_id"])].append(idx.voice_by_id[vid])
    product_voices = idx.voices_by_product.get(product_id, [])
    total_countable = len(idx.labels_by_product.get(product_id, []))
    unlabeled_count = sum(1 for v in product_voices if v["voice_id"] not in label_meta_by_vid)
    langs = Counter(str(v.get("source_lang") or "en") for v in product_voices)

    safety_tids = s.get("_safety_theme_ids") or set()
    recs = {r["theme_id"]: r["recommendation"] for r in (health or {}).get("theme_recommendations", [])}
    theme_rows = []
    for t in s["_themes"]:
        tid = str(t["theme_id"])
        is_safe = tid in _SAFETY_THEME_IDS or tid in safety_tids
        neg_c = int(t["negative_count"])
        pos_c = int(t["positive_count"])
        tot_c = int(t["total_count"])
        ov_neg_rate, ov_neg_lo, ov_neg_hi = wilson_ci(neg_c, total_countable)
        ov_pos_rate, ov_pos_lo, ov_pos_hi = wilson_ci(pos_c, total_countable)
        ov_neg_pct = _pct(ov_neg_rate) if total_countable > 0 else 0.0
        ov_pos_pct = _pct(ov_pos_rate) if total_countable > 0 else 0.0
        within_neg_pct = _pct(neg_c / tot_c) if tot_c > 0 else 0.0
        within_pos_pct = _pct(pos_c / tot_c) if tot_c > 0 else 0.0

        c_neg_list = comp_overall_neg_map.get(tid, [])
        c_pos_list = comp_overall_pos_map.get(tid, [])
        comp_med_neg = round(float(statistics.median(c_neg_list)), 2) if len(c_neg_list) >= 3 else None
        comp_med_pos = round(float(statistics.median(c_pos_list)), 2) if len(c_pos_list) >= 3 else None
        delta_neg = round(ov_neg_pct - comp_med_neg, 1) if comp_med_neg is not None else None
        delta_pos = round(ov_pos_pct - comp_med_pos, 1) if comp_med_pos is not None else None

        is_polarized = pos_c >= 2 and neg_c >= 2 and (min(pos_c, neg_c) / max(pos_c, neg_c)) >= 0.5
        if is_safe and neg_c > 0:
            risk_tier = "P0 立刻阻断"
        elif is_polarized:
            risk_tier = "两极分化观察"
        elif neg_c > 0 and (ov_neg_pct >= 10.0 or (delta_neg is not None and delta_neg >= 2.0)):
            risk_tier = "高优修补"
        elif neg_c > 0:
            risk_tier = "持续观察"
        else:
            risk_tier = "保持优势"

        theme_rows.append(
            {
                "theme_id": tid,
                "name": t["name"],
                "positive_label": positive_theme_label(tid, str(t["name"])),
                "neutral_label": neutral_theme_label(tid, str(t["name"])),
                "is_safety": is_safe,
                "is_polarized": is_polarized,
                "samples": tot_c,
                "total_countable": total_countable,
                "negative_count": neg_c,
                "positive_count": pos_c,
                "overall_neg_rate_pct": ov_neg_pct,
                "overall_neg_ci_pct": [_pct(ov_neg_lo), _pct(ov_neg_hi)],
                "overall_pos_rate_pct": ov_pos_pct,
                "overall_pos_ci_pct": [_pct(ov_pos_lo), _pct(ov_pos_hi)],
                "within_theme_neg_rate_pct": within_neg_pct,
                "within_theme_pos_rate_pct": within_pos_pct,
                "comp_median_overall_neg_pct": comp_med_neg,
                "comp_median_overall_pos_pct": comp_med_pos,
                "delta_vs_comp_neg_pp": delta_neg,
                "delta_vs_comp_pos_pp": delta_pos,
                # Keep compatibility fields aligned to primary overall caliber
                "negative_rate_pct": ov_neg_pct,
                "ci_pct": [_pct(ov_neg_lo), _pct(ov_neg_hi)],
                "positive_rate_pct": ov_pos_pct,
                "recommendation": risk_tier if neg_c > 0 else (recs.get(tid) or "保持优势"),
                "risk_tier": risk_tier,
                "sub_issues": _extract_sub_issues(
                    neg_voices_by_theme.get(tid, []),
                    sentiment="negative",
                    theme_id=tid,
                    limit=3,
                ),
            }
        )
    # Force P0 safety themes first, then by negative_count DESC, then samples DESC
    theme_rows.sort(
        key=lambda tr: (
            0 if (tr["is_safety"] and tr["negative_count"] > 0) else 1,
            -tr["negative_count"],
            -tr["samples"],
            tr["theme_id"],
        )
    )

    # Sort product quotes by latest date DESC by default (newest feedback first)
    ordered_product_voices = sorted(
        product_voices,
        key=lambda v: (
            str(v.get("occurred_at") or ""),
            str(v.get("voice_id") or ""),
        ),
        reverse=True,
    )
    enriched_quotes = []
    for v in ordered_product_voices[:80]:
        lb = label_meta_by_vid.get(v["voice_id"])
        tid = str(lb["theme_id"]) if lb else None
        sent = str(lb.get("sentiment")) if lb else None
        raw_tname = idx.theme_names.get(tid) if tid else None
        q = _quote(v, display_theme_for_sentiment(tid, raw_tname, sent))
        q["theme_id"] = tid
        q["theme_name_raw"] = raw_tname
        q["neutral_theme_name"] = neutral_theme_label(tid, raw_tname) if (tid and raw_tname) else None
        q["sentiment"] = sent
        q["is_safety"] = bool(
            (tid in _SAFETY_THEME_IDS or tid in safety_tids) and sent != "positive"
        )
        q["label_method"] = str(lb.get("label_method")) if lb else None
        q["country_code"] = v.get("country_code")
        enriched_quotes.append(q)

    # Weekly star-proxy NPS trend for Tab 4 (7 weeks, null for empty weeks)
    weekly_nps_trend: List[Dict[str, Any]] = []
    rated_dated = [
        (_parse_iso(v["occurred_at"]), int(round(float(v["rating"]))))
        for v in product_voices
        if v.get("occurred_at") and v.get("rating") is not None
    ]
    if rated_dated:
        max_dt = max(dt for dt, _ in rated_dated)
        for i in range(6, -1, -1):
            end_dt = max_dt - timedelta(days=i * 7)
            start_dt = end_dt - timedelta(days=7)
            wk_stars = [r for dt, r in rated_dated if start_dt < dt <= end_dt]
            if wk_stars:
                p5 = sum(1 for r in wk_stars if r == 5)
                d13 = sum(1 for r in wk_stars if r <= 3)
                wk_nps = round(((p5 - d13) / len(wk_stars)) * 100.0, 1)
                wk_avg = round(sum(wk_stars) / len(wk_stars), 2)
            else:
                wk_nps = None
                wk_avg = None
            weekly_nps_trend.append(
                {
                    "label": end_dt.strftime("%m/%d"),
                    "nps": wk_nps,
                    "avg_rating": wk_avg,
                    "samples": len(wk_stars),
                }
            )

    nps_view = None
    if nps:
        prom = s["_stars"][5]
        passives = s["_stars"][4]
        detr = s["_stars"][1] + s["_stars"][2] + s["_stars"][3]
        nps_est = nps["calibrated_nps"]
        nps_view = {
            "estimate": nps_est,
            "ci": [nps["ci_low"], nps["ci_high"]],
            "samples": nps["effective_n"],
            "promoters": prom,
            "passives": passives,
            "detractors": detr,
            "formula_cn": nps.get("formula_cn") or "5★ 推荐者占比 - (1~3★) 贬损者占比",
            "comp_median_nps": comp_nps_med,
            "nps_gap_vs_comp": round(nps_est - comp_nps_med, 1) if comp_nps_med is not None else None,
            "weekly_trend": weekly_nps_trend,
        }

    pub_s = _public(s)
    pub_s["health_rank"] = health_rank
    pub_s["total_ranked"] = len(ranked_health)
    pub_s["rating_rank"] = rating_rank
    pub_s["competitor_avg_rating_median"] = comp_rating_med

    return {
        "product": pub_s,
        "rating_distribution": {str(k): v for k, v in s["_stars"].items()},
        "one_star_gap": (health or {}).get("one_star_gap_impact"),
        "nps": nps_view,
        "themes": theme_rows,
        "unlabeled_count": unlabeled_count,
        "languages": [
            {"lang": k, "lang_cn": _LANG_CN.get(k, k), "samples": c}
            for k, c in sorted(langs.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "quotes": enriched_quotes,
        **own_filter_meta,
    }


def _is_safety_group(
    theme_info: Mapping[str, Any],
    voices_with_sentiment: Sequence[Tuple[Mapping[str, Any], str]],
    *,
    dedicated_safety_vids: Optional[Set[str]] = None,
    has_dedicated_safety_theme: bool = False,
) -> bool:
    """Safety themes come from theme metadata (P0 / safety catalog) or D20 safety keyword fallback.

    When a product already has dedicated safety themes (THM-PQ-01/02/03), co-labeled voices
    must NOT contaminate unrelated themes (e.g. value/refund/stockout) into fake P0 alerts.
    """
    tid = str(theme_info.get("theme_id") or "")
    risk = str(theme_info.get("risk_level") or "P2").upper()
    name_cn = str(theme_info.get("name_cn") or "")
    has_non_positive = any(sent != "positive" for _, sent in voices_with_sentiment)
    if has_non_positive and (tid in _SAFETY_THEME_IDS or risk == "P0" or "安全" in name_cn):
        return True
    if has_dedicated_safety_theme:
        return False
    covered = dedicated_safety_vids or set()
    for voice, sent in voices_with_sentiment:
        if sent == "positive":
            continue
        if str(voice.get("voice_id") or "") in covered:
            continue
        text = f"{voice.get('content_redacted') or ''} {voice.get('translated_zh') or ''}"
        if _P0_SAFETY_RE.search(text):
            return True
    return False


def _pick_multilingual_quotes(
    voices: Sequence[Mapping[str, Any]], *, prefer_positive: bool, limit: int = 6
) -> List[Mapping[str, Any]]:
    ordered = sorted(
        voices,
        key=lambda v: (
            -(float(v["rating"]) if v.get("rating") is not None else 3.0)
            if prefer_positive
            else (float(v["rating"]) if v.get("rating") is not None else 3.0),
            str(v.get("occurred_at") or ""),
            str(v.get("voice_id") or ""),
        ),
    )
    chosen: List[Mapping[str, Any]] = []
    seen_ids = set()
    seen_langs = set()
    # First pass picks one quote per language so top 2-3 quotes cover multilingual voices when present.
    for v in ordered:
        lang = str(v.get("source_lang") or "en").lower()
        if lang not in seen_langs:
            seen_langs.add(lang)
            seen_ids.add(v["voice_id"])
            chosen.append(v)
            if len(chosen) >= limit:
                return chosen
    for v in ordered:
        if v["voice_id"] not in seen_ids:
            seen_ids.add(v["voice_id"])
            chosen.append(v)
            if len(chosen) >= limit:
                break
    return chosen


def _recommended_expert(dept_owner: str, is_safety: bool, layer: str) -> str:
    if is_safety:
        return "产品安全与客诉响应专家"
    if layer == "opportunity":
        return _DEPT_EXPERT_OPP.get(dept_owner, "品牌增长与详情页专家")
    return _DEPT_EXPERT_URGENT.get(dept_owner, "品控与产品改良专家")


def _role_order(dept_owner: str, is_safety: bool, tie_rank: int) -> Dict[str, int]:
    if is_safety:
        return {role: 0 for role in _ROLES}
    order: Dict[str, int] = {}
    for role in _ROLES:
        pri = _ROLE_DEPT_PRIORITY[role]
        dept_rank = pri.index(dept_owner) if dept_owner in pri else len(pri)
        order[role] = (dept_rank + 1) * 100 + tie_rank
    return order


# Theme x Role bespoke guidance (layer, theme_id) -> 5 role-tailored actions without repeating theme titles or rates.
_THEME_ROLE_NOTES: Dict[Tuple[str, str], Dict[str, str]] = {
    ("urgent", "THM-PQ-01"): {
        "老板": "触及安全红线，建议立即交给产品安全与客诉响应专家排查涉事批次并启动高危客诉预案。",
        "产品": "优先排查 USB-C 接口发热、温控保护阈值与充电线束来料公差，尽快锁定硬件根因。",
        "品牌": "建议提前准备透明安全声明与主动关怀换新方案，防止安全舆情向站外社媒扩散。",
        "运营": "发烫安全差评直接威胁类目审核与上架状态，需紧盯高危退货与一星异动。",
        "客服": "建议置顶发烫类高敏客诉响应 SOP，优先安排原单退款或换新并回收故障样机。",
    },
    ("urgent", "THM-PQ-10"): {
        "老板": "一星差评集中且影响复购口碑，建议交由品控与产品改良专家排查密封圈批次与装配公差。",
        "产品": "重点复测瓶盖硅胶垫圈在反复加热与倒置晃动下的形变与回弹衰减，评估升级双道密封。",
        "品牌": "漏液直接破坏外出喂奶的安心感心智，批次改良落地后建议持续回看 21 天口碑修复。",
        "运营": "建议在详情页与附图补充「旋紧对齐刻度与密封圈复位」演示，减少误装造成的漏水退货。",
        "客服": "针对漏水进线优先核对是否垫圈错位，沉淀图文自检指引并备好密封圈配件补发流程。",
    },
    ("urgent", "THM-PQ-05"): {
        "老板": "温控显示与实际水温偏差直接触发整机退货，建议交由产品研发与体验改良专家排查控温模块。",
        "产品": "重点核查德站与美站返修件的温感探头校准曲线与加热片功率衰减，定位「显温正常但奶凉」共因。",
        "品牌": "精准恒温是温奶器核心心智，建议改良固件或探头后以第三方实测控温精度重建信任。",
        "运营": "在 A+ 与说明书补充不同奶量与初始水温的预计加热时长对照表，降低预期落差差评。",
        "客服": "多语种反馈温控异常时先引导复测常温水加热流程，确认故障即走快速换新减少差评升级。",
    },
    ("urgent", "THM-PQ-07"): {
        "老板": "掉电与充不进电问题正稀释长续航卖点，建议交由产品研发与体验改良专家核查电芯与充电板批次。",
        "产品": "拆检异常退货件的锂电保护板、快充协议兼容性与循环衰减曲线，排查低温环境掉电。",
        "品牌": "需防止续航个体不良反噬外出便携口碑，建议同步强化充电适配器兼容说明。",
        "运营": "在五点与包装卡醒目标注建议使用的 5V/2A 充电头规格，减少因快充头不匹配引发的差评。",
        "客服": "收到无法充电客诉先核对充电头功率与线材状态，提供 1 分钟复位指引降低无效退货。",
    },
    ("urgent", "THM-UD-06"): {
        "老板": "奶瓶口径不适配导致高比例「买错即退」，建议交由产品研发与体验改良专家补齐主流转接环清单。",
        "产品": "盘点美德日三站主流宽口与玻璃奶瓶螺纹规格，优化随箱转接环公差与防滑咬合度。",
        "品牌": "把「主流奶瓶一机通配」升级为清晰视觉识别，减少新手爸妈选购顾虑。",
        "运营": "在主图附图与 A+ 首屏上线「适配奶瓶品牌对照表」，下单前拦截口径不符订单以压降退货率。",
        "客服": "建立主流奶瓶型号—转接环快速查询表，售前秒回适配口径、售后支持单寄转接环止损。",
    },
    ("opportunity", "THM-UD-08"): {
        "老板": "主打车载与外出携带场景做成首页核心差异化卖点，交由商品卖点与内容策划专家放大转化。",
        "产品": "轻巧机身与收纳体验已领先竞品一代，下一代迭代需守住体积重量上限并优化防尘收纳。",
        "品牌": "围绕「车载外出随手暖奶」打造多语种场景短视频与对比种草，抢占外出便携心智第一。",
        "运营": "把车载与旅行实拍图前置至主图第 2 张与 A+ 对比表，针对竞品笨重短板直击点击转化。",
        "客服": "售前被问及外出携带或登机收纳时，主动分享多国买家车载实测好评促成下单。",
    },
    ("opportunity", "THM-PQ-07"): {
        "老板": "针对竞品充电痛点强化夜奶长续航实测背书，交由商品卖点与内容策划专家抢占夜间喂养人群。",
        "产品": "单次满电可连续撑住三次夜奶，建议保留当前电芯方案并将续航实测曲线固化为出厂验收基准。",
        "品牌": "以「整夜三次喂奶免插电」切入新手爸妈夜奶焦虑场景，打造高记忆度续航口碑标签。",
        "运营": "在五点描述首行与主图角标突出「整夜 3 次夜奶不断电」，承接长续航高意向搜索词转化。",
        "客服": "买家咨询外出无插座续航时长时，直接给出夜奶实测次数并附充放电保养贴士增强信心。",
    },
    ("opportunity", "THM-ME-10"): {
        "老板": "买家自发复购与推荐势能强，建议交由品牌增长与详情页专家沉淀为站内信任背书与转介绍抓手。",
        "产品": "拆解高赞原话里的「超出预期」体验细节，沉淀为下一代新品定义的必保体验基线。",
        "品牌": "提炼跨站点真实推荐金句用于社媒证言、品牌故事与达人种草脚本，放大自然口碑复利。",
        "运营": "精选高星买家实拍与推荐语置入 A+ 底部信任模块，拉升犹豫访客的加购转化率。",
        "客服": "对售后回访中高度满意的买家，礼貌引导补充真实使用图文反馈以稳固整体星级底座。",
    },
}


def _role_notes(
    *,
    theme_id: str = "",
    theme_name: str,
    product_title: str,
    layer: str,
    is_safety: bool,
    insufficient: bool,
    numerator: int,
    denominator: int,
    rate_pct: Optional[float],
    handoff_target: str,
    is_comp_counter: bool = False,
    one_star_high: bool = False,
    worse_than_comp: bool = False,
    sub_issues: Sequence[Mapping[str, Any]] = (),
) -> Dict[str, str]:
    """Concise, theme-specific action guidance per role (zero copy-paste templates across cards)."""
    if insufficient and not is_safety:
        return {
            "老板": f"当前「{theme_name}」仅收集 {numerator} 条声音，暂不按占比定级，建议先抽阅原话定性。",
            "产品": f"样本尚不足（{numerator}/{denominator}），建议逐条核对原话细节再决定是否立项排障。",
            "品牌": f"相关反馈条数偏少（{numerator} 条），建议持续观察是否形成跨站点口碑趋势。",
            "运营": f"当前样本量不足以判定转化影响，建议持续监测近 21 天新增原话。",
            "客服": f"样本较少（{numerator} 条），建议先按个案快速跟进并标记是否重复进线。",
        }

    custom = _THEME_ROLE_NOTES.get((layer, str(theme_id)))
    if custom:
        return dict(custom)

    if is_safety:
        return {
            "老板": f"触及安全红线，建议立即交给{handoff_target}排查批次并启动客诉响应预案。",
            "产品": "优先核查涉事批次的结构件、电气温控与来料公差，尽快锁定根因。",
            "品牌": "建议提前准备透明关怀与换新说明，防止风险在站外口碑扩散。",
            "运营": "安全反馈直接威胁星级与上架状态，需紧盯退货与差评异动。",
            "客服": "建议立即统一安抚与优先换新指引，缩短高敏客诉响应时长。",
        }

    specific_sub = next(
        (str(s["label"]) for s in sub_issues if s.get("label") and not str(s["label"]).startswith("其他")),
        None,
    )
    sub_hint = specific_sub or theme_name
    if layer == "opportunity":
        if is_comp_counter:
            return {
                "老板": f"围绕「{sub_hint}」本品占优而竞品差评集中，建议交由{handoff_target}做成核心对比卖点。",
                "产品": f"「{sub_hint}」已拉开竞品代差，下一代迭代建议守住体验基线并放大差异化。",
                "品牌": f"竞品痛点正好反衬本品在「{sub_hint}」的优势，适合提炼为对比种草与社媒素材。",
                "运营": f"建议交给{handoff_target}，把「{sub_hint}」实测对比前置到主图与五点首行。",
                "客服": f"售前答疑涉及「{sub_hint}」时，可主动引用真实对比口碑回应顾虑。",
            }
        return {
            "老板": f"买家对「{sub_hint}」主动认可度高，适合交由{handoff_target}放大为转化抓手。",
            "产品": f"用户持续肯定「{sub_hint}」，下一代迭代建议保留并进一步打磨该体验亮点。",
            "品牌": f"围绕「{sub_hint}」的多语种真实好评具备传播力，适合提炼进品牌证言与种草话术。",
            "运营": f"建议交给{handoff_target}，将「{sub_hint}」前置至主图首屏与广告标题测试点击率。",
            "客服": f"售前咨询中可引用「{sub_hint}」真实好评增强购买信心。",
        }
    lead = (
        "高频一星差评且劣于竞品中位"
        if (one_star_high and worse_than_comp)
        else "一星差评占比偏高"
        if one_star_high
        else "负面表现明显弱于竞品中位"
        if worse_than_comp
        else "同类负面反馈持续集中"
    )
    return {
        "老板": f"围绕「{sub_hint}」{lead}，建议优先交由{handoff_target}排查根因并尽快止损。",
        "产品": f"聚焦「{sub_hint}」{lead}，建议进入抽屉核验多语种原话定位共性缺陷。",
        "品牌": f"「{sub_hint}」拉低开箱与复购口碑，修复落地后可在效果回看持续追踪 21 天变化。",
        "运营": f"建议围绕「{sub_hint}」在详情页与附图提前管理使用预期，压降无故障退货。",
        "客服": f"建议针对「{sub_hint}」沉淀标准排查步骤与安抚话术，降低同类重复进线率。",
    }


def _period_delta(
    product_labels: Sequence[Tuple[Mapping[str, Any], Mapping[str, Any]]],
    theme_id: str,
    target_sentiment: str,
    *,
    insufficient: bool,
    window_days: int = 21,
) -> Tuple[Optional[float], str, str, Dict[str, Any]]:
    meta: Dict[str, Any] = {
        "delta_window_days": window_days,
        "delta_window_label": "",
        "delta_current_numerator": None,
        "delta_current_denominator": None,
        "delta_current_rate_pct": None,
        "delta_detail": "",
    }
    if insufficient:
        return None, "样本不足", "样本不足，暂不计算环比", meta
    dated: List[Tuple[Any, Mapping[str, Any], Mapping[str, Any]]] = []
    for lb, v in product_labels:
        raw_ts = v.get("occurred_at")
        if raw_ts:
            dated.append((_parse_iso(raw_ts), lb, v))
    if not dated:
        return None, "暂无上期对照", "缺少评价时间，暂不计算环比", meta
    max_dt = max(dt for dt, _, _ in dated)
    cur_start = max_dt - timedelta(days=window_days)
    prev_start = max_dt - timedelta(days=window_days * 2)

    cur_total = prev_total = cur_num = prev_num = 0
    for dt, lb, _ in dated:
        if dt > cur_start:
            cur_total += 1
            if str(lb["theme_id"]) == theme_id and str(lb.get("sentiment")) == target_sentiment:
                cur_num += 1
        elif dt > prev_start:
            prev_total += 1
            if str(lb["theme_id"]) == theme_id and str(lb.get("sentiment")) == target_sentiment:
                prev_num += 1

    if cur_total == 0 or prev_total == 0:
        return None, "暂无上期对照", "上一周期无样本，暂不计算环比", meta
    cur_rate = (cur_num / cur_total) * 100.0
    prev_rate = (prev_num / prev_total) * 100.0
    delta_pp = round(cur_rate - prev_rate, 2)
    delta_text = f"{delta_pp:+.2f}pp" if delta_pp != 0 else "0.00pp"
    baseline_text = f"近 {window_days} 天 {cur_rate:.2f}%（{cur_num}/{cur_total}）对比前 {window_days} 天 {prev_rate:.2f}%（{prev_num}/{prev_total}）"
    meta = {
        "delta_window_days": window_days,
        "delta_window_label": f"近 {window_days} 天环比",
        "delta_current_numerator": cur_num,
        "delta_current_denominator": cur_total,
        "delta_current_rate_pct": round(cur_rate, 2),
        "delta_detail": baseline_text,
    }
    return delta_pp, delta_text, baseline_text, meta


def _format_finding_quote(
    v: Mapping[str, Any], theme_name: str, product: Mapping[str, Any]
) -> Dict[str, Any]:
    q = _quote(v, theme_name)
    lang_upper = str(q["lang"]).upper()
    platform_raw = str(v.get("platform") or "amazon").lower()
    country = str(v.get("country_code") or "").upper()
    platform_label = _PLATFORM_CN.get(platform_raw, platform_raw.title())
    if country:
        platform_label = f"{platform_label} {country}"
    q["lang_code"] = lang_upper
    q["lang_label"] = f"{q['lang_cn']} ({country})" if country else q["lang_cn"]
    q["platform_label"] = platform_label
    q["product_id"] = product["product_id"]
    q["product_title"] = product["title"]
    q["sku"] = product["external_sku_or_asin"]
    return q


def _weekly_trend_12w(
    product_labels: Sequence[Tuple[Mapping[str, Any], Mapping[str, Any]]],
    theme_id: str,
    target_sentiment: str,
    *,
    weeks: int = 12,
) -> List[Dict[str, Any]]:
    """Compute real 12-week weekly series ending at the product's latest voice timestamp."""
    dated: List[Tuple[Any, Mapping[str, Any]]] = []
    for lb, v in product_labels:
        raw_ts = v.get("occurred_at")
        if raw_ts:
            dated.append((_parse_iso(raw_ts), lb))
    if not dated:
        return []
    max_dt = max(dt for dt, _ in dated)
    # Align 12 consecutive 7-day buckets ending at max_dt
    series: List[Dict[str, Any]] = []
    for i in range(weeks - 1, -1, -1):
        end_dt = max_dt - timedelta(days=i * 7)
        start_dt = end_dt - timedelta(days=7)
        den = 0
        num = 0
        for dt, lb in dated:
            if start_dt < dt <= end_dt:
                den += 1
                if str(lb["theme_id"]) == theme_id and str(lb.get("sentiment")) == target_sentiment:
                    num += 1
        rate = round((num / den) * 100.0, 1) if den > 0 else 0.0
        series.append(
            {
                "label": end_dt.strftime("%m/%d"),
                "numerator": num,
                "denominator": den,
                "rate_pct": rate,
            }
        )
    return series


def _counter_quotes(
    theme_items: Sequence[Tuple[Mapping[str, Any], Mapping[str, Any]]],
    product_labels: Sequence[Tuple[Mapping[str, Any], Mapping[str, Any]]],
    *,
    target_sentiment: str,
    theme_names: Mapping[str, str],
    product: Mapping[str, Any],
    limit: int = 3,
) -> List[Dict[str, Any]]:
    """Collect real opposing-sentiment quotes (same theme first, then same product) for balanced review."""
    want_positive = target_sentiment == "negative"
    opposing_sents = {"positive"} if want_positive else {"negative", "neutral"}
    same_theme_voices = [v for lb, v in theme_items if str(lb.get("sentiment")) in opposing_sents]
    out: List[Dict[str, Any]] = []
    seen_ids = set()
    for v in _pick_multilingual_quotes(same_theme_voices, prefer_positive=want_positive, limit=limit):
        seen_ids.add(v["voice_id"])
        tid = next((str(lb["theme_id"]) for lb, vv in theme_items if vv["voice_id"] == v["voice_id"]), "")
        q = _format_finding_quote(v, theme_names.get(tid, "同主题"), product)
        q["relation_note"] = "同主题相反看法"
        out.append(q)
    if len(out) < limit:
        other_pairs = [
            (lb, v)
            for lb, v in product_labels
            if v["voice_id"] not in seen_ids and str(lb.get("sentiment")) in opposing_sents
        ]
        other_voices = [v for _, v in other_pairs]
        theme_by_vid = {v["voice_id"]: str(lb["theme_id"]) for lb, v in other_pairs}
        for v in _pick_multilingual_quotes(other_voices, prefer_positive=want_positive, limit=limit - len(out)):
            seen_ids.add(v["voice_id"])
            tname = theme_names.get(theme_by_vid.get(v["voice_id"], ""), "同商品其他主题")
            q = _format_finding_quote(v, tname, product)
            q["relation_note"] = f"同商品相反体验 · {tname}"
            out.append(q)
    return out


def _source_breakdown(voices: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    counts: Counter = Counter(str(v.get("source_domain") or "review") for v in voices)
    return [
        {"domain": dom, "label_cn": _DOMAIN_CN.get(dom, dom), "count": cnt}
        for dom, cnt in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]


def _finding_workflow_state(
    actions: Sequence[Mapping[str, Any]],
    product_id: str,
    theme_id: str,
    *,
    layer: str = "urgent",
    finding_id: Optional[str] = None,
    confirmed_keys: Optional[Set[str]] = None,
) -> Tuple[int, Optional[str], bool, str, Optional[Dict[str, Any]]]:
    """Map real action_items (aligned to CR-10 effect_review statuses) + persisted confirm_cause to 4 steps + handoff state."""
    confirmed = False
    if confirmed_keys:
        if (finding_id and finding_id in confirmed_keys) or f"{product_id}:{theme_id}" in confirmed_keys or theme_id in confirmed_keys:
            confirmed = True

    want_opp = layer == "opportunity"
    matched = [
        a
        for a in actions
        if str(a.get("product_id")) == product_id
        and str(a.get("theme_id") or "") == theme_id
        and (
            (str(a.get("item_type") or "") == "action")
            if want_opp
            else (str(a.get("item_type") or "") != "action")
        )
    ]
    if not matched:
        return ((2, "已确认原因", True, "none", None) if confirmed else (1, None, False, "none", None))

    # Pick the latest active action (or most recent closed/improved action if none active)
    ordered = sorted(matched, key=lambda a: str(a.get("created_at") or ""), reverse=True)
    active = next((a for a in ordered if str(a.get("status") or "") not in ("closed", "improved")), None)
    primary = active or ordered[0]
    p_status = str(primary.get("status") or "pending_handoff")
    p_status_cn = STATUS_CN_MAP.get(p_status, "已交给专家")
    active_meta = {
        "action_id": str(primary.get("action_id") or ""),
        "status": p_status,
        "status_cn": p_status_cn,
        "created_at": str(primary.get("created_at") or ""),
        "launched_at": primary.get("launched_at"),
        "title": str(primary.get("title") or ""),
    }

    handoff_state = "in_progress" if active is not None else "closed_improved"
    step4_order = ("relapsed", "improved", "ineffective", "uncertain", "launched_waiting", "closed")
    statuses = [str(a.get("status") or "") for a in matched]
    for st in step4_order:
        if st in statuses:
            return 4, STATUS_CN_MAP.get(st, "口碑回看中"), True, handoff_state, active_meta
    for st in ("app_in_progress", "pending_handoff"):
        if st in statuses:
            return 3, STATUS_CN_MAP.get(st, "已交给专家"), True, handoff_state, active_meta
    return 3, "已交给专家", True, handoff_state, active_meta


def build_kpi_pulse(
    products: Sequence[Mapping[str, Any]],
    voices: Sequence[Mapping[str, Any]],
    labels: Sequence[Mapping[str, Any]],
    themes: Sequence[Mapping[str, Any]],
    actions: Sequence[Mapping[str, Any]],
    *,
    findings: Sequence[Mapping[str, Any]] = (),
) -> Dict[str, Any]:
    """Build 4-tile executive health pulse for the Overview cockpit."""
    idx = _Index(products, voices, labels, themes, actions)
    own_products = [p for p in idx.products if int(p["is_own_product"]) == 1]
    comp_products = [p for p in idx.products if int(p["is_own_product"]) == 0]
    own_summaries = [idx.summary(p) for p in own_products]
    comp_summaries = [idx.summary(p) for p in comp_products]

    own_ratings = [float(s["avg_rating"]) for s in own_summaries if s["avg_rating"] is not None]
    own_healths = [float(s["health_score"]) for s in own_summaries if s["health_score"] is not None]
    own_nps_vals = [float(s["nps_estimate"]) for s in own_summaries if s["nps_estimate"] is not None]
    comp_nps_vals = [float(s["nps_estimate"]) for s in comp_summaries if s["nps_estimate"] is not None]

    own_avg_rating = round(sum(own_ratings) / len(own_ratings), 2) if own_ratings else None
    own_health_score = round(sum(own_healths) / len(own_healths), 1) if own_healths else None
    own_nps = round(sum(own_nps_vals) / len(own_nps_vals), 1) if own_nps_vals else None
    comp_nps_med = round(float(statistics.median(comp_nps_vals)), 1) if len(comp_nps_vals) >= 3 else None
    nps_gap = round(own_nps - comp_nps_med, 1) if (own_nps is not None and comp_nps_med is not None) else None

    # 30-day rating delta on own voices
    own_ids = {str(p["product_id"]) for p in own_products}
    dated_own = [
        (_parse_iso(v["occurred_at"]), float(v["rating"]))
        for v in voices
        if str(v.get("product_id")) in own_ids and v.get("occurred_at") and v.get("rating") is not None
    ]
    rating_delta_30d: Optional[float] = None
    if dated_own:
        max_dt = max(dt for dt, _ in dated_own)
        cur = [r for dt, r in dated_own if dt > max_dt - timedelta(days=30)]
        prev = [r for dt, r in dated_own if max_dt - timedelta(days=60) < dt <= max_dt - timedelta(days=30)]
        if cur and prev:
            rating_delta_30d = round((sum(cur) / len(cur)) - (sum(prev) / len(prev)), 2)

    p0_safety_count = sum(1 for f in findings if f.get("layer") == "urgent" and f.get("is_safety"))
    urgent_count = sum(1 for f in findings if f.get("layer") == "urgent")
    active_actions = sum(1 for a in actions if str(a.get("status") or "") not in ("closed", "improved"))
    improved_actions = sum(1 for a in actions if str(a.get("status") or "") == "improved")
    relapsed_actions = sum(1 for a in actions if str(a.get("status") or "") == "relapsed" or int(a.get("is_relapsed") or 0) == 1)
    launched_actions = sum(
        1
        for a in actions
        if a.get("launched_at")
        or str(a.get("status") or "") in ("launched_waiting", "improved", "ineffective", "uncertain", "relapsed", "closed")
    )

    return {
        "own_avg_rating": own_avg_rating,
        "rating_delta_30d": rating_delta_30d,
        "own_health_score": own_health_score,
        "p0_safety_count": p0_safety_count,
        "urgent_count": urgent_count,
        "own_nps_estimate": own_nps,
        "competitor_nps_median": comp_nps_med,
        "nps_gap_vs_comp": nps_gap,
        "active_actions_count": active_actions,
        "launched_actions_count": launched_actions,
        "improved_actions_count": improved_actions,
        "relapsed_actions_count": relapsed_actions,
        "total_actions_count": len(actions),
    }


# Sub-issue / selling-point extraction rules strictly separated by sentiment polarity
# and scoped by theme_id so cross-theme or opposite-polarity labels can never leak.
_NEGATIVE_SUB_ISSUE_RULES: Tuple[Tuple[str, re.Pattern, frozenset], ...] = (
    (
        "接口 / 充电发烫",
        re.compile(r"(overheat\w*|warm\s+cable|usb-?c|very\s+hot|\bhot\b|发烫|过热|冒烟|\bsmoke\b|\bburnt?\b|烫手|灼热)", re.I),
        frozenset({"THM-PQ-01", "THM-PQ-02", "THM-PQ-03", "THM-PQ-04"}),
    ),
    (
        "密封圈漏水 / 渗漏",
        re.compile(r"(\bleak\w*|\bseal\b|\bgasket\b|\bdrip\w*|\bspill\w*|漏水|渗漏|密封|洒)", re.I),
        frozenset({"THM-PQ-10", "THM-PQ-08", "THM-PQ-09"}),
    ),
    (
        "温控偏差 / 加热偏慢",
        re.compile(r"(\bcold\b|\btemp\w*|37|\bslow\b|\bheat\w*|\bwarm\b|显示|偏凉|加热慢|温度|不准|ten\s+minutes)", re.I),
        frozenset({"THM-PQ-05", "THM-PQ-06"}),
    ),
    (
        "转接环 / 奶瓶不适配",
        re.compile(r"(\badapter\b|wide-?neck|\bfit\b|glass\s+bottle|glasflaschen|passt\s+nicht|转接环|不适配|宽口|玻璃奶瓶)", re.I),
        frozenset({"THM-UD-06", "THM-PQ-10"}),
    ),
    (
        "电池续航 / 充电故障",
        re.compile(r"(\bbattery\b|\bdrain\w*|\bpower\b|recharg\w*|充電の持ち|续航|电量|充不进|掉电)", re.I),
        frozenset({"THM-PQ-07"}),
    ),
    (
        "包装破损 / 运输防护不足",
        re.compile(r"(verpackung|beschädigt|\bdamag\w*|\bcrush\w*|\bbox\b|包装|破损|压扁)", re.I),
        frozenset({"THM-LP-01", "THM-LP-02", "THM-LP-03"}),
    ),
    (
        "屏幕 / 按键交互不便",
        re.compile(r"(\bdisplay\b|\bscreen\b|\bbutton\b|hard\s+to\s+read|屏幕|按键|看不清)", re.I),
        frozenset({"THM-UD-04", "THM-UD-05"}),
    ),
    (
        "材质单薄 / 做工瑕疵",
        re.compile(r"(\bplastic\b|\bcheap\b|\bthin\b|\bflimsy\b|\bcrack\w*|塑料|单薄|做工|廉价)", re.I),
        frozenset({"THM-PQ-08", "THM-PQ-09", "THM-PQ-11"}),
    ),
    (
        "清洗不便 / 异味残留",
        re.compile(r"(\bclean\w*|\bwash\w*|\bsmell\w*|\bodor\b|\bmold\b|清洗|异味|难洗|发霉)", re.I),
        frozenset({"THM-UD-07", "THM-PQ-12"}),
    ),
)

_POSITIVE_SUB_SELLING_POINT_RULES: Tuple[Tuple[str, re.Pattern, frozenset], ...] = (
    (
        "便携小巧 / 外出夜奶省心",
        re.compile(r"(\bcompact\b|\btravel\b|\blight\w*|\bcar\s+ride\b|\bportable\b|unterwegs|旅行バッグ|軽くて|轻便|旅行|便携|夜奶|车载|外出)", re.I),
        frozenset({"THM-UD-08", "THM-ME-10"}),
    ),
    (
        "续航持久 / 多次夜奶不断电",
        re.compile(r"(\bbattery\b|without\s+recharging|\blasted\b|night\s+feeds|不充电|撑过|续航|电量)", re.I),
        frozenset({"THM-PQ-07"}),
    ),
    (
        "恒温稳定 / 喂奶轻松",
        re.compile(r"(\baccurate\b|\bfast\b|\bquick\b|right\s+temp|zuverlässig\s+warm|温度が安定|精准|恒温|温度稳定|稳定保温|升温快|夜间喂奶轻松)", re.I),
        frozenset({"THM-ME-10", "THM-UD-08", "THM-PQ-05"}),
    ),
    (
        "密封防漏 / 放包安心",
        re.compile(r"(no\s+leak|leak-?proof|tight\s+seal|不漏|防漏|密封好)", re.I),
        frozenset({"THM-PQ-10"}),
    ),
    (
        "材质安心 / 易于清洗",
        re.compile(r"(easy\s+to\s+clean|bpa-?free|safe\s+material|好清洗|易洗|材质安心)", re.I),
        frozenset({"THM-UD-07", "THM-PQ-08"}),
    ),
)


def _extract_sub_issues(
    voices: Sequence[Mapping[str, Any]],
    *,
    sentiment: str = "negative",
    theme_id: Optional[str] = None,
    limit: int = 3,
) -> List[Dict[str, Any]]:
    """Deterministically group concrete sub-issues (negative) or selling points (positive)
    strictly filtered by sentiment polarity and current theme_id."""
    is_positive = str(sentiment or "").lower() == "positive"
    rule_pool = _POSITIVE_SUB_SELLING_POINT_RULES if is_positive else _NEGATIVE_SUB_ISSUE_RULES
    scoped_rules = [r for r in rule_pool if theme_id and theme_id in r[2]]
    active_rules = scoped_rules if scoped_rules else list(rule_pool)
    fallback_label = "其他正向卖点反馈" if is_positive else "其他具体问题反馈"

    counts: Counter = Counter()
    for v in voices:
        blob = f"{v.get('content_redacted') or ''} {v.get('translated_zh') or ''}"
        matched = False
        for label, pat, _ in active_rules:
            if pat.search(blob):
                counts[label] += 1
                matched = True
        if not matched and blob.strip():
            counts[fallback_label] += 1
    return [
        {"label": lbl, "count": cnt}
        for lbl, cnt in counts.most_common(limit)
        if cnt > 0
    ]


def _competitor_theme_baselines(idx: _Index) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Tuple[int, float]]]:
    """Compute competitor baselines:
    1) Within-theme negative rate median (PRD: >= 3 qualifying competitors with >= 3 theme mentions) for pain counter-attack;
    2) Same-denominator overall negative mention rate median (neg / competitor_total_labels) across all competitors with labels,
       so Layer-1 risk card comparisons match own product's overall rate_pct denominator 100% apples-to-apples.
    """
    comp_products = [p for p in idx.products if int(p["is_own_product"]) == 0]
    prod_by_id = {str(p["product_id"]): p for p in comp_products}
    comp_rates: Dict[str, List[float]] = defaultdict(list)
    comp_neg_voices: Dict[str, List[Tuple[Mapping[str, Any], Mapping[str, Any]]]] = defaultdict(list)
    comp_prod_totals: Dict[str, int] = {}
    comp_prod_theme_neg: Dict[str, Counter] = {}
    all_seen_themes: Set[str] = set()

    for p in comp_products:
        pid = str(p["product_id"])
        prod_lbs = [lb for lb in idx.labels_by_product.get(pid, []) if lb["voice_id"] in idx.voice_by_id]
        if prod_lbs:
            comp_prod_totals[pid] = len(prod_lbs)
            comp_prod_theme_neg[pid] = Counter()
        by_t: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
        for lb in prod_lbs:
            tid = str(lb["theme_id"])
            all_seen_themes.add(tid)
            by_t[tid].append(lb)
            if str(lb.get("sentiment")) == "negative":
                comp_prod_theme_neg[pid][tid] += 1
        for tid, lbs in by_t.items():
            if len(lbs) >= MATRIX_MIN_SAMPLES:
                neg = sum(1 for lb in lbs if str(lb.get("sentiment")) == "negative")
                comp_rates[tid].append(_pct(neg / len(lbs)))
            for lb in lbs:
                if str(lb.get("sentiment")) == "negative":
                    comp_neg_voices[tid].append((idx.voice_by_id[lb["voice_id"]], prod_by_id[pid]))

    # Include themes present on own products too so 0.00% competitor medians are computed accurately.
    for p in idx.products:
        for lb in idx.labels_by_product.get(str(p["product_id"]), []):
            all_seen_themes.add(str(lb["theme_id"]))

    mention_medians: Dict[str, Tuple[int, float]] = {}
    if len(comp_prod_totals) >= 3:
        n_comp = len(comp_prod_totals)
        for tid in all_seen_themes:
            shares = [
                _pct(comp_prod_theme_neg[pid].get(tid, 0) / tot)
                for pid, tot in comp_prod_totals.items()
                if tot > 0
            ]
            mention_medians[tid] = (n_comp, round(float(statistics.median(shares)), 2))

    baselines: Dict[str, Dict[str, Any]] = {}
    for tid, rates in comp_rates.items():
        if len(rates) < 3:
            continue
        tname = idx.theme_names.get(tid, "未命名主题")
        pain_pairs = comp_neg_voices.get(tid, [])
        pain_voices = [v for v, _ in pain_pairs]
        prod_for_vid = {v["voice_id"]: prod for v, prod in pain_pairs}
        picked = _pick_multilingual_quotes(pain_voices, prefer_positive=False, limit=3)
        baselines[tid] = {
            "theme_id": tid,
            "theme_name": tname,
            "competitor_count": len(rates),
            "median_negative_rate_pct": round(float(statistics.median(rates)), 2),
            "median_neg_mention_rate_pct": mention_medians[tid][1] if tid in mention_medians else None,
            "pain_count": len(pain_pairs),
            "pain_quotes": [_format_finding_quote(v, tname, prod_for_vid[v["voice_id"]]) for v in picked],
        }
    return baselines, mention_medians


def build_effect_attribution_series(
    products: Sequence[Mapping[str, Any]],
    voices: Sequence[Mapping[str, Any]],
    labels: Sequence[Mapping[str, Any]],
    actions: Sequence[Mapping[str, Any]],
    *,
    weeks: int = 7,
) -> Dict[str, Any]:
    """Build real weekly reputation trend series (own vs competitor control).

    Empty weeks return None (never mean-imputed) so charts honestly display data gaps.
    """
    own_ids = {str(p["product_id"]) for p in products if int(p["is_own_product"]) == 1}
    comp_ids = {str(p["product_id"]) for p in products if int(p["is_own_product"]) == 0}
    countable = countable_labels(labels)
    sent_by_vid = {str(lb["voice_id"]): str(lb.get("sentiment") or "neutral") for lb in countable}

    dated_voices = []
    for v in voices:
        if v.get("occurred_at") and (v.get("rating") is not None or str(v["voice_id"]) in sent_by_vid):
            dated_voices.append((_parse_iso(v["occurred_at"]), v))

    if not dated_voices:
        return {
            "has_live_series": False,
            "has_intervention": False,
            "metric_name_cn": "正面口碑占比",
            "control_label_cn": "10 款竞品中位",
            "own_samples": 0,
            "control_samples": 0,
            "own_positive_pct": None,
            "control_positive_pct": None,
            "own_nps_estimate": None,
            "comp_nps_median": None,
            "series": [],
        }

    max_dt = max(dt for dt, _ in dated_voices)
    launched_dts = [_parse_iso(a["launched_at"]) for a in actions if a.get("launched_at")]
    intervention_dt = min(launched_dts) if launched_dts else None

    def _is_positive(v: Mapping[str, Any]) -> bool:
        sent = sent_by_vid.get(str(v["voice_id"]))
        if sent is not None:
            return sent == "positive"
        return v.get("rating") is not None and float(v["rating"]) >= 4.0

    # Apples-to-apples primary metric: positive voice share (% of countable voices) vs 10-competitor MEDIAN
    own_dated = [(dt, v) for dt, v in dated_voices if str(v["product_id"]) in own_ids]
    comp_dated = [(dt, v) for dt, v in dated_voices if str(v["product_id"]) in comp_ids]
    own_pos_pct = round(sum(1 for _, v in own_dated if _is_positive(v)) / len(own_dated) * 100.0, 1) if own_dated else None

    comp_pos_by_prod: List[float] = []
    for cpid in sorted(comp_ids):
        c_vs = [v for _, v in comp_dated if str(v["product_id"]) == cpid]
        if c_vs:
            comp_pos_by_prod.append(round(sum(1 for v in c_vs if _is_positive(v)) / len(c_vs) * 100.0, 1))
    comp_pos_median = round(float(statistics.median(comp_pos_by_prod)), 1) if comp_pos_by_prod else None

    # Also compute aligned NPS (same formula as Overview/Products/Reports) without requiring full product metadata
    own_nps_list = []
    comp_nps_list = []
    for p in products:
        pid_s = str(p["product_id"])
        res_nps = product_nps(pid_s, voices, labels)
        if res_nps is None:
            continue
        if int(p.get("is_own_product", 0)) == 1:
            own_nps_list.append(float(res_nps["calibrated_nps"]))
        else:
            comp_nps_list.append(float(res_nps["calibrated_nps"]))
    own_nps_est = round(sum(own_nps_list) / len(own_nps_list), 1) if own_nps_list else None
    comp_nps_med = round(float(statistics.median(comp_nps_list)), 1) if len(comp_nps_list) >= 3 else None

    series: List[Dict[str, Any]] = []
    has_intervention = False
    for i in range(weeks - 1, -1, -1):
        end_dt = max_dt - timedelta(days=i * 7)
        start_dt = end_dt - timedelta(days=7)
        own_wk = [v for dt, v in own_dated if start_dt < dt <= end_dt]
        comp_wk = [v for dt, v in comp_dated if start_dt < dt <= end_dt]
        t_val = round(sum(1 for v in own_wk if _is_positive(v)) / len(own_wk) * 100.0, 1) if own_wk else None
        # Weekly competitor MEDIAN across competitors with voices in that week
        wk_comp_rates: List[float] = []
        for cpid in sorted(comp_ids):
            c_wk_vs = [v for v in comp_wk if str(v["product_id"]) == cpid]
            if c_wk_vs:
                wk_comp_rates.append(sum(1 for v in c_wk_vs if _is_positive(v)) / len(c_wk_vs) * 100.0)
        c_val = round(float(statistics.median(wk_comp_rates)), 1) if wk_comp_rates else None
        is_int = bool(intervention_dt and start_dt < intervention_dt <= end_dt)
        if is_int:
            has_intervention = True
        series.append(
            {
                "label": end_dt.strftime("%m/%d"),
                "treatment": t_val,
                "control": c_val,
                "own_samples": len(own_wk),
                "control_samples": len(comp_wk),
                "isIntervention": is_int,
            }
        )

    return {
        "has_live_series": True,
        "has_intervention": has_intervention,
        "metric_name_cn": "正面口碑占比",
        "control_label_cn": "10 款竞品中位",
        "own_samples": len(own_dated),
        "control_samples": len(comp_dated),
        "own_positive_pct": own_pos_pct,
        "control_positive_pct": comp_pos_median,
        "own_nps_estimate": own_nps_est,
        "comp_nps_median": comp_nps_med,
        "series": series,
    }


def build_action_attribution(
    action: Mapping[str, Any],
    products: Sequence[Mapping[str, Any]],
    voices: Sequence[Mapping[str, Any]],
    labels: Sequence[Mapping[str, Any]],
    themes: Sequence[Mapping[str, Any]],
    *,
    snapshot: Optional[Mapping[str, Any]] = None,
    weeks: int = 7,
) -> Dict[str, Any]:
    """Build per-action attribution scoped to (product_id, theme_id) with real before/after quotes and null empty weeks."""
    idx = _Index(products, voices, labels, themes, [action])
    pid = str(action.get("product_id") or "")
    tid = str(action.get("theme_id") or "").strip() or None
    product = next((p for p in idx.products if str(p["product_id"]) == pid), None)
    product_title = str(product["title"]) if product else pid
    theme_name = idx.theme_names.get(tid, tid) if tid else None
    comp_ids = {str(p["product_id"]) for p in idx.products if int(p["is_own_product"]) == 0}

    # Build (dt, voice, is_negative_target) pairs for own product and competitor control pool
    def _collect_records(target_pids: Set[str]) -> List[Tuple[Any, Mapping[str, Any], bool]]:
        out: List[Tuple[Any, Mapping[str, Any], bool]] = []
        if tid:
            for tpid in target_pids:
                for lb in idx.labels_by_product.get(tpid, []):
                    v = idx.voice_by_id.get(lb["voice_id"])
                    if not v or not v.get("occurred_at"):
                        continue
                    is_neg = str(lb["theme_id"]) == tid and str(lb.get("sentiment")) == "negative"
                    out.append((_parse_iso(v["occurred_at"]), v, is_neg))
        else:
            for tpid in target_pids:
                for v in idx.voices_by_product.get(tpid, []):
                    if not v.get("occurred_at") or v.get("rating") is None:
                        continue
                    out.append((_parse_iso(v["occurred_at"]), v, float(v["rating"]) <= 2.0))
        return out

    own_recs = _collect_records({pid})
    comp_recs = _collect_records(comp_ids)
    all_dts = [dt for dt, _, _ in own_recs] + [dt for dt, _, _ in comp_recs]
    launched_dt = _parse_iso(action["launched_at"]) if action.get("launched_at") else None
    created_dt = _parse_iso(action["created_at"]) if action.get("created_at") else None
    anchor_dt = launched_dt or created_dt

    scope_label = f"{product_title} · {theme_name}" if theme_name else f"{product_title} · 整体负面率"

    if not all_dts:
        return {
            "action_id": action["action_id"],
            "product_id": pid,
            "product_title": product_title,
            "theme_id": tid,
            "theme_name": theme_name,
            "scope_label": scope_label,
            "metric_label": f"「{theme_name}」负面提及率" if theme_name else "商品差评率",
            "has_live_series": False,
            "has_intervention": launched_dt is not None,
            "before_rate_pct": snapshot.get("baseline_rate_pct") if snapshot else None,
            "after_rate_pct": None,
            "own_delta_pp": None,
            "control_delta_pp": None,
            "net_delta_pp": None,
            "before_samples": int(snapshot.get("baseline_samples") or 0) if snapshot else 0,
            "after_samples": 0,
            "before_quotes": [],
            "after_quotes": [],
            "baseline_snapshot": dict(snapshot) if snapshot else None,
            "series": [],
        }

    max_dt = max(all_dts + ([launched_dt] if launched_dt else []))

    series: List[Dict[str, Any]] = []
    has_int_in_series = False
    for i in range(weeks - 1, -1, -1):
        end_dt = max_dt - timedelta(days=i * 7)
        start_dt = end_dt - timedelta(days=7)
        w_own = [neg for dt, _, neg in own_recs if start_dt < dt <= end_dt]
        w_cmp = [neg for dt, _, neg in comp_recs if start_dt < dt <= end_dt]
        t_val = round((sum(1 for x in w_own if x) / len(w_own)) * 100.0, 1) if w_own else None
        c_val = round((sum(1 for x in w_cmp if x) / len(w_cmp)) * 100.0, 1) if w_cmp else None
        is_int = bool(launched_dt and start_dt < launched_dt <= end_dt)
        if is_int:
            has_int_in_series = True
        series.append(
            {
                "label": end_dt.strftime("%m/%d"),
                "treatment": t_val,
                "control": c_val,
                "own_samples": len(w_own),
                "control_samples": len(w_cmp),
                "isIntervention": is_int,
            }
        )

    # Before vs after split around launched_dt (or created_dt if not yet launched)
    if anchor_dt is not None:
        pre_own = [(v, neg) for dt, v, neg in own_recs if dt <= anchor_dt]
        post_own = [(v, neg) for dt, v, neg in own_recs if dt > anchor_dt]
        pre_cmp = [neg for dt, _, neg in comp_recs if dt <= anchor_dt]
        post_cmp = [neg for dt, _, neg in comp_recs if dt > anchor_dt]
    else:
        pre_own, post_own, pre_cmp, post_cmp = [(v, neg) for _, v, neg in own_recs], [], [], []

    computed_pre_rate = (
        round((sum(1 for _, n in pre_own if n) / len(pre_own)) * 100.0, 1) if pre_own else None
    )
    before_rate = (
        round(float(snapshot["baseline_rate_pct"]), 1)
        if snapshot and snapshot.get("baseline_rate_pct") is not None
        else computed_pre_rate
    )
    after_rate = (
        round((sum(1 for _, n in post_own if n) / len(post_own)) * 100.0, 1) if post_own else None
    )
    own_delta = (
        round(after_rate - before_rate, 1)
        if (before_rate is not None and after_rate is not None)
        else None
    )
    pre_cmp_rate = (sum(1 for n in pre_cmp if n) / len(pre_cmp)) * 100.0 if pre_cmp else None
    post_cmp_rate = (sum(1 for n in post_cmp if n) / len(post_cmp)) * 100.0 if post_cmp else None
    control_delta = (
        round(post_cmp_rate - pre_cmp_rate, 1)
        if (pre_cmp_rate is not None and post_cmp_rate is not None)
        else None
    )
    net_delta = (
        round(own_delta - control_delta, 1)
        if (own_delta is not None and control_delta is not None)
        else own_delta
    )

    dummy_prod = product or {"product_id": pid, "title": product_title, "external_sku_or_asin": ""}
    pre_neg_voices = [v for v, neg in pre_own if neg]
    post_neg_voices = [v for v, neg in post_own if neg]
    post_sample_voices = post_neg_voices or [v for v, _ in post_own]

    return {
        "action_id": action["action_id"],
        "product_id": pid,
        "product_title": product_title,
        "theme_id": tid,
        "theme_name": theme_name,
        "scope_label": scope_label,
        "metric_label": f"「{theme_name}」负面提及率" if theme_name else "商品差评率",
        "has_live_series": True,
        "has_intervention": has_int_in_series or launched_dt is not None,
        "before_rate_pct": before_rate,
        "after_rate_pct": after_rate,
        "own_delta_pp": own_delta,
        "control_delta_pp": control_delta,
        "net_delta_pp": net_delta,
        "before_samples": len(pre_own) or (int(snapshot.get("baseline_samples") or 0) if snapshot else 0),
        "after_samples": len(post_own),
        "before_quotes": [
            _format_finding_quote(v, theme_name or "问题原话", dummy_prod)
            for v in _pick_multilingual_quotes(pre_neg_voices, prefer_positive=False, limit=3)
        ],
        "after_quotes": [
            _format_finding_quote(v, theme_name or "改后原话", dummy_prod)
            for v in _pick_multilingual_quotes(post_sample_voices, prefer_positive=False, limit=3)
        ],
        "baseline_snapshot": dict(snapshot) if snapshot else None,
        "series": series,
    }


def build_overview_findings(
    products: Sequence[Mapping[str, Any]],
    voices: Sequence[Mapping[str, Any]],
    labels: Sequence[Mapping[str, Any]],
    themes: Sequence[Mapping[str, Any]],
    actions: Sequence[Mapping[str, Any]],
    *,
    include_vine: bool = False,
    window_days: Optional[int] = None,
    country_code: Optional[str] = None,
    source_domain: Optional[str] = None,
    confirmed_keys: Optional[Set[str]] = None,
    include_all: bool = False,
) -> Dict[str, Any]:
    """Build real Layer-1 (urgent) and Layer-2 (opportunity) findings strictly from countable workspace labels."""
    filtered_voices, filter_meta = filter_voices(
        voices,
        include_vine=include_vine,
        window_days=window_days,
        country_code=country_code,
        source_domain=source_domain,
    )
    idx = _Index(products, filtered_voices, labels, themes, actions)
    theme_meta = idx.theme_meta
    product_by_id = {str(p["product_id"]): p for p in idx.products}

    own_products = [p for p in idx.products if int(p["is_own_product"]) == 1]
    primary_product_id = (
        str(own_products[0]["product_id"])
        if own_products
        else (str(idx.products[0]["product_id"]) if idx.products else None)
    )

    # Prefer own products; if none have countable labels yet, fall back to monitored products with labels.
    candidate_products = [p for p in own_products if idx.labels_by_product.get(str(p["product_id"]))]
    if not candidate_products:
        candidate_products = [p for p in idx.products if idx.labels_by_product.get(str(p["product_id"]))]

    comp_baselines, comp_mention_medians = _competitor_theme_baselines(idx)
    urgent_candidates: List[Dict[str, Any]] = []
    opp_candidates: List[Dict[str, Any]] = []
    own_theme_neg_rates: Dict[str, Optional[float]] = {}

    for product in candidate_products:
        pid = str(product["product_id"])
        prod_labels = [
            (lb, idx.voice_by_id[lb["voice_id"]])
            for lb in idx.labels_by_product.get(pid, [])
            if lb["voice_id"] in idx.voice_by_id
        ]
        denominator = len(prod_labels)
        if denominator == 0:
            continue
        insufficient = denominator < FINDING_MIN_SAMPLES

        by_theme: Dict[str, List[Tuple[Mapping[str, Any], Mapping[str, Any]]]] = defaultdict(list)
        for lb, v in prod_labels:
            by_theme[str(lb["theme_id"])].append((lb, v))

        prod_dedicated_safety_vids = {
            str(lb["voice_id"])
            for lb, _ in prod_labels
            if str(lb.get("sentiment") or "").lower() != "positive"
            and (
                str(lb["theme_id"]) in _SAFETY_THEME_IDS
                or str(theme_meta.get(str(lb["theme_id"]), {}).get("risk_level") or "P2").upper() == "P0"
            )
        }
        prod_has_dedicated_safety = len(prod_dedicated_safety_vids) > 0

        for tid, items in by_theme.items():
            tmeta = theme_meta.get(tid, {"theme_id": tid, "name_cn": idx.theme_names.get(tid, "未命名主题"), "risk_level": "P2", "dept_owner": "Quality & Compliance"})
            tname = str(tmeta.get("name_cn") or idx.theme_names.get(tid, "未命名主题"))
            dept_owner = str(tmeta.get("dept_owner") or "Quality & Compliance")
            risk_level = str(tmeta.get("risk_level") or "P2").upper()

            neg_items = [(lb, v) for lb, v in items if str(lb.get("sentiment")) == "negative"]
            pos_items = [(lb, v) for lb, v in items if str(lb.get("sentiment")) == "positive"]
            voices_with_sent = [(v, str(lb.get("sentiment") or "neutral")) for lb, v in items]
            is_safety = _is_safety_group(
                tmeta,
                voices_with_sent,
                dedicated_safety_vids=prod_dedicated_safety_vids,
                has_dedicated_safety_theme=prod_has_dedicated_safety,
            )
            theme_neg_rate_within = _pct(len(neg_items) / len(items)) if items else 0.0
            if int(product["is_own_product"]) == 1:
                own_theme_neg_rates[tid] = theme_neg_rate_within
            comp_base = comp_baselines.get(tid)

            # Urgent candidate: safety (even single non-positive voice) or negative mentions
            if is_safety or neg_items:
                urgent_voices = [v for _, v in neg_items] or [v for v, s in voices_with_sent if s != "positive"]
                num = len(neg_items) if neg_items else len(urgent_voices)
                if num > 0:
                    if insufficient:
                        rate_pct, ci_pct = None, None
                    else:
                        rate, lo, hi = wilson_ci(num, denominator)
                        rate_pct = _pct(rate)
                        ci_pct = [_pct(lo), _pct(hi)]
                    delta_pp, delta_text, baseline_text, delta_meta = _period_delta(
                        prod_labels, tid, "negative", insufficient=insufficient
                    )
                    priority = "P0" if is_safety else ("P1" if risk_level in ("P0", "P1") else "P2")
                    expert = _recommended_expert(dept_owner, is_safety, "urgent")
                    picked = _pick_multilingual_quotes(urgent_voices, prefer_positive=False, limit=20)
                    langs_cn = " / ".join(dict.fromkeys(_LANG_CN.get(str(v.get("source_lang") or "en"), str(v.get("source_lang") or "en")) for v in urgent_voices))

                    # Explainable composite priority: safety always first; else volume + trend + star damage + competitor gap
                    neg_ratings = [float(v["rating"]) for v in urgent_voices if v.get("rating") is not None]
                    avg_neg_rating = (sum(neg_ratings) / len(neg_ratings)) if neg_ratings else 2.0
                    one_star_ratio = (
                        sum(1 for r in neg_ratings if r <= 1.5) / len(neg_ratings) if neg_ratings else 0.0
                    )
                    one_star_high = one_star_ratio >= 0.5 and len(neg_ratings) >= 2
                    # Same-denominator apples-to-apples comparison: own overall negative mention rate vs competitor median overall negative mention rate.
                    comp_mention_info = comp_mention_medians.get(tid)
                    comp_med_mention_neg = comp_mention_info[1] if comp_mention_info else None
                    comp_count_for_urgent = comp_mention_info[0] if comp_mention_info else (comp_base["competitor_count"] if comp_base else None)
                    delta_vs_comp = (
                        round(rate_pct - comp_med_mention_neg, 1)
                        if (rate_pct is not None and comp_med_mention_neg is not None)
                        else None
                    )
                    worse_than_comp = delta_vs_comp is not None and delta_vs_comp >= 2.0
                    better_than_comp = delta_vs_comp is not None and delta_vs_comp <= -2.0
                    priority_score = round(
                        (1000.0 if is_safety else 0.0)
                        + (rate_pct or 0.0) * 0.6
                        + min(num, 25) * 1.4
                        + max(0.0, float(delta_pp or 0.0)) * 1.5
                        + max(0.0, 3.0 - avg_neg_rating) * 8.0
                        + max(0.0, float(delta_vs_comp or 0.0)) * 0.6,
                        2,
                    )
                    # Do NOT repeat the 21-day delta inside priority_reason (already shown cleanly in the metric row).
                    reasons: List[str] = []
                    if is_safety:
                        reasons.append("安全风险置顶")
                    if one_star_high:
                        reasons.append("一星差评占比高")
                    if worse_than_comp and delta_vs_comp is not None:
                        reasons.append(f"差于竞品中位 +{delta_vs_comp:.1f}pp")
                    elif better_than_comp and delta_vs_comp is not None:
                        reasons.append(f"优于竞品中位 {abs(delta_vs_comp):.1f}pp")
                    elif delta_vs_comp is not None and not is_safety:
                        reasons.append("与竞品中位持平")
                    if not reasons:
                        reasons.append(f"高频负面集中（{num} 条）")

                    summary = (
                        f"「{product['title']}」在「{tname}」下共有 {num} 条相关原话（总样本 {denominator} 条，样本不足，暂不出比例）。"
                        if insufficient
                        else f"「{product['title']}」在「{tname}」下发现 {num} 条负面原话（占本品 {denominator} 条可计数样本的 {rate_pct:.2f}%，语种覆盖：{langs_cn}）。"
                    )
                    fid = f"f_urgent_{pid}_{tid}"
                    wf_step, wf_status, cause_confirmed, handoff_state, active_action = _finding_workflow_state(
                        actions, pid, tid, layer="urgent", finding_id=fid, confirmed_keys=confirmed_keys
                    )
                    urgent_candidates.append(
                        {
                            "finding_id": fid,
                            "layer": "urgent",
                            "priority": priority,
                            "priority_score": priority_score,
                            "priority_reason": " · ".join(reasons),
                            "is_safety": is_safety,
                            "product_id": pid,
                            "product_title": product["title"],
                            "sku": product["external_sku_or_asin"],
                            "is_own": int(product["is_own_product"]) == 1,
                            "theme_id": tid,
                            "theme_name": tname,
                            "negative_label": tname,
                            "positive_label": positive_theme_label(tid, tname),
                            "dept_owner": dept_owner,
                            "category": "安全风险" if is_safety else f"{priority} 风险",
                            "title": tname,
                            "summary": summary,
                            "langs_summary": langs_cn,
                            "insufficient_sample": insufficient,
                            "rate_label": "安全提及率" if is_safety else "负面提及率",
                            "rate_pct": rate_pct,
                            "numerator": num,
                            "denominator": denominator,
                            "ci_pct": ci_pct,
                            "delta_pp": delta_pp,
                            "delta_text": delta_text,
                            "baseline_text": baseline_text,
                            **delta_meta,
                            "competitor_count": comp_count_for_urgent,
                            "competitor_median_rate_pct": comp_med_mention_neg,
                            "delta_vs_comp_pp": delta_vs_comp,
                            "sub_issues": _extract_sub_issues(urgent_voices, sentiment="negative", theme_id=tid),
                            "total_quotes_count": len(urgent_voices),
                            "quotes": [_format_finding_quote(v, tname, product) for v in picked],
                            "counter_quotes": _counter_quotes(
                                items,
                                prod_labels,
                                target_sentiment="negative",
                                theme_names=idx.theme_names,
                                product=product,
                            ),
                            "weekly_trend": _weekly_trend_12w(prod_labels, tid, "negative"),
                            "source_breakdown": _source_breakdown(urgent_voices),
                            "label_method_note": "模型打标（已排除规则兜底，支持卖家直接纠正回写）",
                            "workflow_step": wf_step,
                            "cause_confirmed": cause_confirmed,
                            "action_status_cn": wf_status,
                            "handoff_state": handoff_state,
                            "active_action": active_action,
                            "handoff_target": expert,
                            "_note_flags": {
                                "is_comp_counter": False,
                                "one_star_high": one_star_high,
                                "worse_than_comp": worse_than_comp,
                            },
                            "_sort_key": (
                                0 if is_safety else 1,
                                {"P0": 0, "P1": 1, "P2": 2, "P3": 3}.get(priority, 3),
                                -priority_score,
                                pid,
                                tid,
                            ),
                        }
                    )

            # Opportunity candidate: positive theme without safety risk and net-positive
            if pos_items and not is_safety and len(pos_items) >= len(neg_items):
                pos_voices = [v for _, v in pos_items]
                num = len(pos_items)
                pos_tname = positive_theme_label(tid, tname)
                if insufficient:
                    rate_pct, ci_pct = None, None
                else:
                    rate, lo, hi = wilson_ci(num, denominator)
                    rate_pct = _pct(rate)
                    ci_pct = [_pct(lo), _pct(hi)]
                delta_pp, delta_text, baseline_text, delta_meta = _period_delta(
                    prod_labels, tid, "positive", insufficient=insufficient
                )
                is_comp_counter = bool(
                    comp_base and float(comp_base["median_negative_rate_pct"]) >= 20.0
                )
                opp_type = "竞品短板反击" if is_comp_counter else "主图卖点放大"
                expert = _recommended_expert(dept_owner, False, "opportunity")
                picked = _pick_multilingual_quotes(pos_voices, prefer_positive=True, limit=20)
                langs_cn = " / ".join(dict.fromkeys(_LANG_CN.get(str(v.get("source_lang") or "en"), str(v.get("source_lang") or "en")) for v in pos_voices))
                if insufficient:
                    summary = f"「{product['title']}」在「{pos_tname}」方向收到 {num} 条正面原话（总样本 {denominator} 条，样本不足，暂不出比例）。"
                elif is_comp_counter and comp_base:
                    summary = (
                        f"本品在「{pos_tname}」收获正面提及 {rate_pct:.2f}%（{num}/{denominator}），"
                        f"同期 {comp_base['competitor_count']} 款竞品在该维度的负面率中位达 {comp_base['median_negative_rate_pct']:.1f}%，适合前置对比放大。"
                    )
                else:
                    summary = f"本品在「{pos_tname}」收获正面提及 {rate_pct:.2f}%（{num}/{denominator}，语种覆盖：{langs_cn}）。"
                fid_opp = f"f_opp_{pid}_{tid}"
                wf_step, wf_status, cause_confirmed, handoff_state, active_action = _finding_workflow_state(
                    actions, pid, tid, layer="opportunity", finding_id=fid_opp, confirmed_keys=confirmed_keys
                )
                opp_candidates.append(
                    {
                        "finding_id": fid_opp,
                        "layer": "opportunity",
                        "opportunity_type": opp_type,
                        "priority": "P2",
                        "priority_score": round((rate_pct or 0.0) + (20.0 if is_comp_counter else 0.0), 2),
                        "priority_reason": (
                            f"竞品该维度负面中位 {comp_base['median_negative_rate_pct']:.1f}% · 本品口碑占优"
                            if (is_comp_counter and comp_base)
                            else f"高频正面卖点（{num} 条）"
                        ),
                        "is_safety": False,
                        "product_id": pid,
                        "product_title": product["title"],
                        "sku": product["external_sku_or_asin"],
                        "is_own": int(product["is_own_product"]) == 1,
                        "theme_id": tid,
                        "theme_name": pos_tname,
                        "negative_label": tname,
                        "positive_label": pos_tname,
                        "dept_owner": dept_owner,
                        "category": opp_type,
                        "title": pos_tname,
                        "summary": summary,
                        "langs_summary": langs_cn,
                        "insufficient_sample": insufficient,
                        "rate_label": "本品正面提及",
                        "rate_pct": rate_pct,
                        "numerator": num,
                        "denominator": denominator,
                        "ci_pct": ci_pct,
                        "delta_pp": delta_pp,
                        "delta_text": delta_text,
                        "baseline_text": baseline_text,
                        **delta_meta,
                        "competitor_count": comp_base["competitor_count"] if comp_base else None,
                        "competitor_pain_rate_pct": comp_base["median_negative_rate_pct"] if comp_base else None,
                        "competitor_pain_quotes": comp_base["pain_quotes"] if (is_comp_counter and comp_base) else [],
                        "sub_issues": _extract_sub_issues(pos_voices, sentiment="positive", theme_id=tid),
                        "total_quotes_count": len(pos_voices),
                        "quotes": [_format_finding_quote(v, pos_tname, product) for v in picked],
                        "counter_quotes": _counter_quotes(
                            items,
                            prod_labels,
                            target_sentiment="positive",
                            theme_names=idx.theme_names,
                            product=product,
                        ),
                        "weekly_trend": _weekly_trend_12w(prod_labels, tid, "positive"),
                        "source_breakdown": _source_breakdown(pos_voices),
                        "label_method_note": "模型打标（已排除规则兜底，支持卖家直接纠正回写）",
                        "workflow_step": wf_step,
                        "cause_confirmed": cause_confirmed,
                        "action_status_cn": wf_status,
                        "handoff_state": handoff_state,
                        "active_action": active_action,
                        "handoff_target": expert,
                        "_note_flags": {
                            "is_comp_counter": is_comp_counter,
                            "one_star_high": False,
                            "worse_than_comp": False,
                        },
                        "_sort_key": (0 if is_comp_counter else 1, -num, pid, tid),
                    }
                )

    # Also surface pure competitor pain points where >= 3 competitors struggle (>= 25% median neg) and own product beats them
    competitor_gap_opportunities: List[Dict[str, Any]] = []
    for tid, cb in sorted(
        comp_baselines.items(),
        key=lambda kv: (-float(kv[1]["median_negative_rate_pct"]), kv[0]),
    ):
        comp_med = float(cb["median_negative_rate_pct"])
        own_neg = own_theme_neg_rates.get(tid)
        if comp_med >= 25.0 and (own_neg is None or own_neg <= comp_med - 8.0):
            competitor_gap_opportunities.append(
                {
                    "theme_id": tid,
                    "theme_name": positive_theme_label(tid, cb["theme_name"]),
                    "negative_theme_name": cb["theme_name"],
                    "competitor_count": cb["competitor_count"],
                    "competitor_median_neg_pct": comp_med,
                    "own_neg_pct": own_neg,
                    "advantage_pp": round(comp_med - (own_neg or 0.0), 1),
                    "pain_quotes": cb["pain_quotes"][:2],
                    "handoff_target": "品牌增长与详情页专家",
                }
            )

    urgent_candidates.sort(key=lambda x: x["_sort_key"])
    opp_candidates.sort(key=lambda x: x["_sort_key"])

    safety_urgent = [c for c in urgent_candidates if c["is_safety"]]
    other_urgent = [c for c in urgent_candidates if not c["is_safety"]]
    if include_all:
        selected_urgent = safety_urgent + other_urgent
        selected_opp = opp_candidates
    else:
        selected_urgent = safety_urgent + other_urgent[: max(0, 3 - len(safety_urgent))]
        selected_opp = opp_candidates[:2]

    findings: List[Dict[str, Any]] = []
    for rank, item in enumerate(selected_urgent + selected_opp, start=1):
        dept_owner = item.pop("dept_owner")
        note_flags = item.pop("_note_flags", {})
        item.pop("_sort_key", None)
        item["role_order"] = _role_order(dept_owner, item["is_safety"], rank)
        item["role_note"] = _role_notes(
            theme_id=item["theme_id"],
            theme_name=item["theme_name"],
            product_title=item["product_title"],
            layer=item["layer"],
            is_safety=item["is_safety"],
            insufficient=item["insufficient_sample"],
            numerator=item["numerator"],
            denominator=item["denominator"],
            rate_pct=item["rate_pct"],
            handoff_target=item["handoff_target"],
            sub_issues=item.get("sub_issues") or (),
            **note_flags,
        )
        findings.append(item)

    kpi_pulse = build_kpi_pulse(
        products, filtered_voices, labels, themes, actions, findings=urgent_candidates + opp_candidates
    )

    return {
        "primary_product_id": primary_product_id,
        "min_samples": FINDING_MIN_SAMPLES,
        "findings": findings,
        "all_urgent_count": len(urgent_candidates),
        "all_opportunity_count": len(opp_candidates),
        "competitor_gap_opportunities": competitor_gap_opportunities[:4],
        "kpi_pulse": kpi_pulse,
        **filter_meta,
    }
