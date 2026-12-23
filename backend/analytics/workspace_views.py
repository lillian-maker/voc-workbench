"""Seller-facing product views built from a workspace's stored voices and labels."""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from ..core.text_clean import has_star_sentiment_conflict, is_textless_order_log
from ..core.voc_config import (
    BRAND_COMPLIANCE_P1_THEME_IDS,
    CORE_QUALITY_THEME_PREFIXES,
    DOMAIN_LABELS_CN,
    EFFECT_WEEKLY_CONFIG,
    GENERIC_EMOTION_THEMES,
    LANG_LABELS_CN,
    MIN_REGULAR_RISKS_BELOW_P0,
    NON_LISTING_OPPORTUNITY_THEMES,
    P0_HARDWARE_SAFETY_THEME_IDS,
    PLATFORM_LABELS_CN,
    PUBLIC_SOURCE_DOMAINS,
    SUBCLUSTER_CONFIG,
    THEME_BENEFIT_LABELS,
    THEME_CANONICAL_LABELS,
    classify_regular_risk_tier,
    classify_selling_point_advantage,
    classify_theme_polarity,
    compute_comparison_delta,
    compute_opportunity_score,
    compute_v12_health_score,
    load_core_themes,
    localize_domain,
    localize_lang,
    summarize_private_channel_voices,
    theme_benefit_name,
    theme_canonical_name,
    theme_risk_name,
    theme_short_name,
)
from .applications import _P0_SAFETY_RE, _parse_iso, compute_calibrated_nps, compute_product_health
from .effect_review import STATUS_CN_MAP
from .sound_base import wilson_ci


_CORE_THEMES_BY_ID: Dict[str, Dict[str, Any]] = load_core_themes()

MATRIX_MIN_SAMPLES = 3
MATRIX_DIMENSIONS = 10
FINDING_MIN_SAMPLES = 10
_LANG_CN = LANG_LABELS_CN
_PLATFORM_CN = PLATFORM_LABELS_CN
_DOMAIN_CN = DOMAIN_LABELS_CN
_PUBLIC_SOURCE_DOMAINS = PUBLIC_SOURCE_DOMAINS
_SAFETY_THEME_IDS = P0_HARDWARE_SAFETY_THEME_IDS
THEME_POSITIVE_LABELS: Dict[str, str] = THEME_BENEFIT_LABELS
THEME_NEUTRAL_LABELS: Dict[str, str] = THEME_CANONICAL_LABELS


def positive_theme_label(theme_id: str, fallback_name: str) -> str:
    """Return a clean positive-polarity display label for a theme (zero negative-stem leakage)."""
    return theme_benefit_name(theme_id, fallback_name)


def neutral_theme_label(theme_id: str, fallback_name: str) -> str:
    """Return a neutral theme label suitable for filter dropdowns across positive & negative voices."""
    return theme_canonical_name(theme_id, fallback_name)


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
    sources_scope_product_ids: Optional[Set[str]] = None,
) -> Tuple[List[Mapping[str, Any]], Dict[str, Any]]:
    """Apply consistent global governance & slicing filters (Vine isolation, window, country, source).

    Physically excludes textless order status logs. When `sources_scope_product_ids` is provided,
    `available_filters.sources` counts reflect strictly that product scope (e.g. own products only),
    preventing competitor reviews from inflating own channel dropdown counts.
    """
    all_voices = [
        v for v in voices if not is_textless_order_log(v.get("content_redacted"), v.get("source_domain"))
    ]
    scope_for_filters = (
        [v for v in all_voices if str(v.get("product_id") or "") in sources_scope_product_ids]
        if sources_scope_product_ids
        else all_voices
    )
    countries = sorted({str(v.get("country_code") or "").upper() for v in scope_for_filters if v.get("country_code")})
    source_counts: Counter = Counter(
        str(v.get("source_domain") or "review").lower()
        for v in scope_for_filters
        if include_vine or int(v.get("is_vine") or 0) == 0
    )
    sources = [
        {"domain": dom, "label_cn": localize_domain(dom), "count": cnt}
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
    """Star and sentiment counts for one product; every page and report must use this same rule.

    Denominator for star metrics is strictly rated voices (1-5★), never unrated tickets/social/returns.
    """
    own_voices = [
        v for v in voices if not is_textless_order_log(v.get("content_redacted"), v.get("source_domain"))
    ]
    ids = {v["voice_id"] for v in own_voices}
    stars = {k: 0 for k in range(1, 6)}
    for v in own_voices:
        if v.get("rating") is not None:
            stars[max(1, min(5, int(round(float(v["rating"])))))] += 1
    sents = {"positive": 0, "neutral": 0, "negative": 0}
    seen_sent_vids: Dict[str, str] = {}
    for lb in countable_labels(labels):
        vid = str(lb["voice_id"])
        if vid in ids and lb.get("sentiment") in sents:
            if vid not in seen_sent_vids or str(lb.get("label_method")) == "human":
                seen_sent_vids[vid] = str(lb["sentiment"])
    for s in seen_sent_vids.values():
        sents[s] += 1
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
    lang = str(v.get("source_lang") or "en").lower()
    dom = str(v.get("source_domain") or "review").lower()
    return {
        "voice_id": v["voice_id"],
        "lang": lang,
        "lang_cn": localize_lang(lang),
        "rating": int(round(float(v["rating"]))) if v.get("rating") is not None else None,
        "original": v.get("content_redacted") or "",
        "zh": v.get("translated_zh") or "",
        "occurred_at": str(v.get("occurred_at") or "")[:10],
        "source_domain": dom,
        "source_domain_cn": localize_domain(dom),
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


def _is_valid_order_row(order: Mapping[str, Any]) -> bool:
    st = str(order.get("order_status") or "Shipped").strip().lower()
    return st not in ("cancelled", "canceled", "void", "failed")


class _Index:
    def __init__(
        self,
        products: Sequence[Mapping[str, Any]],
        voices: Sequence[Mapping[str, Any]],
        labels: Sequence[Mapping[str, Any]],
        themes: Sequence[Mapping[str, Any]],
        actions: Sequence[Mapping[str, Any]],
        *,
        orders: Sequence[Mapping[str, Any]] = (),
    ) -> None:
        self.products = sorted(products, key=lambda p: (int(p["slot_index"]), str(p["product_id"])))
        clean_voices = [
            v for v in voices if not is_textless_order_log(v.get("content_redacted"), v.get("source_domain"))
        ]
        self.voice_by_id = {v["voice_id"]: v for v in clean_voices}
        self.voices_by_product: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
        for v in clean_voices:
            self.voices_by_product[str(v["product_id"])].append(v)

        self.orders_by_product: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
        for o in orders:
            if _is_valid_order_row(o):
                self.orders_by_product[str(o.get("product_id") or "")].append(o)

        # Merge core 60 themes first, then workspace theme_trees, while ALWAYS enforcing PRD v1.2 P0/P1 split
        merged_themes: Dict[str, Dict[str, Any]] = {tid: dict(t) for tid, t in _CORE_THEMES_BY_ID.items()}
        for t in themes:
            tid = str(t["theme_id"])
            item = {**merged_themes.get(tid, {}), **dict(t)}
            if tid in P0_HARDWARE_SAFETY_THEME_IDS:
                item["risk_level"] = "P0"
            elif tid in BRAND_COMPLIANCE_P1_THEME_IDS:
                item["risk_level"] = "P1"
                item["dept_owner"] = "Brand & Growth"
            merged_themes[tid] = item
        self.theme_meta = merged_themes
        self.theme_names = {tid: str(t["name_cn"]) for tid, t in merged_themes.items()}
        self.theme_risk = {tid: str(t.get("risk_level") or "P2") for tid, t in merged_themes.items()}

        self.labels = countable_labels(labels)
        self.labels_by_product: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
        self.unique_labeled_vids_by_product: Dict[str, Set[str]] = defaultdict(set)
        for lb in self.labels:
            v = self.voice_by_id.get(lb["voice_id"])
            if v is not None:
                pid = str(v["product_id"])
                self.labels_by_product[pid].append(lb)
                self.unique_labeled_vids_by_product[pid].add(str(lb["voice_id"]))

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

    def unique_labeled_count(self, product_id: str, *, public_review_only: bool = False) -> int:
        if not public_review_only:
            return len(self.unique_labeled_vids_by_product.get(product_id, set()))
        return len(
            {
                str(lb["voice_id"])
                for lb in self.labels_by_product.get(product_id, [])
                if str((self.voice_by_id.get(lb["voice_id"]) or {}).get("source_domain") or "review").lower() == "review"
            }
        )

    def theme_stats(self, product_id: str, *, public_review_only: bool = False) -> List[Dict[str, Any]]:
        """Deduplicate by voice_id per theme so multi-label mentions never exceed unique labeled voices."""
        buckets: Dict[str, Dict[str, Set[str]]] = defaultdict(
            lambda: {"all": set(), "neg": set(), "pos": set(), "neu": set()}
        )
        for lb in self.labels_by_product.get(product_id, []):
            vid = str(lb["voice_id"])
            v = self.voice_by_id.get(vid)
            if v is None:
                continue
            if public_review_only and str(v.get("source_domain") or "review").lower() != "review":
                continue
            tid = str(lb["theme_id"])
            buckets[tid]["all"].add(vid)
            sent = str(lb.get("sentiment") or "neutral").lower()
            if sent == "negative":
                buckets[tid]["neg"].add(vid)
            elif sent == "positive":
                buckets[tid]["pos"].add(vid)
            else:
                buckets[tid]["neu"].add(vid)

        out: List[Dict[str, Any]] = []
        for tid, sets in buckets.items():
            out.append(
                {
                    "theme_id": tid,
                    "name": self.theme_names.get(tid, "未命名主题"),
                    "short_name": theme_short_name(tid, self.theme_names.get(tid, tid)),
                    "risk_level": self.theme_risk.get(tid, "P2"),
                    "total_count": len(sets["all"]),
                    "negative_count": len(sets["neg"]),
                    "positive_count": len(sets["pos"]),
                    "neutral_count": len(sets["neu"]),
                }
            )
        return sorted(out, key=lambda s: (-s["total_count"], s["theme_id"]))

    def summary(self, product: Mapping[str, Any]) -> Dict[str, Any]:
        pid = str(product["product_id"])
        voices = self.voices_by_product.get(pid, [])
        rated = [float(v["rating"]) for v in voices if v.get("rating") is not None]
        n = len(rated)
        total_voices = len(voices)
        prod_labels = self.labels_by_product.get(pid, [])
        # PRD v1.2 Denominator 1: Unique Labeled Voices (NEVER multi-label mention row count)
        countable_n = self.unique_labeled_count(pid)
        public_review_countable_n = self.unique_labeled_count(pid, public_review_only=True)
        mention_rows_n = len(prod_labels)

        negative = sum(1 for r in rated if r <= 2.0)
        positive = sum(1 for r in rated if r >= 4.0)
        one_star = sum(1 for r in rated if r < 1.5)
        avg = round(sum(rated) / n, 2) if n else None
        neg_rate, neg_lo, neg_hi = wilson_ci(negative, n)
        themes = self.theme_stats(pid)

        # PRD v1.2 Item 4 & Stage 1-5: P0 Hardware/Personal Safety Whitelist ONLY (THM-PQ-01/02/03),
        # counting strictly NEGATIVE, countable, deduplicated voices (zero positive labels or false keyword hits).
        dedicated_safety_vids = {
            str(lb["voice_id"])
            for lb in prod_labels
            if str(lb.get("sentiment") or "").lower() == "negative"
            and str(lb["theme_id"]) in P0_HARDWARE_SAFETY_THEME_IDS
        }
        has_dedicated_safety = len(dedicated_safety_vids) > 0
        safety_theme_ids = {
            str(lb["theme_id"])
            for lb in prod_labels
            if str(lb.get("sentiment") or "").lower() == "negative"
            and str(lb["theme_id"]) in P0_HARDWARE_SAFETY_THEME_IDS
        }
        keyword_safety_vids: Set[str] = set()
        if not has_dedicated_safety:
            for lb in prod_labels:
                if str(lb.get("sentiment") or "").lower() != "negative":
                    continue
                vid_s = str(lb["voice_id"])
                tid_s = str(lb["theme_id"])
                if tid_s in BRAND_COMPLIANCE_P1_THEME_IDS:
                    continue
                v_obj = self.voice_by_id.get(vid_s) or {}
                txt = f"{v_obj.get('content_redacted') or ''} {v_obj.get('translated_zh') or ''}"
                if _P0_SAFETY_RE.search(txt):
                    keyword_safety_vids.add(vid_s)
                    if tid_s.startswith("THM-PQ-"):
                        safety_theme_ids.add(tid_s)
        safety_voice_count = len(dedicated_safety_vids) if has_dedicated_safety else len(keyword_safety_vids)
        effective_p0_alerts = max(self.open_p0[pid], len(safety_theme_ids))

        # PRD v1.2 Denominator 3: Return rate strictly uses valid `orders` table count (NEVER total_voices)
        return_count = sum(1 for v in voices if str(v.get("source_domain") or "") == "return")
        valid_orders_count = len(self.orders_by_product.get(pid, []))
        ticket_count = sum(
            1 for v in voices if str(v.get("source_domain") or "") in ("service_ticket", "buyer_message")
        )
        return_den = valid_orders_count
        return_rate: Optional[float] = (
            round(min(1.0, return_count / return_den), 4)
            if (return_count > 0 and return_den > 0)
            else None
        )

        # Public-review-only metrics for fair 1+10 apples-to-apples ranking (PRD 6.4 #1)
        # Competitors only have public reviews; ranking own product on the same public-review caliber
        # prevents own private tickets from unfairly ranking a 4.21★/+49.9 own product below a 4.13★/+46.8 competitor.
        # Private-channel P0 & ticket risk is surfaced separately so zero safety risks are ever hidden.
        pub_review_voices = [v for v in voices if str(v.get("source_domain") or "review").lower() == "review"]
        pub_review_vids = {str(v["voice_id"]) for v in pub_review_voices}
        pub_rated = [float(v["rating"]) for v in pub_review_voices if v.get("rating") is not None]
        pub_avg_rating = round(sum(pub_rated) / len(pub_rated), 2) if pub_rated else avg
        pub_neg_rated = sum(1 for r in pub_rated if r <= 2.0)
        pub_neg_rate = (pub_neg_rated / len(pub_rated)) if pub_rated else neg_rate

        pub_safety_theme_ids = {
            str(lb["theme_id"])
            for lb in prod_labels
            if str(lb["voice_id"]) in pub_review_vids
            and str(lb.get("sentiment") or "").lower() == "negative"
            and str(lb["theme_id"]) in P0_HARDWARE_SAFETY_THEME_IDS
        }
        private_safety_theme_ids = safety_theme_ids - pub_safety_theme_ids

        stars, sents = product_nps_inputs(voices, prod_labels)
        pub_stars, pub_sents = product_nps_inputs(pub_review_voices, prod_labels)

        health = None
        nps = None
        pub_nps = None
        if n:
            nps = compute_calibrated_nps(stars, sents, object_id=pid)
            if sum(pub_stars.values()) > 0:
                pub_nps = compute_calibrated_nps(pub_stars, pub_sents, object_id=pid)
            # Public-review apples-to-apples core quality/design negative voice rate (dissatisfied <=3★ or unrated,
            # so 4-5★ glowing reviews with minor suggestions do not unfairly penalize complex products).
            def _is_dissatisfied(vid_s: str) -> bool:
                v_row = self.voice_by_id.get(vid_s)
                if v_row is None or v_row.get("rating") is None:
                    return True
                return float(v_row["rating"]) <= 3.0

            pub_core_neg_vids = {
                str(lb["voice_id"])
                for lb in prod_labels
                if str(lb["voice_id"]) in pub_review_vids
                and str(lb.get("sentiment") or "").lower() == "negative"
                and str(lb["theme_id"]).startswith(CORE_QUALITY_THEME_PREFIXES)
                and _is_dissatisfied(str(lb["voice_id"]))
            }
            all_core_neg_vids = {
                str(lb["voice_id"])
                for lb in prod_labels
                if str(lb.get("sentiment") or "").lower() == "negative"
                and str(lb["theme_id"]).startswith(CORE_QUALITY_THEME_PREFIXES)
                and _is_dissatisfied(str(lb["voice_id"]))
            }
            use_pub_caliber = bool(pub_rated and public_review_countable_n > 0)
            rank_avg = pub_avg_rating if use_pub_caliber and pub_avg_rating is not None else (avg or 4.0)
            rank_nps = float(pub_nps["calibrated_nps"]) if (use_pub_caliber and pub_nps) else float(nps["calibrated_nps"])
            rank_core_neg = (
                (len(pub_core_neg_vids) / public_review_countable_n)
                if use_pub_caliber
                else ((len(all_core_neg_vids) / countable_n) if countable_n > 0 else pub_neg_rate)
            )
            rank_p0_cnt = len(pub_safety_theme_ids) if use_pub_caliber else len(safety_theme_ids)
            v12_health = compute_v12_health_score(
                avg_rating=rank_avg,
                nps_estimate=rank_nps,
                core_negative_rate=rank_core_neg,
                p0_theme_count=rank_p0_cnt,
                return_rate=return_rate,
            )
            # If private channels carry P0 safety themes not yet in public reviews, keep tier alert honest while preserving fair public ranking score
            effective_tier_cn = "高危" if safety_theme_ids else v12_health["tier_cn"]
            effective_rec = "立刻修补" if safety_theme_ids else v12_health["recommendation_category"]
            legacy_health = compute_product_health(
                {
                    "product_id": pid,
                    "total_reviews": n,
                    "positive_reviews": positive,
                    "negative_reviews": negative,
                    "one_star_reviews": one_star,
                    "avg_rating": avg,
                    "return_rate": return_rate if return_rate is not None else 0.0,
                    "p0_alerts": effective_p0_alerts,
                    "p1_alerts": self.open_p1[pid],
                    "themes": themes,
                }
            )
            health = {
                **legacy_health,
                "health_score": v12_health["health_score"],
                "tier_cn": effective_tier_cn,
                "recommendation_category": effective_rec,
                "p0_capped": v12_health["p0_capped"],
                "has_return_data": v12_health["has_return_data"],
                "weight_note_cn": v12_health["weight_note_cn"],
                "ranking_caliber_cn": "公开评论同口径评分" if use_pub_caliber else "全渠道评分",
                "private_p0_count": len(private_safety_theme_ids),
                "components": v12_health["components"],
            }

        negatives = [t for t in themes if t["negative_count"] > 0]
        safety_negatives = sorted(
            [t for t in negatives if str(t["theme_id"]) in safety_theme_ids],
            key=lambda t: (-t["negative_count"], t["theme_id"]),
        )
        regular_negatives = [t for t in negatives if str(t["theme_id"]) not in safety_theme_ids]
        top_safety_issue = safety_negatives[0] if safety_negatives else None
        top_regular_issue = max(
            regular_negatives, key=lambda t: (t["negative_count"], t["total_count"]), default=None
        )
        top_issue = top_safety_issue or top_regular_issue

        # Top strength MUST pass unified 3-state polarity pure_advantage check (fallback to highest net-positive if none)
        pure_positives = [
            t
            for t in themes
            if classify_theme_polarity(
                t["positive_count"],
                t["negative_count"],
                t.get("neutral_count", 0),
                workspace_labeled_total=max(1, countable_n),
            )["is_pure_advantage"]
        ]
        positives = pure_positives or [t for t in themes if t["positive_count"] > t["negative_count"]]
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
            "rated_samples": n,
            "total_voices": total_voices,
            "countable_samples": countable_n,
            "public_review_countable_samples": public_review_countable_n,
            "mention_rows_count": mention_rows_n,
            "orders_count": valid_orders_count,
            "return_count": return_count,
            "return_rate_numerator": return_count,
            "return_rate_denominator": return_den,
            "ticket_count": ticket_count,
            "return_rate_pct": _pct(return_rate) if return_rate is not None else None,
            "avg_rating": avg,
            "public_avg_rating": pub_avg_rating,
            "negative_count": negative,
            "negative_rate_pct": _pct(neg_rate),
            "negative_rate_ci_pct": [_pct(neg_lo), _pct(neg_hi)],
            "health_score": health["health_score"] if health else None,
            "health_tier_cn": health["tier_cn"] if health else None,
            "health_weight_note_cn": health["weight_note_cn"] if health else None,
            "health_ranking_caliber_cn": health.get("ranking_caliber_cn") if health else None,
            "health_has_return_data": bool(health.get("has_return_data")) if health else False,
            "health_p0_capped": bool(health["p0_capped"]) if health else False,
            "private_p0_count": int(health.get("private_p0_count") or 0) if health else 0,
            "recommendation": health["recommendation_category"] if health else None,
            "nps_estimate": nps["calibrated_nps"] if nps else None,
            "public_nps_estimate": pub_nps["calibrated_nps"] if pub_nps else (nps["calibrated_nps"] if nps else None),
            "nps_ci": [nps["ci_low"], nps["ci_high"]] if nps else None,
            "nps_formula_cn": nps.get("formula_cn") if nps else None,
            "top_issue": top_issue["name"] if top_issue else None,
            "top_safety_issue": top_safety_issue["name"] if top_safety_issue else None,
            "top_regular_issue": top_regular_issue["name"] if top_regular_issue else None,
            "top_strength": positive_theme_label(str(top_strength["theme_id"]), str(top_strength["name"])) if top_strength else None,
            "safety_alerts": effective_p0_alerts,
            "safety_theme_short_names": [
                {"theme_id": t["theme_id"], "short_name": t["short_name"], "count": t["negative_count"]}
                for t in safety_negatives[:3]
            ],
            "safety_voice_count": safety_voice_count,
            "open_actions": self.open_actions[pid],
            "_health": health,
            "_nps": nps,
            "_pub_nps": pub_nps,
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
    orders: Sequence[Mapping[str, Any]] = (),
    include_vine: bool = False,
) -> Optional[Dict[str, Any]]:
    """The product page's health result, so capabilities and pages never disagree."""
    filtered, _ = filter_voices(voices, include_vine=include_vine)
    idx = _Index(products, filtered, labels, themes, actions, orders=orders)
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
    orders: Sequence[Mapping[str, Any]] = (),
    include_vine: bool = False,
    window_days: Optional[int] = None,
    country_code: Optional[str] = None,
    source_domain: Optional[str] = None,
) -> Dict[str, Any]:
    own_pids = {str(p["product_id"]) for p in products if int(p.get("is_own_product") or 0) == 1}
    filtered_voices, filter_meta = filter_voices(
        voices,
        include_vine=include_vine,
        window_days=window_days,
        country_code=country_code,
        source_domain=source_domain,
        sources_scope_product_ids=own_pids or None,
    )
    idx = _Index(products, filtered_voices, labels, themes, actions, orders=orders)
    summaries = [idx.summary(p) for p in idx.products]

    # Compute real rankings across all monitored products using neutral deterministic tie-breakers (NO is_own bias)
    ranked_health = sorted(
        [s for s in summaries if s["health_score"] is not None],
        key=lambda s: (
            -float(s["health_score"]),
            -float(s["avg_rating"] if s.get("avg_rating") is not None else -1.0),
            -float(s["nps_estimate"] if s.get("nps_estimate") is not None else -999.0),
            -int(s.get("rated_samples") or 0),
            str(s.get("title") or "").lower(),
        ),
    )
    health_rank_map = {s["product_id"]: idx_i + 1 for idx_i, s in enumerate(ranked_health)}
    ranked_rating = sorted(
        [s for s in summaries if s["avg_rating"] is not None],
        key=lambda s: (
            -float(s["avg_rating"]),
            -float(s["nps_estimate"] if s.get("nps_estimate") is not None else -999.0),
            -int(s.get("rated_samples") or 0),
            str(s.get("title") or "").lower(),
        ),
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

    # PRD v1.2 Iron Rule 4: 1+10 cross-competitor matrix MUST use public reviews apples-to-apples
    # (unless the user explicitly selected a specific private channel slice).
    explicit_private = str(source_domain or "").strip().lower() not in ("", "all", "review")
    matrix_pub_only = not explicit_private

    # Unique voice counts per theme across workspace (matrix scope)
    volume_vids: Dict[str, Set[str]] = defaultdict(set)
    safety_dims_present: Set[str] = set()
    for lb in idx.labels:
        vid = str(lb["voice_id"])
        v = idx.voice_by_id.get(vid)
        if v is None:
            continue
        if matrix_pub_only and str(v.get("source_domain") or "review").lower() != "review":
            continue
        tid_s = str(lb["theme_id"])
        volume_vids[tid_s].add(vid)
        if str(lb.get("sentiment") or "").lower() != "positive" and tid_s in P0_HARDWARE_SAFETY_THEME_IDS:
            safety_dims_present.add(tid_s)
    # Also ensure any active own P0 safety theme is always present in the matrix
    for s in summaries:
        if s["is_own"]:
            for stid in s.get("_safety_theme_ids") or ():
                safety_dims_present.add(str(stid))

    volume: Dict[str, int] = {tid: len(vids) for tid, vids in volume_vids.items()}
    theme_dept_map = {tid: str(t.get("dept_owner") or "Product & R&D") for tid, t in idx.theme_meta.items()}

    # Force P0 hardware safety themes first, then include all active themes (frontend defaults Top 10 + expand)
    ordered_tids: List[str] = sorted(safety_dims_present)
    for tid, _ in sorted(volume.items(), key=lambda kv: (-kv[1], kv[0])):
        if tid not in ordered_tids:
            ordered_tids.append(tid)

    dims: List[Dict[str, Any]] = []
    for tid in ordered_tids:
        cnt = volume.get(tid, 0)
        tname = idx.theme_names.get(tid, "未命名主题")
        dept = theme_dept_map.get(tid, "Product & R&D")
        is_safe = tid in P0_HARDWARE_SAFETY_THEME_IDS or tid in safety_dims_present
        dims.append(
            {
                "theme_id": tid,
                "name": tname,
                "short_name": theme_short_name(tid, tname),
                "positive_label": positive_theme_label(tid, tname),
                "neutral_label": neutral_theme_label(tid, tname),
                "is_safety": is_safe,
                "total_mentions": int(cnt),
                "handoff_target_risk": (
                    "产品安全与客诉响应专家"
                    if is_safe
                    else ("品牌增长与详情页专家" if tid in BRAND_COMPLIANCE_P1_THEME_IDS else _DEPT_EXPERT_URGENT.get(dept, "品控与产品改良专家"))
                ),
                "handoff_target_opp": _DEPT_EXPERT_OPP.get(dept, "商品卖点与内容策划专家"),
            }
        )

    rows = []
    comp_overall_neg_vals: Dict[str, List[float]] = defaultdict(list)
    comp_overall_pos_vals: Dict[str, List[float]] = defaultdict(list)
    comp_overall_mention_vals: Dict[str, List[float]] = defaultdict(list)
    comp_nonzero_count: Counter = Counter()
    comp_within_neg_vals: Dict[str, List[float]] = defaultdict(list)
    comp_within_pos_vals: Dict[str, List[float]] = defaultdict(list)

    for s in summaries:
        pid = s["product_id"]
        prod_unique_labeled = idx.unique_labeled_count(pid, public_review_only=matrix_pub_only)
        # Deduplicate per theme by voice_id (strictly Unique Labeled Voices)
        by_theme_vids: Dict[str, Dict[str, Set[str]]] = defaultdict(
            lambda: {"all": set(), "neg": set(), "pos": set(), "neu": set()}
        )
        by_theme_all_vids: Dict[str, Dict[str, Set[str]]] = defaultdict(
            lambda: {"all": set(), "neg": set(), "pos": set(), "neu": set()}
        )
        prod_all_unique_labeled = idx.unique_labeled_count(pid, public_review_only=False)
        for lb in idx.labels_by_product.get(pid, []):
            vid = str(lb["voice_id"])
            v = idx.voice_by_id.get(vid)
            if v is None:
                continue
            tid = str(lb["theme_id"])
            sent = str(lb.get("sentiment") or "neutral").lower()
            by_theme_all_vids[tid]["all"].add(vid)
            if sent == "negative":
                by_theme_all_vids[tid]["neg"].add(vid)
            elif sent == "positive":
                by_theme_all_vids[tid]["pos"].add(vid)
            else:
                by_theme_all_vids[tid]["neu"].add(vid)
            if matrix_pub_only and str(v.get("source_domain") or "review").lower() != "review":
                continue
            by_theme_vids[tid]["all"].add(vid)
            if sent == "negative":
                by_theme_vids[tid]["neg"].add(vid)
            elif sent == "positive":
                by_theme_vids[tid]["pos"].add(vid)
            else:
                by_theme_vids[tid]["neu"].add(vid)

        cells: Dict[str, Any] = {}
        for d in dims:
            tid = d["theme_id"]
            is_safe_dim = bool(d["is_safety"])
            sets = by_theme_vids.get(tid) or {"all": set(), "neg": set(), "pos": set(), "neu": set()}
            all_sets = by_theme_all_vids.get(tid) or sets
            n = len(sets["all"])
            neg = len(sets["neg"])
            pos = len(sets["pos"])
            neu = len(sets["neu"])

            if not s["is_own"] and prod_unique_labeled > 0:
                comp_overall_neg_vals[tid].append(_pct(neg / prod_unique_labeled))
                comp_overall_pos_vals[tid].append(_pct(pos / prod_unique_labeled))
                comp_overall_mention_vals[tid].append(_pct(n / prod_unique_labeled))
                if n > 0:
                    comp_nonzero_count[tid] += 1

            if n == 0:
                cells[tid] = {
                    "samples": 0,
                    "product_total_labels": prod_unique_labeled,
                    "overall_neg_rate_pct": 0.0,
                    "overall_pos_rate_pct": 0.0,
                    "mention_rate_pct": 0.0,
                    "empty_reason": "暂无相关评论",
                }
                continue

            overall_neg_rate, overall_neg_lo, overall_neg_hi = wilson_ci(neg, prod_unique_labeled)
            overall_pos_rate, overall_pos_lo, overall_pos_hi = wilson_ci(pos, prod_unique_labeled)
            overall_neg_pct = _pct(overall_neg_rate) if prod_unique_labeled > 0 else 0.0
            overall_pos_pct = _pct(overall_pos_rate) if prod_unique_labeled > 0 else 0.0
            mention_rate_pct = _pct(n / prod_unique_labeled) if prod_unique_labeled > 0 else 0.0
            # Single unified polarity across Overview / Matrix / Tab 1 / Tab 2 / Reports (uses full product voices)
            pol_pos = len(all_sets["pos"]) if s["is_own"] else pos
            pol_neg = len(all_sets["neg"]) if s["is_own"] else neg
            pol_neu = len(all_sets["neu"]) if s["is_own"] else neu
            pol_den = max(1, prod_all_unique_labeled if s["is_own"] else prod_unique_labeled)
            pol = classify_theme_polarity(pol_pos, pol_neg, pol_neu, workspace_labeled_total=pol_den)

            if n < MATRIX_MIN_SAMPLES and not is_safe_dim:
                few = _sort_quotes([idx.voice_by_id[vid] for vid in sets["all"] if vid in idx.voice_by_id])
                cells[tid] = {
                    "samples": n,
                    "product_total_labels": prod_unique_labeled,
                    "negative_count": neg,
                    "positive_count": pos,
                    "neutral_count": neu,
                    "overall_neg_rate_pct": overall_neg_pct,
                    "overall_pos_rate_pct": overall_pos_pct,
                    "mention_rate_pct": mention_rate_pct,
                    "polarity_state": pol["state"],
                    "polarity_label_cn": pol["label_cn"],
                    "is_pure_advantage": pol["is_pure_advantage"],
                    "is_polarized": pol["is_polarized"],
                    "empty_reason": f"样本不足（{n} 条）",
                    "insufficient": True,
                    "quotes": [_quote(v, d["name"]) for v in few],
                }
                continue

            within_neg_rate, _, _ = wilson_ci(neg, n)
            within_pos_rate, _, _ = wilson_ci(pos, n)
            within_neg_pct = _pct(within_neg_rate)
            within_pos_pct = _pct(within_pos_rate)
            tone = (
                "bad"
                if (is_safe_dim and neg > 0) or overall_neg_pct >= 12.0
                else "warn"
                if overall_neg_pct >= 5.0
                else "ok"
            )
            pos_tone = "good" if pol["is_pure_advantage"] and overall_pos_pct >= 5.0 else "ok" if overall_pos_pct >= 5.0 else "low"
            quote_voices = _sort_quotes([idx.voice_by_id[vid] for vid in sets["all"] if vid in idx.voice_by_id])
            cells[tid] = {
                "samples": n,
                "product_total_labels": prod_unique_labeled,
                "is_safety": is_safe_dim,
                "negative_count": neg,
                "positive_count": pos,
                "neutral_count": neu,
                "overall_neg_rate_pct": overall_neg_pct,
                "overall_neg_ci_pct": [_pct(overall_neg_lo), _pct(overall_neg_hi)],
                "overall_pos_rate_pct": overall_pos_pct,
                "overall_pos_ci_pct": [_pct(overall_pos_lo), _pct(overall_pos_hi)],
                "mention_rate_pct": mention_rate_pct,
                "within_theme_neg_rate_pct": within_neg_pct,
                "within_theme_pos_rate_pct": within_pos_pct,
                "polarity_state": pol["state"],
                "polarity_label_cn": pol["label_cn"],
                "is_pure_advantage": pol["is_pure_advantage"],
                "is_polarized": pol["is_polarized"],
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
                "avg_rating": s["public_avg_rating"] if matrix_pub_only else s["avg_rating"],
                "samples": prod_unique_labeled or s["samples"],
                "rated_samples": s["samples"],
                "cells": cells,
            }
        )

    # Competitor median baseline on the SAME public-review unique-labeled denominator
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
                d.setdefault("polarity_state", cell.get("polarity_state"))
                d.setdefault("polarity_label_cn", cell.get("polarity_label_cn"))
                d.setdefault("is_pure_advantage", bool(cell.get("is_pure_advantage")))
                d.setdefault("is_polarized", bool(cell.get("is_polarized")))
            elif cell and cell.get("samples"):
                d.setdefault("own_samples", int(cell["samples"]))
                d.setdefault("own_neg_count", int(cell.get("negative_count", 0)))
                d.setdefault("own_pos_count", int(cell.get("positive_count", 0)))
                d.setdefault("own_total_labels", int(cell.get("product_total_labels", 0)))
                d.setdefault("polarity_state", cell.get("polarity_state"))
                d.setdefault("polarity_label_cn", cell.get("polarity_label_cn"))
                d.setdefault("is_pure_advantage", bool(cell.get("is_pure_advantage")))
                d.setdefault("is_polarized", bool(cell.get("is_polarized")))
            if med and not med.get("insufficient"):
                d.setdefault("comp_median_neg_rate_pct", float(med["overall_neg_rate_pct"]))
                d.setdefault("comp_median_pos_rate_pct", float(med["overall_pos_rate_pct"]))
                d.setdefault("comp_within_neg_rate_pct", med.get("within_theme_neg_rate_pct"))
                d.setdefault("comp_count", int(med["competitor_count"]))
            if not cell or cell.get("insufficient") or cell.get("empty_reason") or not med or med.get("insufficient"):
                continue
            delta_neg = compute_comparison_delta(float(cell["overall_neg_rate_pct"]), float(med["overall_neg_rate_pct"]), higher_is_better=False)["delta_pp"]
            delta_pos = compute_comparison_delta(float(cell["overall_pos_rate_pct"]), float(med["overall_pos_rate_pct"]), higher_is_better=True)["delta_pp"]
            sp_adv = classify_selling_point_advantage(
                str(cell.get("polarity_state") or "neutral"),
                delta_pos,
                fallback_label_cn=str(cell.get("polarity_label_cn") or "中性观察"),
            )
            cell["delta_vs_comp_neg_pp"] = delta_neg
            cell["delta_vs_comp_pos_pp"] = delta_pos
            cell["is_differentiated_advantage"] = sp_adv["is_differentiated"]
            cell["selling_point_badge_cn"] = sp_adv["label_cn"]
            d.setdefault("delta_vs_comp_neg_pp", delta_neg)
            d.setdefault("delta_vs_comp_pos_pp", delta_pos)
            d.setdefault("is_differentiated_advantage", sp_adv["is_differentiated"])
            d.setdefault("selling_point_badge_cn", sp_adv["label_cn"])

    return {
        "own_products": [_public(s) for s in summaries if s["is_own"]],
        "competitor_products": [_public(s) for s in summaries if not s["is_own"]],
        "matrix": {
            "metric": "公开评论同口径提及率" if matrix_pub_only else "所选渠道提及率",
            "caliber_note": (
                "公开评论同口径：分子分母均为去重已打标公开评论数，竞品基准取有效竞品中位数（≥ 3 款）"
                if matrix_pub_only
                else "当前已按所选渠道切片计算，去重已打标原话为唯一分母"
            ),
            "public_review_only": matrix_pub_only,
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
    orders: Sequence[Mapping[str, Any]] = (),
    include_vine: bool = False,
    window_days: Optional[int] = None,
    country_code: Optional[str] = None,
    source_domain: Optional[str] = None,
    quote_page: int = 1,
    quote_page_size: int = 50,
    quote_theme: Optional[str] = None,
    quote_sentiment: Optional[str] = None,
    quote_rating: Optional[str] = None,
    quote_lang: Optional[str] = None,
    quote_source: Optional[str] = None,
    quote_keyword: Optional[str] = None,
    quote_sort: str = "latest",
) -> Optional[Dict[str, Any]]:
    product = next((p for p in products if str(p["product_id"]) == product_id), None)
    if product is None:
        return None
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
    idx = _Index(products, filtered_voices, labels, themes, actions, orders=orders)
    all_summaries = [idx.summary(p) for p in idx.products]
    s = next(sm for sm in all_summaries if sm["product_id"] == product_id)
    health = s["_health"]
    nps = s["_nps"]

    ranked_health = sorted(
        [sm for sm in all_summaries if sm["health_score"] is not None],
        key=lambda sm: (
            -float(sm["health_score"]),
            -float(sm["avg_rating"] if sm.get("avg_rating") is not None else -1.0),
            -float(sm["nps_estimate"] if sm.get("nps_estimate") is not None else -999.0),
            -int(sm.get("rated_samples") or 0),
            str(sm.get("title") or "").lower(),
        ),
    )
    health_rank = next((i + 1 for i, sm in enumerate(ranked_health) if sm["product_id"] == product_id), None)
    ranked_rating = sorted(
        [sm for sm in all_summaries if sm["avg_rating"] is not None],
        key=lambda sm: (
            -float(sm["avg_rating"]),
            -float(sm["nps_estimate"] if sm.get("nps_estimate") is not None else -999.0),
            -int(sm.get("rated_samples") or 0),
            str(sm.get("title") or "").lower(),
        ),
    )
    rating_rank = next((i + 1 for i, sm in enumerate(ranked_rating) if sm["product_id"] == product_id), None)
    comp_summaries = [sm for sm in all_summaries if not sm["is_own"] and sm["product_id"] != product_id]
    comp_ratings = [float(sm["public_avg_rating"]) for sm in comp_summaries if sm.get("public_avg_rating") is not None]
    comp_rating_med = round(float(statistics.median(comp_ratings)), 2) if comp_ratings else None
    comp_nps_vals = [float(sm["public_nps_estimate"]) for sm in comp_summaries if sm.get("public_nps_estimate") is not None]
    comp_nps_med = round(float(statistics.median(comp_nps_vals)), 1) if len(comp_nps_vals) >= 3 else None

    # PRD v1.2 Iron Rule 4: Cross-competitor comparison uses public-review apples-to-apples unique labeled voices
    comp_overall_neg_map: Dict[str, List[float]] = defaultdict(list)
    comp_overall_pos_map: Dict[str, List[float]] = defaultdict(list)
    comp_ids = [sm["product_id"] for sm in comp_summaries]
    all_theme_ids_in_product = {str(t["theme_id"]) for t in s["_themes"]}
    for cpid in comp_ids:
        c_pub_tot = idx.unique_labeled_count(cpid, public_review_only=True)
        if c_pub_tot <= 0:
            continue
        c_pub_stats = {str(st["theme_id"]): st for st in idx.theme_stats(cpid, public_review_only=True)}
        for tid in all_theme_ids_in_product:
            st_c = c_pub_stats.get(tid)
            c_neg = int(st_c["negative_count"]) if st_c else 0
            c_pos = int(st_c["positive_count"]) if st_c else 0
            comp_overall_neg_map[tid].append(_pct(c_neg / c_pub_tot))
            comp_overall_pos_map[tid].append(_pct(c_pos / c_pub_tot))

    pub_total_countable = idx.unique_labeled_count(product_id, public_review_only=True)
    pub_theme_stats_map = {str(st["theme_id"]): st for st in idx.theme_stats(product_id, public_review_only=True)}

    label_meta_by_vid: Dict[str, Mapping[str, Any]] = {}
    all_labels_by_vid: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    neg_voices_by_theme: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    seen_neg_vid_by_theme: Dict[str, Set[str]] = defaultdict(set)
    for lb in idx.labels_by_product.get(product_id, []):
        vid = str(lb["voice_id"])
        all_labels_by_vid[vid].append(lb)
        cur = label_meta_by_vid.get(vid)
        v_obj = idx.voice_by_id.get(vid)
        vr = float(v_obj["rating"]) if (v_obj and v_obj.get("rating") is not None) else None
        s_lb = str(lb.get("sentiment") or "").lower()
        s_cur = str(cur.get("sentiment") or "").lower() if cur else ""
        lb_p0 = str(lb["theme_id"]) in P0_HARDWARE_SAFETY_THEME_IDS and s_lb != "positive"
        cur_p0 = bool(cur and str(cur["theme_id"]) in P0_HARDWARE_SAFETY_THEME_IDS and s_cur != "positive")
        # 1★ conflict guard + 4★ hardware-fault guard: never hide a negative fault label behind a positive label
        lb_neg_fault = s_lb == "negative" and (vr is None or vr <= 4.0)
        cur_neg_fault = bool(cur and s_cur == "negative" and (vr is None or vr <= 4.0))
        if cur is None:
            label_meta_by_vid[vid] = lb
        elif lb_p0 and not cur_p0:
            label_meta_by_vid[vid] = lb
        elif not cur_p0 and (lb_neg_fault and not cur_neg_fault):
            label_meta_by_vid[vid] = lb
        elif not cur_p0 and str(lb.get("label_method")) == "human" and not (vr is not None and vr <= 1.5 and s_lb == "positive"):
            label_meta_by_vid[vid] = lb
        tid = str(lb["theme_id"])
        if vid in idx.voice_by_id and s_lb == "negative" and vid not in seen_neg_vid_by_theme[tid]:
            seen_neg_vid_by_theme[tid].add(vid)
            neg_voices_by_theme[tid].append(idx.voice_by_id[vid])

    product_voices = idx.voices_by_product.get(product_id, [])
    # PRD v1.2 Denominator 1: Unique Labeled Voices (NEVER multi-label mention row count)
    total_countable = idx.unique_labeled_count(product_id)
    unlabeled_count = sum(1 for v in product_voices if str(v["voice_id"]) not in label_meta_by_vid)
    langs = Counter(str(v.get("source_lang") or "en").lower() for v in product_voices)
    domain_counts = Counter(str(v.get("source_domain") or "review").lower() for v in product_voices)
    channel_breakdown = [
        {"domain": dom, "label_cn": localize_domain(dom), "count": cnt}
        for dom, cnt in sorted(domain_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]

    safety_tids = s.get("_safety_theme_ids") or set()
    theme_rows = []
    for t in s["_themes"]:
        tid = str(t["theme_id"])
        is_safe = tid in P0_HARDWARE_SAFETY_THEME_IDS or tid in safety_tids
        neg_c = int(t["negative_count"])
        pos_c = int(t["positive_count"])
        neu_c = int(t.get("neutral_count", 0))
        tot_c = int(t["total_count"])
        ov_neg_rate, ov_neg_lo, ov_neg_hi = wilson_ci(neg_c, total_countable)
        ov_pos_rate, ov_pos_lo, ov_pos_hi = wilson_ci(pos_c, total_countable)
        ov_neg_pct = _pct(ov_neg_rate) if total_countable > 0 else 0.0
        ov_pos_pct = _pct(ov_pos_rate) if total_countable > 0 else 0.0
        within_neg_pct = _pct(neg_c / tot_c) if tot_c > 0 else 0.0
        within_pos_pct = _pct(pos_c / tot_c) if tot_c > 0 else 0.0

        # Public-review apples-to-apples rate & polarity for cross-competitor consistency (P0-05 / P1-02)
        pub_st = pub_theme_stats_map.get(tid)
        pub_neg_c = int(pub_st["negative_count"]) if pub_st else 0
        pub_pos_c = int(pub_st["positive_count"]) if pub_st else 0
        pub_neu_c = int(pub_st.get("neutral_count", 0)) if pub_st else 0
        pub_tot_c = int(pub_st["total_count"]) if pub_st else 0
        pub_neg_pct = _pct(pub_neg_c / pub_total_countable) if pub_total_countable > 0 else ov_neg_pct
        pub_pos_pct = _pct(pub_pos_c / pub_total_countable) if pub_total_countable > 0 else ov_pos_pct

        c_neg_list = comp_overall_neg_map.get(tid, [])
        c_pos_list = comp_overall_pos_map.get(tid, [])
        comp_med_neg = round(float(statistics.median(c_neg_list)), 2) if len(c_neg_list) >= 3 else None
        comp_med_pos = round(float(statistics.median(c_pos_list)), 2) if len(c_pos_list) >= 3 else None
        delta_neg = compute_comparison_delta(pub_neg_pct, comp_med_neg, higher_is_better=False)["delta_pp"]
        delta_pos = compute_comparison_delta(pub_pos_pct, comp_med_pos, higher_is_better=True)["delta_pp"]

        # Single unified polarity across Overview / Matrix / Tab 1 / Tab 2 / Reports (strict PRD >=30%/30% rule)
        pol = classify_theme_polarity(pos_c, neg_c, neu_c, workspace_labeled_total=max(1, total_countable))
        risk_tier = classify_regular_risk_tier(
            is_safety=is_safe,
            neg_count=neg_c,
            pos_count=pos_c,
            overall_neg_rate_pct=pub_neg_pct if pub_total_countable > 0 else ov_neg_pct,
            comp_median_neg_rate_pct=comp_med_neg,
            delta_vs_comp_neg_pp=delta_neg,
            workspace_labeled_total=max(1, total_countable),
        )

        sp_adv_det = classify_selling_point_advantage(
            str(pol["state"]),
            delta_pos,
            fallback_label_cn=str(pol["label_cn"]),
        )
        theme_rows.append(
            {
                "theme_id": tid,
                "name": t["name"],
                "short_name": theme_short_name(tid, str(t["name"])),
                "positive_label": positive_theme_label(tid, str(t["name"])),
                "neutral_label": neutral_theme_label(tid, str(t["name"])),
                "is_safety": is_safe,
                "is_brand_compliance": tid in BRAND_COMPLIANCE_P1_THEME_IDS,
                "is_generic_emotion": tid in GENERIC_EMOTION_THEMES,
                "polarity_state": pol["state"],
                "polarity_label_cn": pol["label_cn"],
                "is_pure_advantage": pol["is_pure_advantage"],
                "is_differentiated_advantage": sp_adv_det["is_differentiated"],
                "selling_point_badge_cn": sp_adv_det["label_cn"],
                "is_polarized": pol["is_polarized"],
                "samples": tot_c,
                "total_countable": total_countable,
                "public_total_countable": pub_total_countable,
                "public_samples": pub_tot_c,
                "public_negative_count": pub_neg_c,
                "public_positive_count": pub_pos_c,
                "negative_count": neg_c,
                "positive_count": pos_c,
                "neutral_count": neu_c,
                "overall_neg_rate_pct": ov_neg_pct,
                "overall_neg_ci_pct": [_pct(ov_neg_lo), _pct(ov_neg_hi)],
                "overall_pos_rate_pct": ov_pos_pct,
                "overall_pos_ci_pct": [_pct(ov_pos_lo), _pct(ov_pos_hi)],
                "public_neg_rate_pct": pub_neg_pct,
                "public_pos_rate_pct": pub_pos_pct,
                "within_theme_neg_rate_pct": within_neg_pct,
                "within_theme_pos_rate_pct": within_pos_pct,
                "comp_median_overall_neg_pct": comp_med_neg,
                "comp_median_overall_pos_pct": comp_med_pos,
                "delta_vs_comp_neg_pp": delta_neg,
                "delta_vs_comp_pos_pp": delta_pos,
                "negative_rate_pct": ov_neg_pct,
                "ci_pct": [_pct(ov_neg_lo), _pct(ov_neg_hi)],
                "positive_rate_pct": ov_pos_pct,
                "recommendation": risk_tier,
                "risk_tier": risk_tier,
                "sub_issues": _extract_sub_issues(
                    neg_voices_by_theme.get(tid, []),
                    sentiment="negative",
                    theme_id=tid,
                    limit=5,
                ),
            }
        )
    theme_rows.sort(
        key=lambda tr: (
            0 if (tr["is_safety"] and tr["negative_count"] > 0) else 1,
            -(tr["public_neg_rate_pct"] if tr.get("public_total_countable", 0) > 0 else tr["overall_neg_rate_pct"]),
            -(tr["public_negative_count"] if tr.get("public_total_countable", 0) > 0 else tr["negative_count"]),
            -tr["negative_count"],
            -tr["samples"],
            tr["theme_id"],
        )
    )

    # PRD v1.2 Item 6: Full-aggregate then paginate Tab 3 quotes (NEVER locked at 80/80!)
    total_quotes_count = len(product_voices)
    qt_norm = str(quote_theme or "").strip()
    qs_norm = str(quote_sentiment or "").strip().lower()
    qr_norm = str(quote_rating or "").strip().lower()
    ql_norm = str(quote_lang or "").strip().lower()
    qsrc_norm = str(quote_source or "").strip().lower()
    qkw_norm = str(quote_keyword or "").strip().lower()

    filtered_product_voices: List[Mapping[str, Any]] = []
    for v in product_voices:
        vid = str(v["voice_id"])
        v_lbs = all_labels_by_vid.get(vid, [])
        primary_lb = label_meta_by_vid.get(vid)
        if qt_norm and qt_norm != "all":
            if qt_norm == "__unlabeled__":
                if v_lbs:
                    continue
            elif not any(str(lb["theme_id"]) == qt_norm for lb in v_lbs):
                continue
        if qs_norm and qs_norm != "all":
            if not any(str(lb.get("sentiment") or "").lower() == qs_norm for lb in v_lbs):
                continue
        if qr_norm and qr_norm != "all":
            if qr_norm == "unrated":
                if v.get("rating") is not None:
                    continue
            elif qr_norm == "low":
                if v.get("rating") is None or float(v["rating"]) > 2.0:
                    continue
            elif qr_norm == "high":
                if v.get("rating") is None or float(v["rating"]) < 4.0:
                    continue
            else:
                try:
                    req_r = int(qr_norm)
                    if v.get("rating") is None or int(round(float(v["rating"]))) != req_r:
                        continue
                except ValueError:
                    pass
        if ql_norm and ql_norm != "all":
            if str(v.get("source_lang") or "en").lower() != ql_norm:
                continue
        if qsrc_norm and qsrc_norm != "all":
            dom = str(v.get("source_domain") or "review").lower()
            if qsrc_norm == "private_all":
                if dom in _PUBLIC_SOURCE_DOMAINS:
                    continue
            elif dom != qsrc_norm:
                continue
        if qkw_norm:
            blob = f"{v.get('content_redacted') or ''} {v.get('translated_zh') or ''}".lower()
            if qkw_norm not in blob:
                continue
        filtered_product_voices.append(v)

    if quote_sort == "rating_asc":
        ordered_product_voices = sorted(
            filtered_product_voices,
            key=lambda v: (float(v["rating"]) if v.get("rating") is not None else 99.0, str(v.get("occurred_at") or "")),
        )
    elif quote_sort == "rating_desc":
        ordered_product_voices = sorted(
            filtered_product_voices,
            key=lambda v: (-(float(v["rating"]) if v.get("rating") is not None else -1.0), str(v.get("occurred_at") or "")),
        )
    else:
        ordered_product_voices = sorted(
            filtered_product_voices,
            key=lambda v: (str(v.get("occurred_at") or ""), str(v.get("voice_id") or "")),
            reverse=True,
        )

    filtered_quotes_count = len(ordered_product_voices)
    safe_page_size = max(1, min(200, int(quote_page_size or 50)))
    quote_total_pages = max(1, (filtered_quotes_count + safe_page_size - 1) // safe_page_size)
    safe_page = max(1, min(quote_total_pages, int(quote_page or 1)))
    start_idx = (safe_page - 1) * safe_page_size
    page_voices = ordered_product_voices[start_idx : start_idx + safe_page_size]

    enriched_quotes = []
    for v in page_voices:
        vid = str(v["voice_id"])
        lb = label_meta_by_vid.get(vid)
        tid = str(lb["theme_id"]) if lb else None
        sent = str(lb.get("sentiment")) if lb else None
        vr = float(v["rating"]) if v.get("rating") is not None else None
        star_conflict = has_star_sentiment_conflict(vr, sent)
        if vr is not None and vr <= 1.5 and str(sent or "").lower() == "positive":
            sent = "negative"
        raw_tname = idx.theme_names.get(tid) if tid else None
        q = _quote(v, display_theme_for_sentiment(tid, raw_tname, sent))
        q["theme_id"] = tid
        q["theme_name_raw"] = raw_tname
        q["neutral_theme_name"] = neutral_theme_label(tid, raw_tname) if (tid and raw_tname) else None
        q["sentiment"] = sent
        q["is_safety"] = bool((tid in P0_HARDWARE_SAFETY_THEME_IDS or tid in safety_tids) and sent != "positive")
        q["label_method"] = str(lb.get("label_method")) if lb else None
        q["country_code"] = v.get("country_code")
        q["star_sentiment_conflict"] = star_conflict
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
        pub_nps_est = s["public_nps_estimate"]
        nps_view = {
            "estimate": nps_est,
            "public_estimate": pub_nps_est,
            "ci": [nps["ci_low"], nps["ci_high"]],
            "samples": nps["effective_n"],
            "promoters": prom,
            "passives": passives,
            "detractors": detr,
            "formula_cn": nps.get("formula_cn") or "5★ 推荐者占比 - (1~3★) 贬损者占比",
            "comp_median_nps": comp_nps_med,
            "nps_gap_vs_comp": round(pub_nps_est - comp_nps_med, 1) if (pub_nps_est is not None and comp_nps_med is not None) else None,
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
        "channel_breakdown": channel_breakdown,
        "languages": [
            {"lang": k, "lang_cn": localize_lang(k), "samples": c}
            for k, c in sorted(langs.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "total_quotes_count": total_quotes_count,
        "filtered_quotes_count": filtered_quotes_count,
        "quote_page": safe_page,
        "quote_page_size": safe_page_size,
        "quote_total_pages": quote_total_pages,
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
    """PRD v1.2 Item 4: P0 hardware/personal safety whitelist ONLY (THM-PQ-01/02/03).

    Brand trust / authenticity / certification claims (THM-ME-07/09) are explicitly excluded
    from hardware P0 and routed as P1 Brand & Compliance Risk.
    """
    tid = str(theme_info.get("theme_id") or "")
    if tid in BRAND_COMPLIANCE_P1_THEME_IDS:
        return False
    has_non_positive = any(sent != "positive" for _, sent in voices_with_sentiment)
    if has_non_positive and tid in P0_HARDWARE_SAFETY_THEME_IDS:
        return True
    if has_dedicated_safety_theme or not tid.startswith("THM-PQ-"):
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


_SPEC_SHEET_REVIEW_RE = re.compile(
    r"(hochdruck-?sprühdüsen|hepa-?filter\s+der\s+klasse|insgesamt\s+gibt\s+es\s+neun\s+verschiedene\s+programme|"
    r"26\s+high-?pressure\s+spray\s+jets|九种不同的程序|26\s*个高压喷嘴)",
    re.I,
)
_ODOR_CHEMICAL_STRONG_RE = re.compile(
    r"(weird\s+smell|burnt\s+plastic|plastic\s+smell|chemical\s+smell|plastic\s+fumes|\bodor\b|\bstink\w*|\bsmell\w*|"
    r"microplastic|plastic\s+part\w*\s+.*degrad|rust\b|toxic|异味|刺鼻|烧焦|塑料味|化学味|微塑料|生锈)",
    re.I,
)


def _pick_multilingual_quotes(
    voices: Sequence[Mapping[str, Any]],
    *,
    prefer_positive: bool,
    limit: int = 6,
    theme_id: Optional[str] = None,
    voice_theme_counts: Optional[Mapping[str, int]] = None,
) -> List[Mapping[str, Any]]:
    """Select representative multilingual quotes prioritizing topic specificity (P2-08), authentic voice length, & clean zh."""
    rule_pool = _GENERIC_POSITIVE_FACETS if prefer_positive else _GENERIC_NEGATIVE_FACETS
    theme_pats = [r[1] for r in rule_pool if theme_id and theme_id in r[2]]

    def _relevance_rank(v: Mapping[str, Any]) -> Tuple[int, int, int, int, int, float, str, str]:
        vid = str(v.get("voice_id") or "")
        raw_txt = str(v.get("content_redacted") or "")
        zh_txt = str(v.get("translated_zh") or "")
        blob = f"{raw_txt} {zh_txt}"
        # For THM-PQ-03 (odor / chemical safety), strongly prioritize explicit odor/chemical/burnt-plastic/microplastic quotes
        # ahead of generic mineral/white-residue water scale complaints.
        if theme_id == "THM-PQ-03" and not prefer_positive:
            strong_hit = 0 if _ODOR_CHEMICAL_STRONG_RE.search(blob) else 1
        else:
            strong_hit = 0 if (theme_pats and any(p.search(blob) for p in theme_pats)) else 1
        # Penalize manual/spec-sheet wall-of-text reviews (>900 chars or spec list recitals)
        is_manual_wall = 1 if (len(raw_txt) > 900 or _SPEC_SHEET_REVIEW_RE.search(blob)) else 0
        # Prefer single-theme or focused quotes (<= 2 themes) so multi-label long reviews don't drift off-topic
        t_cnt = int((voice_theme_counts or {}).get(vid, 2))
        focused = 0 if t_cnt <= 2 else (1 if t_cnt <= 3 else 2)
        zh_ok = 0 if (zh_txt and zh_txt.strip() != raw_txt.strip()) else 1
        concise_bucket = 0 if 30 <= len(zh_txt or raw_txt) <= 320 else 1
        rating_key = (
            -(float(v["rating"]) if v.get("rating") is not None else 3.0)
            if prefer_positive
            else (float(v["rating"]) if v.get("rating") is not None else 3.0)
        )
        return (strong_hit, is_manual_wall, focused, zh_ok, concise_bucket, rating_key, str(v.get("occurred_at") or ""), vid)

    ordered = sorted(voices, key=_relevance_rank)
    chosen: List[Mapping[str, Any]] = []
    seen_ids = set()
    seen_langs = set()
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


def _recommended_expert(dept_owner: str, is_safety: bool, layer: str, theme_id: str = "") -> str:
    if is_safety:
        return "产品安全与客诉响应专家"
    if str(theme_id) in BRAND_COMPLIANCE_P1_THEME_IDS:
        return "品牌增长与详情页专家"
    if layer == "opportunity":
        return _DEPT_EXPERT_OPP.get(dept_owner, "商品卖点与内容策划专家")
    return _DEPT_EXPERT_URGENT.get(dept_owner, "品控与产品改良专家")


def _role_order(dept_owner: str, is_safety: bool, tie_rank: int) -> Dict[str, int]:
    if is_safety:
        return {role: 0 for role in _ROLES}
    order: Dict[str, int] = {}
    for role in _ROLES:
        if role == "老板":
            # Boss lens ranks non-P0 urgent risks strictly by executive business impact (tie_rank = priority + neg volume/rate)
            # rather than splitting by department owner, ensuring the #1 overall pain point always surfaces first.
            order[role] = tie_rank
            continue
        pri = _ROLE_DEPT_PRIORITY[role]
        dept_rank = pri.index(dept_owner) if dept_owner in pri else len(pri)
        order[role] = (dept_rank + 1) * 100 + tie_rank
    return order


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
    """Category-agnostic dynamic action guidance per role (zero legacy single-category hardcoding)."""
    short_t = theme_short_name(theme_id, theme_name)
    if short_t == theme_name:
        short_t = theme_name[:4] if len(theme_name) > 4 else "该维度"
    if insufficient and not is_safety:
        return {
            "老板": f"当前在{short_t}维度仅收集 {numerator} 条声音，暂不按占比定级，建议先抽阅原话定性。",
            "产品": f"{short_t}样本尚不足（{numerator}/{denominator}），建议逐条核对原话细节再决定是否立项排障。",
            "品牌": f"{short_t}相关反馈条数偏少（{numerator} 条），建议持续观察是否形成跨站点口碑趋势。",
            "运营": f"{short_t}当前样本量不足以判定转化影响，建议持续监测近 21 天新增原话。",
            "客服": f"{short_t}样本较少（{numerator} 条），建议先按个案快速跟进并标记是否重复进线。",
        }

    specific_sub = next(
        (str(s["label"]) for s in sub_issues if s.get("label") and not str(s["label"]).startswith("其他")),
        None,
    )
    focus_phrase = f"「{short_t} · {specific_sub}」" if specific_sub else f"「{short_t}」"

    if is_safety:
        return {
            "老板": f"{focus_phrase}触及硬件/人身安全红线，建议立即交由{handoff_target}排查涉事批次并启动 24 小时应急预案。",
            "产品": f"针对{focus_phrase}优先复核涉事批次关键元器件、结构公差与安全保护阈值，尽快锁定硬件根因。",
            "品牌": f"针对{focus_phrase}提前准备透明安全沟通口径与主动关怀方案，防止安全舆情向站外社媒扩散。",
            "运营": f"{focus_phrase}直接威胁类目审核与上架安全，需紧盯高危退货与近期一星异动。",
            "客服": f"置顶{short_t}高敏客诉响应流程，24 小时内优先安排原单退款或换新并回收故障样机核检。",
        }

    if str(theme_id) in BRAND_COMPLIANCE_P1_THEME_IDS and layer == "urgent":
        return {
            "老板": f"{focus_phrase}属于品牌与合规舆情风险，建议交由{handoff_target}排查宣称与防伪背书缺口。",
            "产品": f"配合核查{focus_phrase}涉及的包装标识、认证文件与产品规格标注，确保实物与宣称一致。",
            "品牌": f"围绕{focus_phrase}强化官方认证、授权背书与品牌故事沟通，及时化解正品与合规顾虑。",
            "运营": f"复核各站点详情页、主图与品牌旗舰店资质展示，避免因表述歧义引发合规投诉与信任折损。",
            "客服": f"针对{short_t}咨询沉淀官方认证与溯源说明话术，快速回应买家信任关切（不按硬件故障换新处理）。",
        }

    if layer == "opportunity":
        if is_comp_counter:
            return {
                "老板": f"在{focus_phrase}上本品口碑纯净占优而竞品负面集中，建议交由{handoff_target}打造成核心差异化反击卖点。",
                "产品": f"{focus_phrase}已形成对竞品的明显体验优势，下一代迭代建议守住该核心规格基线。",
                "品牌": f"竞品在{short_t}的共性痛点反衬本品优势，适合提炼为多站点对比种草与社媒口碑素材。",
                "运营": f"建议交由{handoff_target}，将{focus_phrase}的实测对比前置至主图附图与五点描述首行拉升转化。",
                "客服": f"售前答疑涉及{short_t}顾虑时，可主动引用真实跨站点好评口碑增强下单信心。",
            }
        return {
            "老板": f"买家对{focus_phrase}持续给出纯净正向认可，建议交由{handoff_target}放大为详情页与投放核心抓手。",
            "产品": f"用户对{focus_phrase}满意度突出，下一代迭代建议保留并强化该核心体验亮点。",
            "品牌": f"围绕{focus_phrase}的多语种真实好评具备传播势能，适合沉淀为品牌证言与内容种草素材。",
            "运营": f"建议交由{handoff_target}，将{focus_phrase}写入主图卖点与高转化承接页持续验证点击率。",
            "客服": f"售前咨询中可结合{short_t}的真实好评案例回应买家选型疑问。",
        }

    lead = (
        "高频一星差评且劣于竞品中位"
        if (one_star_high and worse_than_comp)
        else "含星级样本中一星占比偏高"
        if one_star_high
        else "公开口碑负面率高于竞品中位"
        if worse_than_comp
        else "同类负面反馈持续集中"
    )
    return {
        "老板": f"{focus_phrase}{lead}，建议优先交由{handoff_target}定位根因并在上线后追踪 21 天口碑修复。",
        "产品": f"聚焦{focus_phrase}（{lead}），建议进入抽屉核验多语种原话与高频子问题，锁定结构或工艺短板。",
        "品牌": f"{focus_phrase}正在拖累复购与推荐心智，改良落地后可通过效果回看验证口碑净回升。",
        "运营": f"围绕{focus_phrase}优化详情页使用指引与预期管理，拦截误购与预期落差带来的差评退货。",
        "客服": f"针对{focus_phrase}整理标准自助排查步骤与安抚方案，降低同类问题重复进线与退货升级。",
    }


def _period_delta(
    product_labels: Sequence[Tuple[Mapping[str, Any], Mapping[str, Any]]],
    theme_id: str,
    target_sentiment: str,
    *,
    insufficient: bool,
    window_days: int = 21,
) -> Tuple[Optional[float], str, str, Dict[str, Any]]:
    """Compute 21-day delta strictly on Unique Labeled Voices (NEVER multi-label mention rows)."""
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

    cur_vids: Set[str] = set()
    prev_vids: Set[str] = set()
    cur_hit_vids: Set[str] = set()
    prev_hit_vids: Set[str] = set()
    for dt, lb, v in dated:
        vid = str(v["voice_id"])
        is_hit = str(lb["theme_id"]) == theme_id and str(lb.get("sentiment")) == target_sentiment
        if dt > cur_start:
            cur_vids.add(vid)
            if is_hit:
                cur_hit_vids.add(vid)
        elif dt > prev_start:
            prev_vids.add(vid)
            if is_hit:
                prev_hit_vids.add(vid)

    cur_total = len(cur_vids)
    prev_total = len(prev_vids)
    cur_num = len(cur_hit_vids)
    prev_num = len(prev_hit_vids)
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
    """Compute real 12-week weekly series strictly on Unique Labeled Voices."""
    dated: List[Tuple[Any, Mapping[str, Any], str]] = []
    for lb, v in product_labels:
        raw_ts = v.get("occurred_at")
        if raw_ts:
            dated.append((_parse_iso(raw_ts), lb, str(v["voice_id"])))
    if not dated:
        return []
    max_dt = max(dt for dt, _, _ in dated)
    series: List[Dict[str, Any]] = []
    for i in range(weeks - 1, -1, -1):
        end_dt = max_dt - timedelta(days=i * 7)
        start_dt = end_dt - timedelta(days=7)
        den_vids: Set[str] = set()
        num_vids: Set[str] = set()
        for dt, lb, vid in dated:
            if start_dt < dt <= end_dt:
                den_vids.add(vid)
                if str(lb["theme_id"]) == theme_id and str(lb.get("sentiment")) == target_sentiment:
                    num_vids.add(vid)
        den = len(den_vids)
        num = len(num_vids)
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
    counts: Counter = Counter(str(v.get("source_domain") or "review").lower() for v in voices)
    return [
        {"domain": dom, "label_cn": localize_domain(dom), "count": cnt}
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
    orders: Sequence[Mapping[str, Any]] = (),
    findings: Sequence[Mapping[str, Any]] = (),
) -> Dict[str, Any]:
    """Build executive health pulse for Overview cockpit with public-review apples-to-apples NPS & P0 pills."""
    idx = _Index(products, voices, labels, themes, actions, orders=orders)
    own_products = [p for p in idx.products if int(p["is_own_product"]) == 1]
    comp_products = [p for p in idx.products if int(p["is_own_product"]) == 0]
    own_summaries = [idx.summary(p) for p in own_products]
    comp_summaries = [idx.summary(p) for p in comp_products]

    own_ratings = [float(s["avg_rating"]) for s in own_summaries if s["avg_rating"] is not None]
    own_healths = [float(s["health_score"]) for s in own_summaries if s["health_score"] is not None]
    own_nps_vals = [float(s["nps_estimate"]) for s in own_summaries if s["nps_estimate"] is not None]
    own_pub_nps_vals = [float(s["public_nps_estimate"]) for s in own_summaries if s.get("public_nps_estimate") is not None]
    comp_nps_vals = [float(s["public_nps_estimate"]) for s in comp_summaries if s.get("public_nps_estimate") is not None]

    own_avg_rating = round(sum(own_ratings) / len(own_ratings), 2) if own_ratings else None
    own_health_score = round(sum(own_healths) / len(own_healths), 1) if own_healths else None
    own_nps = round(sum(own_nps_vals) / len(own_nps_vals), 1) if own_nps_vals else None
    own_pub_nps = round(sum(own_pub_nps_vals) / len(own_pub_nps_vals), 1) if own_pub_nps_vals else own_nps
    comp_nps_med = round(float(statistics.median(comp_nps_vals)), 1) if len(comp_nps_vals) >= 3 else None
    # Keep KPI 3 arithmetic 100% self-consistent: displayed own_nps_estimate - competitor_nps_median == nps_gap_vs_comp
    nps_gap = round(own_nps - comp_nps_med, 1) if (own_nps is not None and comp_nps_med is not None) else None
    pub_nps_gap = round(own_pub_nps - comp_nps_med, 1) if (own_pub_nps is not None and comp_nps_med is not None) else None

    own_nps_ci = own_summaries[0].get("nps_ci") if len(own_summaries) == 1 else None
    own_rated_samples = sum(int(s.get("rated_samples") or 0) for s in own_summaries)
    own_countable_samples = sum(int(s.get("countable_samples") or 0) for s in own_summaries)

    # 30-day rating delta on own rated voices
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

    p0_findings = [f for f in findings if f.get("layer") == "urgent" and f.get("is_safety")]
    p0_safety_count = len(p0_findings)
    # PRD v1.2 Item 4: KPI 1 safety pills aggregate ONLY concrete matched P0 short_names (max 3), NEVER 其他具体问题反馈
    p0_safety_pill_details = [
        {
            "theme_id": str(f.get("theme_id") or ""),
            "short_name": theme_short_name(str(f.get("theme_id") or ""), str(f.get("theme_name") or "")),
            "count": int(f.get("numerator") or 0),
        }
        for f in sorted(p0_findings, key=lambda x: (-int(x.get("numerator") or 0), str(x.get("theme_id") or "")))[:3]
    ]
    p0_safety_pills = [item["short_name"] for item in p0_safety_pill_details]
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
        "p0_safety_voice_count": sum(int(s.get("safety_voice_count") or 0) for s in own_summaries),
        "p0_safety_pills": p0_safety_pills,
        "p0_safety_pill_details": p0_safety_pill_details,
        "urgent_count": urgent_count,
        "own_nps_estimate": own_nps,
        "own_public_nps_estimate": own_pub_nps,
        "own_nps_ci": own_nps_ci,
        "own_rated_samples": own_rated_samples,
        "own_countable_samples": own_countable_samples,
        "competitor_nps_median": comp_nps_med,
        "nps_gap_vs_comp": nps_gap,
        "public_nps_gap_vs_comp": pub_nps_gap,
        "active_actions_count": active_actions,
        "launched_actions_count": launched_actions,
        "improved_actions_count": improved_actions,
        "relapsed_actions_count": relapsed_actions,
        "total_actions_count": len(actions),
    }


# Category-agnostic semantic facets (strictly theme-scoped; zero P0 or cross-theme leakage per Stage 1-8)
_GENERIC_NEGATIVE_FACETS: Tuple[Tuple[str, re.Pattern, frozenset], ...] = (
    (
        "电气发烫 / 过热冒烟",
        re.compile(r"(overheat\w*|very\s+hot|charging\s+port\s+.*hot|usb-?c.*hot|\bsmoke\b|\bsmell\w*\s+burn|\bburn\w*|\bspark\w*|\bmelt\w*|发烫|过热|冒烟|烧焦|漏电)", re.I),
        frozenset({"THM-PQ-01"}),
    ),
    (
        "异味刺鼻 / 化学残留",
        re.compile(r"(chemical\s+smell|plastic\s+smell|toxic|odor|stink|smell\w*|异味|刺鼻|塑料味|化学味|过敏|残留)", re.I),
        frozenset({"THM-PQ-03"}),
    ),
    (
        "边缘刮伤 / 结构碎裂风险",
        re.compile(r"(sharp|cut\b|injury|choking|pinch|shatter|microplastic|debris|划伤|割伤|尖锐|碎屑|烫伤|微塑料)", re.I),
        frozenset({"THM-PQ-02"}),
    ),
    (
        "开箱即损 / 外观破损",
        re.compile(r"(\bcrack\w*|\bbroken\s+out\s+of\s+box|\bdamaged\b|out\s+of\s+the\s+box|开箱.*坏|开箱.*破损|裂开)", re.I),
        frozenset({"THM-PQ-04"}),
    ),
    (
        "开箱无法开机 / 初始报错",
        re.compile(r"(dead\s+on\s+arrival|won'?t\s+turn\s+on|never\s+worked|error\s*code|\be\d{1,2}\b|不开机|无法启动|首次.*报错)", re.I),
        frozenset({"THM-PQ-04"}),
    ),
    (
        "漏水渗漏 / 密封失效",
        re.compile(r"(\bleak\w*|\bseal\w*|\bgasket\b|\bdrip\w*|\bspill\w*|water\s+pool|漏水|渗漏|密封|洒漏|积水)", re.I),
        frozenset({"THM-PQ-10"}),
    ),
    (
        "烘干不彻底 / 水珠残留",
        re.compile(r"(still\s+wet|not\s+dry|droplet|moisture|condensation|damp|drying\s+fail|水珠|潮湿|烘不干|未烘干|残留水)", re.I),
        frozenset({"THM-PQ-05", "THM-ME-03"}),
    ),
    (
        "清洗不彻底 / 冲刷残渍",
        re.compile(r"(residue|film|soap\s+left|not\s+clean|white\s+spot|dirty|洗不干净|冲不净|残渍|油膜)", re.I),
        frozenset({"THM-PQ-05"}),
    ),
    (
        "温控不准 / 加热或制冷偏慢",
        re.compile(r"(takes?\s+.*minutes|too\s+slow|stays?\s+cold|not\s+warm|wrong\s+temp|temperature\s+inaccurate|加热.*慢|温控不准|温度不准|还是凉|不热|偏慢)", re.I),
        frozenset({"THM-PQ-05", "THM-ME-03"}),
    ),
    (
        "喷淋 / 排水 / 水箱供水异常",
        re.compile(r"(spray\s*arm|spinner|drain\w*|water\s+tank|no\s+water|clog\w*|pump\s+fail|won'?t\s+drain|喷淋|排水|水箱|缺水|堵塞|抽水)", re.I),
        frozenset({"THM-PQ-05"}),
    ),
    (
        "运行报错 / 停机失灵",
        re.compile(r"(error\s*code|\be\d{1,2}\b|stopped\s+working|won'?t\s+turn\s+on|dead|malfunction|shut\s*off|报错|故障码|停机|失灵)", re.I),
        frozenset({"THM-PQ-05"}),
    ),
    (
        "日常拆洗繁琐 / 水垢积聚",
        re.compile(r"(hard\s+to\s+clean|scale|mineral|mold|mildew|buildup|descale|clean\w*|水垢|难清洗|发霉|积垢|拆洗)", re.I),
        frozenset({"THM-UD-07"}),
    ),
    (
        "滤网与管路清理不便",
        re.compile(r"(filter|tube|hose|tray|crevice|corner|drain|滤网|管路|死角|托盘|排水管)", re.I),
        frozenset({"THM-UD-07"}),
    ),
    (
        "批次品控波动 / 个体差异",
        re.compile(r"(defect\w*|quality\s+control|lemon|replacement\s+also|second\s+unit|批次|品控|中奖|换新.*坏)", re.I),
        frozenset({"THM-PQ-12"}),
    ),
    (
        "老化磨损 / 部件开裂",
        re.compile(r"(crack\w*|broke\s+after|snapped|peel\w*|deteriorat\w*|degrad\w*|rust\w*|worn\s+out|crumbl\w*|disintegrat\w*|shatter\w*|brittle|warp\w*|开裂|破裂|断裂|碎裂|碎成|碎渣|碎屑|脆裂|脆化|变质|粉化|不耐用|生锈|老化|变形)", re.I),
        frozenset({"THM-PQ-06"}),
    ),
    (
        "短期损毁 / 寿命未达预期",
        re.compile(r"(didn'?t\s+last|short\s+lifespan|less\s+than\s+a\s+year|few\s+months|after\s+\d+\s*(?:weeks?|months?)|within\s+\d+\s*(?:weeks?|months?)|months?\s+of\s+use|stopped\s+working|only\s+lasted|broke\s+down|不到一年|未满一年|一年.*坏|\d+\s*个月|几个月|数月|没用多久|寿命短|很快就坏|短期内坏|发生.*故障|无法工作)", re.I),
        frozenset({"THM-PQ-06"}),
    ),
    (
        "过保维修 / 配件更换受阻",
        re.compile(r"(warranty|replacement\s+part|won'?t\s+replace|refused\s+to\s+replace|out\s+of\s+warranty|claim|保修|过保|替换零件|无法更换|拒绝.*更换|理赔)", re.I),
        frozenset({"THM-PQ-06"}),
    ),
    (
        "做工粗糙 / 外观接缝瑕疵",
        re.compile(r"(cheaply\s+made|poor\s+quality|scratch\w*|seam|gap|misalign\w*|loose\s+part|flimsy|做工粗糙|接缝|毛刺|划痕|松动)", re.I),
        frozenset({"THM-PQ-08"}),
    ),
    (
        "材质单薄 / 手感偏弱",
        re.compile(r"(cheap\s+plastic|thin\s+plastic|flimsy|fragile|material|plastic\s+feel|材质差|塑料感|偏薄|手感差)", re.I),
        frozenset({"THM-PQ-09"}),
    ),
    (
        "续航衰减 / 充电故障",
        re.compile(r"(battery\s+drain|won'?t\s+charge|not\s+charging|short\s+battery|die\w*\s+fast|充不进|掉电|续航短|无法充电)", re.I),
        frozenset({"THM-PQ-07"}),
    ),
    (
        "运行噪音 / 异响震动",
        re.compile(r"(loud|noisy|noise|rattl\w*|buzz\w*|vibrat\w*|hum\w*|噪音|吵|异响|震动)", re.I),
        frozenset({"THM-PQ-11"}),
    ),
    (
        "尺寸空间 / 规格不兼容",
        re.compile(r"(doesn'?t\s+fit|does\s+not\s+fit|too\s+big|too\s+tall|too\s+small|bulky|counter\s*space|cabinet|incompatible|passt\s+nicht|放不下|占空间|不兼容|不适配|尺寸不合|规格不符)", re.I),
        frozenset({"THM-UD-06", "THM-UD-08", "THM-ME-04"}),
    ),
    (
        "排水管 / 安装设置繁琐",
        re.compile(r"(drain\s+hose|hose|sink|plumb|setup|install|assembl|排水管|安装麻烦|设置复杂|接水)", re.I),
        frozenset({"THM-UD-01", "THM-UD-02", "THM-UD-10"}),
    ),
    (
        "按键 / 界面交互不便",
        re.compile(r"(button|screen|display|touch|panel|unintuitive|interface|按键|屏幕|界面|操作复杂|看不清)", re.I),
        frozenset({"THM-UD-04", "THM-UD-05"}),
    ),
    (
        "整机售价偏高 / 性价比预期落差",
        re.compile(r"(overpriced|too\s+expensive|price\s+drop|not\s+worth|expensive\s+for|pricey|昂贵|太贵|性价比低|不值|降价|售价偏高)", re.I),
        frozenset({"THM-VP-01", "THM-VP-02", "THM-VP-07"}),
    ),
    (
        "耗材配件偏贵 / 后续使用成本高",
        re.compile(r"(tablet\w*|pod\w*|detergent|filter\w*|refill|consumable|proprietary|add\s+up|耗材|洗涤片|清洗片|滤网|配件贵|后续成本)", re.I),
        frozenset({"THM-VP-04"}),
    ),
    (
        "外箱破损 / 错漏发配件",
        re.compile(r"(crushed|damaged\s+box|missing\s+part|wrong\s+item|open\s+box|used\s+item|包装破损|压扁|缺件|少发|错发|疑似二手)", re.I),
        frozenset({"THM-LP-01", "THM-LP-02", "THM-LP-03", "THM-LP-04", "THM-LP-05", "THM-LP-06"}),
    ),
    (
        "客服响应 / 质保退换受阻",
        re.compile(r"(no\s+response|customer\s+service|warranty|refund|return\s+process|replacement|客服不回|推诿|保修|退款慢|退货难)", re.I),
        frozenset({"THM-CS-01", "THM-CS-02", "THM-CS-03", "THM-CS-04", "THM-CS-05", "THM-CS-06"}),
    ),
    (
        "正品疑虑 / 宣称与实物不符",
        re.compile(r"(fake|counterfeit|knockoff|white\s*label|not\s+as\s+described|misleading|false\s+advertis|假货|山寨|贴牌|货不对板|虚标|图文不符)", re.I),
        frozenset({"THM-ME-01", "THM-ME-03", "THM-ME-07", "THM-ME-08", "THM-ME-09"}),
    ),
)

_GENERIC_POSITIVE_FACETS: Tuple[Tuple[str, re.Pattern, frozenset], ...] = (
    (
        "省时省力 / 解放双手",
        re.compile(r"(time\s*saver|save\w*\s+.*time|life\s*saver|game\s*changer|hands?\s*free|effortless|省时|解放双手|省心|救星|太方便)", re.I),
        frozenset({"THM-ME-10", "THM-UD-03", "THM-UD-07", "THM-PQ-05"}),
    ),
    (
        "清洗洁净 / 消毒烘干彻底",
        re.compile(r"(spotless|sparkling|super\s+clean|thorough\w*\s+clean|bone\s+dry|steriliz\w*|sauber|propre|洗得很干净|洁净|烘干彻底|消毒安心)", re.I),
        frozenset({"THM-PQ-05", "THM-UD-07", "THM-PQ-03", "THM-ME-10"}),
    ),
    (
        "安装简便 / 上手顺畅",
        re.compile(r"(easy\s+to\s+set\s*up|simple\s+setup|plug\s+and\s+play|quick\s+setup|安装方便|安装简单|上手快)", re.I),
        frozenset({"THM-UD-01", "THM-UD-02"}),
    ),
    (
        "按键面板直观 / 模式切换清晰",
        re.compile(r"(button\w*|screen|display|panel|touch|control\w*|interface|timer|countdown|\bled\b|mode\s+option|cycle\s+option|setting\w*|intuitive\s+control|one\s+button|按键|按钮|屏幕|触控|面板|倒计时|界面|模式切换|一键操作)", re.I),
        frozenset({"THM-UD-04"}),
    ),
    (
        "空间紧凑 / 便携好收纳",
        re.compile(r"(compact|portable|travel|lightweight|fits?\s+well|counter\s+friendly|small\s+footprint|car\s+ride|unterwegs|diaper\s+bag|小巧|便携|省空间|好收纳|外出|车程|随身)", re.I),
        frozenset({"THM-UD-06", "THM-UD-08", "THM-UD-09"}),
    ),
    (
        "静音运行 / 低噪平稳",
        re.compile(r"(quiet|silent|whisper|low\s+noise|静音|声音小|安静)", re.I),
        frozenset({"THM-PQ-11"}),
    ),
    (
        "外观精美 / 质感扎实",
        re.compile(r"(sleek|sturdy|well\s+made|solid\s+build|high\s+quality|modern|stylish|looks?\s+great|aesthetic|做工扎实|质感好|外观好看|颜值高)", re.I),
        frozenset({"THM-PQ-06", "THM-PQ-08", "THM-PQ-09", "THM-UD-09"}),
    ),
    (
        "物超所值 / 强烈推荐复购",
        re.compile(r"(worth\s+every\s+penny|worth\s+the\s+money|highly\s+recommend|best\s+purchase|buy\s+again|物超所值|强烈推荐|值得买|回购)", re.I),
        frozenset({"THM-VP-01", "THM-VP-07", "THM-ME-10"}),
    ),
    (
        "续航持久 / 供电稳定",
        re.compile(r"(long\s+battery|great\s+battery|holds?\s+charge|lasts?\s+long|续航长|电量耐用|充电快)", re.I),
        frozenset({"THM-PQ-07"}),
    ),
    (
        "严密防漏 / 安心可靠",
        re.compile(r"(no\s+leak|leak-?proof|tight\s+seal|never\s+leaks|不漏水|防漏|密封好)", re.I),
        frozenset({"THM-PQ-10"}),
    ),
    (
        "售后响应快 / 服务贴心",
        re.compile(r"(great\s+customer\s+service|helpful\s+support|quick\s+replacement|responsive|客服很好|售后给力|换货快)", re.I),
        frozenset({"THM-CS-01", "THM-CS-02", "THM-CS-05", "THM-CS-06", "THM-CS-10"}),
    ),
)

_EN_NGRAM_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "have", "from", "they", "were", "been", "very",
    "just", "only", "when", "what", "will", "would", "could", "should", "about", "after", "before",
    "into", "over", "than", "then", "them", "there", "their", "your", "ours", "more", "some",
    "much", "really", "still", "even", "also", "back", "does", "didn", "dont", "cant", "wont",
    "product", "item", "unit", "machine", "device", "thing", "bought", "ordered", "received",
    "months", "month", "weeks", "week", "days", "day", "times", "time", "used", "using", "use",
})


def _extract_sub_issues(
    voices: Sequence[Mapping[str, Any]],
    *,
    sentiment: str = "negative",
    theme_id: Optional[str] = None,
    limit: int = 5,
) -> List[Dict[str, Any]]:
    """Category-agnostic semantic sub-clusterer obeying PRD 6.2 #3 guardrails.

    - Strictly requires theme voices >= 5 AND concrete subcluster count >= 2 across ALL themes (including P0).
    - Keeps Top 5 concrete subclusters; suppresses generic `其他` catch-all unless unmatched share <= 25% and >= 2 concrete facets exist.
    """
    n_voices = len(voices)
    if n_voices == 0:
        return []
    is_positive = str(sentiment or "").lower() == "positive"
    min_theme_n = int(SUBCLUSTER_CONFIG["min_theme_voices"])
    min_cluster_n = int(SUBCLUSTER_CONFIG["min_cluster_voices"])
    max_clusters = min(limit, int(SUBCLUSTER_CONFIG["max_clusters"]))
    if n_voices < min_theme_n:
        return []

    rule_pool = _GENERIC_POSITIVE_FACETS if is_positive else _GENERIC_NEGATIVE_FACETS
    scoped_rules = [r for r in rule_pool if theme_id and theme_id in r[2]]
    if not scoped_rules:
        return []
    active_rules = scoped_rules

    counts: Counter = Counter()
    unmatched_blobs: List[str] = []
    for v in voices:
        blob = f"{v.get('content_redacted') or ''} {v.get('translated_zh') or ''}"
        if not blob.strip():
            continue
        matched = False
        for label, pat, _ in active_rules:
            if pat.search(blob):
                counts[label] += 1
                matched = True
        if not matched:
            unmatched_blobs.append(blob)

    concrete = [
        {"label": lbl, "count": cnt}
        for lbl, cnt in counts.most_common(max_clusters)
        if cnt >= min_cluster_n
    ]

    # PRD 6.2 #3 purity guardrail (P1-01 / P2-02): NEVER fall back to raw Chinese n-gram fragments;
    # only structured semantic facets meeting min_cluster_n are returned, and catch-all `其他` is suppressed
    # unless unmatched share <= 25% AND >= 2 concrete facets already exist.
    if not concrete:
        return []
    matched_n = n_voices - len(unmatched_blobs)
    unmatched_share = (len(unmatched_blobs) / n_voices) if n_voices > 0 else 0.0
    if (
        len(concrete) >= 2
        and unmatched_share <= float(SUBCLUSTER_CONFIG["max_other_share"])
        and len(unmatched_blobs) >= min_cluster_n
        and len(concrete) < max_clusters
        and matched_n >= min_cluster_n
    ):
        concrete.append(
            {
                "label": "其他正向细分反馈" if is_positive else "其他细分反馈",
                "count": len(unmatched_blobs),
            }
        )
    return concrete[:max_clusters]


def _competitor_theme_baselines(
    idx: _Index,
) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Tuple[int, float]], Dict[str, Tuple[int, float]]]:
    """Compute public-review apples-to-apples competitor medians using Unique Labeled Voices.

    1) Within-theme negative rate median (>= 3 qualifying competitors with >= 3 review voices);
    2) Overall public-review negative mention rate median across ALL valid competitors;
    3) Overall public-review positive mention rate median across ALL valid competitors.
    """
    comp_products = [p for p in idx.products if int(p["is_own_product"]) == 0]
    prod_by_id = {str(p["product_id"]): p for p in comp_products}
    comp_rates: Dict[str, List[float]] = defaultdict(list)
    comp_neg_voices: Dict[str, List[Tuple[Mapping[str, Any], Mapping[str, Any]]]] = defaultdict(list)
    comp_prod_totals: Dict[str, int] = {}
    comp_prod_theme_neg: Dict[str, Dict[str, int]] = {}
    comp_prod_theme_pos: Dict[str, Dict[str, int]] = {}
    all_seen_themes: Set[str] = set()

    for p in comp_products:
        pid = str(p["product_id"])
        pub_total = idx.unique_labeled_count(pid, public_review_only=True)
        if pub_total <= 0:
            continue
        comp_prod_totals[pid] = pub_total
        comp_prod_theme_neg[pid] = {}
        comp_prod_theme_pos[pid] = {}

        # Deduplicate per theme by voice_id strictly on public reviews
        by_t_all: Dict[str, Set[str]] = defaultdict(set)
        by_t_neg: Dict[str, Set[str]] = defaultdict(set)
        by_t_pos: Dict[str, Set[str]] = defaultdict(set)
        for lb in idx.labels_by_product.get(pid, []):
            vid = str(lb["voice_id"])
            v = idx.voice_by_id.get(vid)
            if v is None or str(v.get("source_domain") or "review").lower() != "review":
                continue
            tid = str(lb["theme_id"])
            all_seen_themes.add(tid)
            by_t_all[tid].add(vid)
            sent_l = str(lb.get("sentiment") or "").lower()
            if sent_l == "negative":
                by_t_neg[tid].add(vid)
            elif sent_l == "positive":
                by_t_pos[tid].add(vid)

        for tid, all_vids in by_t_all.items():
            neg_vids = by_t_neg.get(tid, set())
            pos_vids = by_t_pos.get(tid, set())
            comp_prod_theme_neg[pid][tid] = len(neg_vids)
            comp_prod_theme_pos[pid][tid] = len(pos_vids)
            if len(all_vids) >= MATRIX_MIN_SAMPLES:
                comp_rates[tid].append(_pct(len(neg_vids) / len(all_vids)))
            for nvid in sorted(neg_vids):
                if nvid in idx.voice_by_id:
                    comp_neg_voices[tid].append((idx.voice_by_id[nvid], prod_by_id[pid]))

    for p in idx.products:
        for lb in idx.labels_by_product.get(str(p["product_id"]), []):
            all_seen_themes.add(str(lb["theme_id"]))

    mention_medians: Dict[str, Tuple[int, float]] = {}
    pos_mention_medians: Dict[str, Tuple[int, float]] = {}
    if len(comp_prod_totals) >= 3:
        n_comp = len(comp_prod_totals)
        for tid in all_seen_themes:
            neg_shares = [
                _pct(comp_prod_theme_neg[pid].get(tid, 0) / tot)
                for pid, tot in comp_prod_totals.items()
                if tot > 0
            ]
            pos_shares = [
                _pct(comp_prod_theme_pos[pid].get(tid, 0) / tot)
                for pid, tot in comp_prod_totals.items()
                if tot > 0
            ]
            mention_medians[tid] = (n_comp, round(float(statistics.median(neg_shares)), 2))
            pos_mention_medians[tid] = (n_comp, round(float(statistics.median(pos_shares)), 2))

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
            "median_pos_mention_rate_pct": pos_mention_medians[tid][1] if tid in pos_mention_medians else None,
            "pain_count": len(pain_pairs),
            "pain_quotes": [_format_finding_quote(v, tname, prod_for_vid[v["voice_id"]]) for v in picked],
        }
    return baselines, mention_medians, pos_mention_medians


def build_effect_attribution_series(
    products: Sequence[Mapping[str, Any]],
    voices: Sequence[Mapping[str, Any]],
    labels: Sequence[Mapping[str, Any]],
    actions: Sequence[Mapping[str, Any]],
    *,
    weeks: int = 7,
) -> Dict[str, Any]:
    """Build real weekly reputation trend series strictly on public-review apples-to-apples vs competitor MEDIAN.

    PRD v1.2 Iron Rule 4:
    - Own vs competitor DID curve uses ONLY public reviews (`source_domain == 'review'`) so private
      support tickets never systematically drag down own positive rate by 15-20pp.
    - Synchronizes own & competitor active window end date so the competitor dashed curve never drops off early.
    - Returns own private-channel before/after summary separately for transparent tracking.
    """
    clean_voices = [
        v for v in voices if not is_textless_order_log(v.get("content_redacted"), v.get("source_domain"))
    ]
    own_ids = {str(p["product_id"]) for p in products if int(p["is_own_product"]) == 1}
    comp_ids = {str(p["product_id"]) for p in products if int(p["is_own_product"]) == 0}
    countable = countable_labels(labels)
    sent_by_vid: Dict[str, str] = {}
    for lb in countable:
        vid = str(lb["voice_id"])
        if vid not in sent_by_vid or str(lb.get("label_method")) == "human":
            sent_by_vid[vid] = str(lb.get("sentiment") or "neutral").lower()

    def _is_positive(v: Mapping[str, Any]) -> bool:
        if v.get("rating") is not None:
            return float(v["rating"]) >= 4.0
        sent = sent_by_vid.get(str(v["voice_id"]))
        return sent == "positive"

    # Public reviews ONLY for apples-to-apples cross-competitor comparison
    own_pub_dated = [
        (_parse_iso(v["occurred_at"]), v)
        for v in clean_voices
        if str(v.get("product_id")) in own_ids
        and str(v.get("source_domain") or "review").lower() == "review"
        and v.get("occurred_at")
        and (v.get("rating") is not None or str(v["voice_id"]) in sent_by_vid)
    ]
    comp_pub_dated = [
        (_parse_iso(v["occurred_at"]), v)
        for v in clean_voices
        if str(v.get("product_id")) in comp_ids
        and str(v.get("source_domain") or "review").lower() == "review"
        and v.get("occurred_at")
        and (v.get("rating") is not None or str(v["voice_id"]) in sent_by_vid)
    ]
    own_priv_dated = [
        (_parse_iso(v["occurred_at"]), v)
        for v in clean_voices
        if str(v.get("product_id")) in own_ids
        and str(v.get("source_domain") or "review").lower() not in _PUBLIC_SOURCE_DOMAINS
        and v.get("occurred_at")
    ]

    if not own_pub_dated and not comp_pub_dated:
        return {
            "has_live_series": False,
            "has_intervention": False,
            "metric_name_cn": "公开评论正面占比（同口径）",
            "caliber_note_cn": "本品与竞品均按公开评论同口径对比，竞品取有效竞品中位数",
            "control_label_cn": "竞品中位（公开评论）",
            "own_samples": 0,
            "control_samples": 0,
            "own_positive_pct": None,
            "control_positive_pct": None,
            "full_period_own_positive_pct": None,
            "full_period_control_positive_pct": None,
            "own_nps_estimate": None,
            "comp_nps_median": None,
            "private_channel_summary": {
                "samples": len(own_priv_dated),
                "total_records": len(own_priv_dated),
                "negative_count": 0,
                "positive_count": 0,
                "before_count": 0,
                "after_count": 0,
                "note_cn": f"本品私有工单/退货共 {len(own_priv_dated)} 条，单独追踪改前与改后，不混入公开评论竞品对标曲线",
            },
            "series": [],
        }

    # Synchronize active window end date to overlapping latest review date so competitor line never truncates early
    own_max = max((dt for dt, _ in own_pub_dated), default=None)
    comp_max = max((dt for dt, _ in comp_pub_dated), default=None)
    if own_max and comp_max:
        max_dt = min(own_max, comp_max)
        # If there is no overlap within the last `weeks`, fall back to latest own date
        if not any(dt > max_dt - timedelta(days=weeks * 7) for dt, _ in own_pub_dated):
            max_dt = own_max
    else:
        max_dt = own_max or comp_max

    launched_dts = [_parse_iso(a["launched_at"]) for a in actions if a.get("launched_at")]
    intervention_dt = min(launched_dts) if launched_dts else None

    full_own_pos_pct = (
        round(sum(1 for _, v in own_pub_dated if _is_positive(v)) / len(own_pub_dated) * 100.0, 1)
        if own_pub_dated
        else None
    )
    comp_pos_by_prod: List[float] = []
    for cpid in sorted(comp_ids):
        c_vs = [v for _, v in comp_pub_dated if str(v["product_id"]) == cpid]
        if c_vs:
            comp_pos_by_prod.append(round(sum(1 for v in c_vs if _is_positive(v)) / len(c_vs) * 100.0, 1))
    full_comp_pos_median = round(float(statistics.median(comp_pos_by_prod)), 1) if comp_pos_by_prod else None

    # Unified rated NPS matching Overview/Products/Single-Product/Reports 100% identically
    pub_voices_only = [v for v in clean_voices if str(v.get("source_domain") or "review").lower() == "review"]
    own_nps_list = []
    comp_nps_list = []
    for p in products:
        pid_s = str(p["product_id"])
        is_own_p = int(p.get("is_own_product", 0)) == 1
        res_nps = product_nps(pid_s, clean_voices if is_own_p else pub_voices_only, labels)
        if res_nps is None:
            continue
        if is_own_p:
            own_nps_list.append(float(res_nps["calibrated_nps"]))
        else:
            comp_nps_list.append(float(res_nps["calibrated_nps"]))
    own_nps_est = round(sum(own_nps_list) / len(own_nps_list), 1) if own_nps_list else None
    comp_nps_med = round(float(statistics.median(comp_nps_list)), 1) if len(comp_nps_list) >= 3 else None

    series: List[Dict[str, Any]] = []
    has_intervention = False
    window_start_dt = max_dt - timedelta(days=weeks * 7)
    min_per_comp_wk = int(EFFECT_WEEKLY_CONFIG["min_per_comp_samples_per_week"])
    min_comp_prods_wk = int(EFFECT_WEEKLY_CONFIG["min_comp_products_for_weekly_median"])
    min_ctrl_wk_n = int(EFFECT_WEEKLY_CONFIG["min_weekly_control_samples"])
    any_control_pooled = False
    for i in range(weeks - 1, -1, -1):
        end_dt = max_dt - timedelta(days=i * 7)
        start_dt = end_dt - timedelta(days=7)
        own_wk = [v for dt, v in own_pub_dated if start_dt < dt <= end_dt]
        comp_wk = [v for dt, v in comp_pub_dated if start_dt < dt <= end_dt]
        t_val = round(sum(1 for v in own_wk if _is_positive(v)) / len(own_wk) * 100.0, 1) if own_wk else None
        wk_comp_rates_qualified: List[float] = []
        for cpid in sorted(comp_ids):
            c_wk_vs = [v for v in comp_wk if str(v["product_id"]) == cpid]
            if len(c_wk_vs) >= min_per_comp_wk:
                wk_comp_rates_qualified.append(sum(1 for v in c_wk_vs if _is_positive(v)) / len(c_wk_vs) * 100.0)
        ctrl_pooled = False
        if len(wk_comp_rates_qualified) >= min_comp_prods_wk:
            c_val = round(float(statistics.median(wk_comp_rates_qualified)), 1)
        elif comp_wk:
            # Guardrail: when individual competitor SKUs have only 1-2 reviews/week, unweighted SKU median
            # quantizes artificially to 100%; aggregate weekly competitor pool instead and mark small-sample.
            c_val = round(sum(1 for v in comp_wk if _is_positive(v)) / len(comp_wk) * 100.0, 1)
            ctrl_pooled = True
            any_control_pooled = True
        else:
            c_val = None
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
                "control_small_sample": bool(comp_wk and (len(comp_wk) < min_ctrl_wk_n or ctrl_pooled)),
                "control_pooled": ctrl_pooled,
                "isIntervention": is_int,
            }
        )

    # Single unified private-channel counter shared 100% identically with Reports #7 (eliminates 62 vs 57 split!)
    priv_summary = summarize_private_channel_voices(clean_voices, labels, own_product_ids=sorted(own_ids))
    priv_pre = priv_post = 0
    if intervention_dt:
        priv_pre = sum(1 for dt, _ in own_priv_dated if dt <= intervention_dt)
        priv_post = sum(1 for dt, _ in own_priv_dated if dt > intervention_dt)

    window_own_samples = sum(int(pt["own_samples"]) for pt in series)
    window_comp_samples = sum(int(pt["control_samples"]) for pt in series)
    own_pub_labeled_n = sum(1 for _, v in own_pub_dated if str(v["voice_id"]) in sent_by_vid)
    comp_n_label = len(comp_pos_by_prod)
    own_latest_str = own_max.strftime("%Y-%m-%d") if own_max else None
    window_end_str = max_dt.strftime("%Y-%m-%d")
    window_trunc_note = (
        f" · 已按本品与竞品共同覆盖期截齐至 {window_end_str}（本品最新样本至 {own_latest_str}）"
        if (own_max and max_dt and own_max.date() > max_dt.date())
        else ""
    )
    pooled_guard_note = (
        " · 单周单款竞品样本稀疏周已自动切换为周度竞品合算正面率以防中位失真"
        if any_control_pooled
        else ""
    )
    return {
        "has_live_series": True,
        "has_intervention": has_intervention,
        "metric_name_cn": "公开评论正面占比（同口径）",
        "caliber_note_cn": f"公开评论同口径对比 · 全周期竞品基准取 {comp_n_label} 款竞品中位{window_trunc_note}{pooled_guard_note}",
        "control_label_cn": f"{comp_n_label} 款竞品对照（公开评论）" if any_control_pooled else (f"{comp_n_label} 款竞品中位（公开评论）" if comp_n_label else "竞品中位"),
        "own_samples": len(own_pub_dated),
        "own_labeled_samples": own_pub_labeled_n,
        "own_latest_date": own_latest_str,
        "window_own_samples": window_own_samples,
        "window_control_samples": window_comp_samples,
        "control_samples": len(comp_pub_dated),
        "own_positive_pct": full_own_pos_pct,
        "control_positive_pct": full_comp_pos_median,
        "full_period_own_positive_pct": full_own_pos_pct,
        "full_period_control_positive_pct": full_comp_pos_median,
        "window_start": window_start_dt.strftime("%Y-%m-%d"),
        "window_end": window_end_str,
        "own_nps_estimate": own_nps_est,
        "comp_nps_median": comp_nps_med,
        "private_channel_summary": {
            **priv_summary,
            "before_count": priv_pre,
            "after_count": priv_post,
        },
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
    """Build per-action attribution on public-review apples-to-apples vs competitor MEDIAN + separate private delta."""
    clean_voices = [
        v for v in voices if not is_textless_order_log(v.get("content_redacted"), v.get("source_domain"))
    ]
    idx = _Index(products, clean_voices, labels, themes, [action])
    pid = str(action.get("product_id") or "")
    tid = str(action.get("theme_id") or "").strip() or None
    product = next((p for p in idx.products if str(p["product_id"]) == pid), None)
    product_title = str(product["title"]) if product else pid
    theme_name = idx.theme_names.get(tid, tid) if tid else None
    comp_ids = {str(p["product_id"]) for p in idx.products if int(p["is_own_product"]) == 0}

    # Deduplicated public-review records per product (one record per unique voice_id)
    def _collect_pub_records(target_pid: str) -> List[Tuple[Any, Mapping[str, Any], bool]]:
        out: List[Tuple[Any, Mapping[str, Any], bool]] = []
        if tid:
            neg_vids: Set[str] = set()
            all_vids: Set[str] = set()
            for lb in idx.labels_by_product.get(target_pid, []):
                vid = str(lb["voice_id"])
                v = idx.voice_by_id.get(vid)
                if not v or not v.get("occurred_at") or str(v.get("source_domain") or "review").lower() != "review":
                    continue
                all_vids.add(vid)
                if str(lb["theme_id"]) == tid and str(lb.get("sentiment") or "").lower() == "negative":
                    neg_vids.add(vid)
            for vid in all_vids:
                v = idx.voice_by_id[vid]
                out.append((_parse_iso(v["occurred_at"]), v, vid in neg_vids))
        else:
            for v in idx.voices_by_product.get(target_pid, []):
                if not v.get("occurred_at") or v.get("rating") is None or str(v.get("source_domain") or "review").lower() != "review":
                    continue
                out.append((_parse_iso(v["occurred_at"]), v, float(v["rating"]) <= 2.0))
        return out

    own_recs = _collect_pub_records(pid)
    comp_recs_by_pid: Dict[str, List[Tuple[Any, Mapping[str, Any], bool]]] = {
        cpid: _collect_pub_records(cpid) for cpid in sorted(comp_ids)
    }
    own_dts = [dt for dt, _, _ in own_recs]
    comp_dts = [dt for recs in comp_recs_by_pid.values() for dt, _, _ in recs]
    launched_dt = _parse_iso(action["launched_at"]) if action.get("launched_at") else None
    created_dt = _parse_iso(action["created_at"]) if action.get("created_at") else None
    anchor_dt = launched_dt or created_dt

    scope_label = f"{product_title} · {theme_name}" if theme_name else f"{product_title} · 整体负面率"

    snap_pub_rate = (
        snapshot.get("baseline_public_rate_pct")
        if snapshot and snapshot.get("baseline_public_rate_pct") is not None
        else (snapshot.get("baseline_rate_pct") if snapshot else None)
    )
    snap_pub_samples = (
        int(snapshot.get("baseline_public_samples") or 0)
        if snapshot and snapshot.get("baseline_public_samples") is not None
        else (int(snapshot.get("baseline_samples") or 0) if snapshot else 0)
    )

    if not own_dts and not comp_dts:
        return {
            "action_id": action["action_id"],
            "product_id": pid,
            "product_title": product_title,
            "theme_id": tid,
            "theme_name": theme_name,
            "scope_label": scope_label,
            "metric_label": f"「{theme_name}」公开评论负面提及率" if theme_name else "商品公开差评率",
            "has_live_series": False,
            "has_intervention": launched_dt is not None,
            "before_rate_pct": snap_pub_rate,
            "after_rate_pct": None,
            "own_delta_pp": None,
            "control_delta_pp": None,
            "net_delta_pp": None,
            "before_samples": snap_pub_samples,
            "after_samples": 0,
            "before_quotes": [],
            "after_quotes": [],
            "baseline_snapshot": dict(snapshot) if snapshot else None,
            "series": [],
        }

    own_max = max(own_dts) if own_dts else None
    comp_max = max(comp_dts) if comp_dts else None
    if own_max and comp_max and launched_dt is None:
        max_dt = min(own_max, comp_max)
    else:
        max_dt = max([d for d in (own_max, comp_max, launched_dt) if d is not None])

    series: List[Dict[str, Any]] = []
    has_int_in_series = False
    min_per_comp_wk = int(EFFECT_WEEKLY_CONFIG["min_per_comp_samples_per_week"])
    min_comp_prods_wk = int(EFFECT_WEEKLY_CONFIG["min_comp_products_for_weekly_median"])
    min_ctrl_wk_n = int(EFFECT_WEEKLY_CONFIG["min_weekly_control_samples"])
    for i in range(weeks - 1, -1, -1):
        end_dt = max_dt - timedelta(days=i * 7)
        start_dt = end_dt - timedelta(days=7)
        w_own = [neg for dt, _, neg in own_recs if start_dt < dt <= end_dt]
        wk_comp_rates_qual: List[float] = []
        wk_comp_all: List[bool] = []
        for recs in comp_recs_by_pid.values():
            w_c = [neg for dt, _, neg in recs if start_dt < dt <= end_dt]
            if w_c:
                wk_comp_all.extend(w_c)
                if len(w_c) >= min_per_comp_wk:
                    wk_comp_rates_qual.append((sum(1 for x in w_c if x) / len(w_c)) * 100.0)
        t_val = round((sum(1 for x in w_own if x) / len(w_own)) * 100.0, 1) if w_own else None
        ctrl_pooled = False
        if len(wk_comp_rates_qual) >= min_comp_prods_wk:
            c_val = round(float(statistics.median(wk_comp_rates_qual)), 1)
        elif wk_comp_all:
            c_val = round((sum(1 for x in wk_comp_all if x) / len(wk_comp_all)) * 100.0, 1)
            ctrl_pooled = True
        else:
            c_val = None
        is_int = bool(launched_dt and start_dt < launched_dt <= end_dt)
        if is_int:
            has_int_in_series = True
        series.append(
            {
                "label": end_dt.strftime("%m/%d"),
                "treatment": t_val,
                "control": c_val,
                "own_samples": len(w_own),
                "control_samples": len(wk_comp_all),
                "control_small_sample": bool(wk_comp_all and (len(wk_comp_all) < min_ctrl_wk_n or ctrl_pooled)),
                "control_pooled": ctrl_pooled,
                "isIntervention": is_int,
            }
        )

    if anchor_dt is not None:
        pre_own = [(v, neg) for dt, v, neg in own_recs if dt <= anchor_dt]
        post_own = [(v, neg) for dt, v, neg in own_recs if dt > anchor_dt]
        pre_cmp_rates = []
        post_cmp_rates = []
        for recs in comp_recs_by_pid.values():
            pre_c = [neg for dt, _, neg in recs if dt <= anchor_dt]
            post_c = [neg for dt, _, neg in recs if dt > anchor_dt]
            if pre_c:
                pre_cmp_rates.append((sum(1 for n in pre_c if n) / len(pre_c)) * 100.0)
            if post_c:
                post_cmp_rates.append((sum(1 for n in post_c if n) / len(post_c)) * 100.0)
    else:
        pre_own, post_own, pre_cmp_rates, post_cmp_rates = [(v, neg) for _, v, neg in own_recs], [], [], []

    computed_pre_rate = (
        round((sum(1 for _, n in pre_own if n) / len(pre_own)) * 100.0, 1) if pre_own else None
    )
    before_rate = (
        round(float(snap_pub_rate), 1)
        if snap_pub_rate is not None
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
    pre_cmp_med = float(statistics.median(pre_cmp_rates)) if pre_cmp_rates else None
    post_cmp_med = float(statistics.median(post_cmp_rates)) if post_cmp_rates else None
    control_delta = (
        round(post_cmp_med - pre_cmp_med, 1)
        if (pre_cmp_med is not None and post_cmp_med is not None)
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

    priv_sum_action = summarize_private_channel_voices(clean_voices, labels, own_product_ids=[pid])
    return {
        "action_id": action["action_id"],
        "product_id": pid,
        "product_title": product_title,
        "theme_id": tid,
        "theme_name": theme_name,
        "scope_label": scope_label,
        "metric_label": f"「{theme_name}」公开评论负面提及率" if theme_name else "商品公开差评率",
        "has_live_series": True,
        "has_intervention": has_int_in_series or launched_dt is not None,
        "before_rate_pct": before_rate,
        "after_rate_pct": after_rate,
        "own_delta_pp": own_delta,
        "control_delta_pp": control_delta,
        "net_delta_pp": net_delta,
        "before_samples": len(pre_own) or snap_pub_samples,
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
        "private_channel_summary": priv_sum_action,
        "series": series,
    }


def _deduplicate_card_lead_quotes(items: List[Dict[str, Any]]) -> None:
    """PRD v1.2 Item 5: Globally deduplicate representative lead quote (`quotes[0]`) by voice_id across visible focus cards."""
    used_lead_ids: Set[str] = set()
    for item in items:
        quotes = item.get("quotes") or []
        if not quotes:
            continue
        chosen_idx = next(
            (i for i, q in enumerate(quotes) if str(q.get("voice_id") or "") not in used_lead_ids),
            0,
        )
        if chosen_idx > 0:
            quotes[0], quotes[chosen_idx] = quotes[chosen_idx], quotes[0]
        lead_vid = str(quotes[0].get("voice_id") or "")
        if lead_vid:
            used_lead_ids.add(lead_vid)


def build_overview_findings(
    products: Sequence[Mapping[str, Any]],
    voices: Sequence[Mapping[str, Any]],
    labels: Sequence[Mapping[str, Any]],
    themes: Sequence[Mapping[str, Any]],
    actions: Sequence[Mapping[str, Any]],
    *,
    orders: Sequence[Mapping[str, Any]] = (),
    include_vine: bool = False,
    window_days: Optional[int] = None,
    country_code: Optional[str] = None,
    source_domain: Optional[str] = None,
    confirmed_keys: Optional[Set[str]] = None,
    include_all: bool = False,
) -> Dict[str, Any]:
    """Build Layer-1 (urgent) & Layer-2 (opportunity) findings with PRD v1.2 unified denominators,
    P0 hardware safety whitelist, unified 3-state polarity state machine, and same-screen quote dedup."""
    own_pids = {str(p["product_id"]) for p in products if int(p.get("is_own_product") or 0) == 1}
    filtered_voices, filter_meta = filter_voices(
        voices,
        include_vine=include_vine,
        window_days=window_days,
        country_code=country_code,
        source_domain=source_domain,
        sources_scope_product_ids=own_pids or None,
    )
    idx = _Index(products, filtered_voices, labels, themes, actions, orders=orders)
    theme_meta = idx.theme_meta

    own_products = [p for p in idx.products if int(p["is_own_product"]) == 1]
    primary_product_id = (
        str(own_products[0]["product_id"])
        if own_products
        else (str(idx.products[0]["product_id"]) if idx.products else None)
    )

    candidate_products = [p for p in own_products if idx.labels_by_product.get(str(p["product_id"]))]
    if not candidate_products:
        candidate_products = [p for p in idx.products if idx.labels_by_product.get(str(p["product_id"]))]

    comp_baselines, comp_mention_medians, comp_pos_mention_medians = _competitor_theme_baselines(idx)
    urgent_candidates: List[Dict[str, Any]] = []
    opp_candidates: List[Dict[str, Any]] = []
    own_pub_theme_stats: Dict[str, Dict[str, Any]] = {}
    own_pub_labeled_total = 0

    for product in candidate_products:
        pid = str(product["product_id"])
        prod_labels = [
            (lb, idx.voice_by_id[lb["voice_id"]])
            for lb in idx.labels_by_product.get(pid, [])
            if lb["voice_id"] in idx.voice_by_id
        ]
        # PRD v1.2 Denominator 1: Unique Labeled Voices (NEVER multi-label mention row count)
        denominator = idx.unique_labeled_count(pid)
        if denominator == 0:
            continue
        insufficient = denominator < FINDING_MIN_SAMPLES

        pub_denominator = idx.unique_labeled_count(pid, public_review_only=True)
        pub_stats_map = {str(st["theme_id"]): st for st in idx.theme_stats(pid, public_review_only=True)}
        if int(product["is_own_product"]) == 1 and own_pub_labeled_total == 0:
            own_pub_labeled_total = pub_denominator
            own_pub_theme_stats = pub_stats_map

        by_theme: Dict[str, List[Tuple[Mapping[str, Any], Mapping[str, Any]]]] = defaultdict(list)
        for lb, v in prod_labels:
            by_theme[str(lb["theme_id"])].append((lb, v))

        prod_dedicated_safety_vids = {
            str(lb["voice_id"])
            for lb, _ in prod_labels
            if str(lb.get("sentiment") or "").lower() != "positive"
            and str(lb["theme_id"]) in P0_HARDWARE_SAFETY_THEME_IDS
        }
        prod_has_dedicated_safety = len(prod_dedicated_safety_vids) > 0

        for tid, items in by_theme.items():
            tmeta = theme_meta.get(
                tid,
                {
                    "theme_id": tid,
                    "name_cn": idx.theme_names.get(tid, "未命名主题"),
                    "risk_level": "P2",
                    "dept_owner": "Quality & Compliance",
                },
            )
            tname = str(tmeta.get("name_cn") or idx.theme_names.get(tid, "未命名主题"))
            short_t = theme_short_name(tid, tname)
            dept_owner = str(tmeta.get("dept_owner") or "Quality & Compliance")
            risk_level = str(tmeta.get("risk_level") or "P2").upper()
            is_brand_p1 = tid in BRAND_COMPLIANCE_P1_THEME_IDS

            # Deduplicate voices per sentiment within this theme
            neg_v_map: Dict[str, Mapping[str, Any]] = {}
            pos_v_map: Dict[str, Mapping[str, Any]] = {}
            neu_v_map: Dict[str, Mapping[str, Any]] = {}
            nonpos_v_map: Dict[str, Mapping[str, Any]] = {}
            for lb, v in items:
                vid = str(v["voice_id"])
                sent = str(lb.get("sentiment") or "neutral").lower()
                if sent == "negative":
                    neg_v_map[vid] = v
                    nonpos_v_map[vid] = v
                elif sent == "positive":
                    pos_v_map[vid] = v
                else:
                    neu_v_map[vid] = v
                    nonpos_v_map[vid] = v

            voices_with_sent = [(v, str(lb.get("sentiment") or "neutral").lower()) for lb, v in items]
            is_safety = _is_safety_group(
                tmeta,
                voices_with_sent,
                dedicated_safety_vids=prod_dedicated_safety_vids,
                has_dedicated_safety_theme=prod_has_dedicated_safety,
            )
            # Public-review apples-to-apples rates & polarity so Overview / Matrix / Tab 2 NEVER contradict (P1-02)
            pub_st = pub_stats_map.get(tid)
            pub_neg_n = int(pub_st["negative_count"]) if pub_st else 0
            pub_pos_n = int(pub_st["positive_count"]) if pub_st else 0
            pub_neu_n = int(pub_st.get("neutral_count", 0)) if pub_st else 0
            pub_tot_n = int(pub_st["total_count"]) if pub_st else 0
            own_pub_neg_pct = _pct(pub_neg_n / pub_denominator) if pub_denominator > 0 else None
            own_pub_pos_pct = _pct(pub_pos_n / pub_denominator) if pub_denominator > 0 else None
            # Unified product polarity across Overview / Matrix / Tab 1 / Tab 2 / Reports (strict PRD >=30%/30% rule)
            pol = classify_theme_polarity(
                len(pos_v_map),
                len(neg_v_map),
                len(neu_v_map),
                workspace_labeled_total=denominator,
            )
            comp_base = comp_baselines.get(tid)

            # Voice theme-count map for P2-08 topic-focused lead quote ranking
            vid_theme_counts: Counter = Counter(str(lb_x["voice_id"]) for lb_x, _ in prod_labels)

            # ---- Layer 1: Urgent Risks (Hardware P0 + Brand Compliance P1 + Regular Risks) ----
            if is_safety or neg_v_map:
                urgent_voices = list(neg_v_map.values()) or list(nonpos_v_map.values())
                num = len(urgent_voices)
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
                    # PRD v1.2 Iron Rule 4: Compare own PUBLIC-REVIEW rate vs competitor PUBLIC-REVIEW median
                    comp_mention_info = comp_mention_medians.get(tid)
                    comp_med_mention_neg = comp_mention_info[1] if comp_mention_info else None
                    comp_count_for_urgent = (
                        comp_mention_info[0]
                        if comp_mention_info
                        else (comp_base["competitor_count"] if comp_base else None)
                    )
                    own_for_comp = own_pub_neg_pct if own_pub_neg_pct is not None else rate_pct
                    delta_vs_comp = compute_comparison_delta(
                        own_for_comp, comp_med_mention_neg, higher_is_better=False
                    )["delta_pp"]
                    risk_tier_cn = classify_regular_risk_tier(
                        is_safety=is_safety,
                        neg_count=num,
                        pos_count=len(pos_v_map),
                        overall_neg_rate_pct=float(own_for_comp or 0.0),
                        comp_median_neg_rate_pct=comp_med_mention_neg,
                        delta_vs_comp_neg_pp=delta_vs_comp,
                        workspace_labeled_total=max(1, denominator),
                    )
                    # Unify priority across Overview, Matrix, and Tab 1 (P2-04)
                    priority = (
                        "P0"
                        if is_safety
                        else (
                            "P1"
                            if (is_brand_p1 or risk_level in ("P0", "P1") or risk_tier_cn == "高优修补")
                            else "P2"
                        )
                    )
                    expert = _recommended_expert(dept_owner, is_safety, "urgent", theme_id=tid)
                    picked = _pick_multilingual_quotes(
                        urgent_voices,
                        prefer_positive=False,
                        limit=20,
                        theme_id=tid,
                        voice_theme_counts=vid_theme_counts,
                    )
                    langs_cn = " / ".join(
                        dict.fromkeys(localize_lang(str(v.get("source_lang") or "en")) for v in urgent_voices)
                    )

                    # PRD v1.2 Denominator 2: Star-rating metrics strictly use rated voices (1-5★),
                    # explicitly separating unrated tickets/returns/social (NEVER `1★ 占比 0%` on unrated!)
                    neg_ratings = [float(v["rating"]) for v in urgent_voices if v.get("rating") is not None]
                    rated_cnt = len(neg_ratings)
                    unrated_cnt = num - rated_cnt
                    one_star_cnt = sum(1 for r in neg_ratings if r <= 1.5)
                    one_star_share_pct = round((one_star_cnt / rated_cnt) * 100.0, 1) if rated_cnt > 0 else None
                    avg_neg_rating = (sum(neg_ratings) / rated_cnt) if rated_cnt > 0 else 2.0
                    one_star_high = bool(one_star_share_pct is not None and one_star_share_pct >= 50.0 and rated_cnt >= 2)
                    if rated_cnt > 0 and unrated_cnt > 0:
                        cs_star_summary = f"1★ 占比 {one_star_share_pct:.1f}%（{one_star_cnt}/{rated_cnt} 含星级）· 另含 {unrated_cnt} 条无星级工单/反馈"
                    elif rated_cnt > 0:
                        cs_star_summary = f"1★ 占比 {one_star_share_pct:.1f}%（{one_star_cnt}/{rated_cnt} 含星级）"
                    else:
                        cs_star_summary = "无星级渠道"
                    is_comp_flat = (
                        delta_vs_comp is not None
                        and abs(delta_vs_comp) < 0.3
                        and not (comp_med_mention_neg == 0.0 and (own_for_comp or 0.0) > 0.0)
                    )
                    worse_than_comp = delta_vs_comp is not None and not is_comp_flat and delta_vs_comp > 0.0
                    better_than_comp = delta_vs_comp is not None and not is_comp_flat and delta_vs_comp < 0.0
                    priority_score = round(
                        (1000.0 if is_safety else 0.0)
                        + (rate_pct or 0.0) * 0.6
                        + min(num, 25) * 1.4
                        + max(0.0, float(delta_pp or 0.0)) * 1.5
                        + max(0.0, 3.0 - avg_neg_rating) * 8.0
                        + max(0.0, float(delta_vs_comp or 0.0)) * 0.6,
                        2,
                    )
                    reasons: List[str] = []
                    if is_safety:
                        reasons.append("硬件/人身安全置顶")
                    elif is_brand_p1:
                        reasons.append("P1 品牌与合规风险")
                    if one_star_high:
                        reasons.append(f"1★ 差评 {one_star_cnt}/{rated_cnt} 条")
                    if worse_than_comp and delta_vs_comp is not None:
                        reasons.append(f"公开评论差于竞品中位 +{delta_vs_comp:.1f}pp")
                    elif better_than_comp and delta_vs_comp is not None:
                        reasons.append(f"公开评论优于竞品中位 {abs(delta_vs_comp):.1f}pp")
                    elif is_comp_flat and not is_safety:
                        reasons.append("与竞品中位持平")
                    if not reasons:
                        reasons.append(f"高频负面集中（{num} 条）")

                    if pub_denominator > 0 and not insufficient:
                        _, pub_neg_lo, pub_neg_hi = wilson_ci(pub_neg_n, pub_denominator)
                        own_pub_neg_ci = [_pct(pub_neg_lo), _pct(pub_neg_hi)]
                    else:
                        own_pub_neg_ci = None

                    summary = (
                        f"「{product['title']}」在「{tname}」下共有 {num} 条相关原话（总样本 {denominator} 条，样本不足，暂不出比例）。"
                        if insufficient
                        else f"「{product['title']}」在「{tname}」下发现 {num} 条去重负面原话（占本品 {denominator} 条已打标可计数原话的 {rate_pct:.2f}%，语种覆盖：{langs_cn}）。"
                    )
                    fid = f"f_urgent_{pid}_{tid}"
                    wf_step, wf_status, cause_confirmed, handoff_state, active_action = _finding_workflow_state(
                        actions, pid, tid, layer="urgent", finding_id=fid, confirmed_keys=confirmed_keys
                    )
                    # PRD v1.2 Item 4: P0 hardware safety exempts counter-positive quotes; regular pains ALWAYS show them
                    counter_q = (
                        []
                        if is_safety
                        else _counter_quotes(
                            items,
                            prod_labels,
                            target_sentiment="negative",
                            theme_names=idx.theme_names,
                            product=product,
                        )
                    )
                    urgent_candidates.append(
                        {
                            "finding_id": fid,
                            "layer": "urgent",
                            "priority": priority,
                            "priority_score": priority_score,
                            "priority_reason": " · ".join(reasons),
                            "is_safety": is_safety,
                            "is_brand_compliance": is_brand_p1,
                            "counter_quotes_exempt": is_safety,
                            "product_id": pid,
                            "product_title": product["title"],
                            "sku": product["external_sku_or_asin"],
                            "is_own": int(product["is_own_product"]) == 1,
                            "theme_id": tid,
                            "theme_name": tname,
                            "short_name": short_t,
                            "negative_label": tname,
                            "positive_label": positive_theme_label(tid, tname),
                            "polarity_state": pol["state"],
                            "polarity_label_cn": pol["label_cn"],
                            "dept_owner": "Brand & Growth" if is_brand_p1 else dept_owner,
                            "category": "安全风险" if is_safety else ("P1 品牌与合规风险" if is_brand_p1 else f"{priority} 风险"),
                            "title": tname,
                            "summary": summary,
                            "langs_summary": langs_cn,
                            "insufficient_sample": insufficient,
                            "rate_label": "安全提及率" if is_safety else "负面提及率",
                            "rate_pct": rate_pct,
                            "numerator": num,
                            "denominator": denominator,
                            "ci_pct": ci_pct,
                            "rated_count": rated_cnt,
                            "unrated_count": unrated_cnt,
                            "one_star_count": one_star_cnt,
                            "one_star_share_pct": one_star_share_pct,
                            "cs_star_summary_cn": cs_star_summary,
                            "delta_pp": delta_pp,
                            "delta_text": delta_text,
                            "baseline_text": baseline_text,
                            **delta_meta,
                            "own_public_rate_pct": own_pub_neg_pct,
                            "own_public_numerator": pub_neg_n if pub_denominator > 0 else None,
                            "own_public_denominator": pub_denominator if pub_denominator > 0 else None,
                            "own_public_ci_pct": own_pub_neg_ci,
                            "competitor_count": comp_count_for_urgent,
                            "competitor_median_rate_pct": comp_med_mention_neg,
                            "delta_vs_comp_pp": delta_vs_comp,
                            "comp_benchmark_caliber_cn": "公开评论同口径 · 竞品中位",
                            "sub_issues": _extract_sub_issues(urgent_voices, sentiment="negative", theme_id=tid),
                            "total_quotes_count": len(urgent_voices),
                            "quotes": [_format_finding_quote(v, tname, product) for v in picked],
                            "counter_quotes": counter_q,
                            "weekly_trend": _weekly_trend_12w(prod_labels, tid, "negative"),
                            "source_breakdown": _source_breakdown(urgent_voices),
                            "label_method_note": "模型打标（去重原话级分母，已排除规则兜底，支持卖家纠正回写）",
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
                                -(pub_neg_n if pub_denominator > 0 else num),
                                -priority_score,
                                pid,
                                tid,
                            ),
                        }
                    )

            # ---- Layer 2: Pure Selling Point / Experience Advantage (Unified 3-State Polarity Gate + Stage 1-2/1-3) ----
            # PRD v1.2 Item 5 & Stage 1-2/1-3: MUST pass `pol["is_pure_advantage"]` and compare own PUBLIC positive
            # rate vs ALL valid competitors PUBLIC positive median; `差异化` ONLY when strictly above competitor median.
            if pos_v_map and not is_safety and pol["is_pure_advantage"]:
                pos_voices = list(pos_v_map.values())
                num = len(pos_voices)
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
                comp_pos_info = comp_pos_mention_medians.get(tid)
                comp_med_mention_pos = comp_pos_info[1] if comp_pos_info else None
                comp_count_for_opp = (
                    comp_pos_info[0]
                    if comp_pos_info
                    else (comp_mention_medians[tid][0] if tid in comp_mention_medians else None)
                )
                own_pos_for_comp = own_pub_pos_pct if own_pub_pos_pct is not None else rate_pct
                comp_cmp_pos = compute_comparison_delta(
                    own_pos_for_comp, comp_med_mention_pos, higher_is_better=True
                )
                delta_vs_comp_pos = comp_cmp_pos["delta_pp"]
                # P0-1: NEVER stuff themes that lag below competitor median ("观察（低于竞品）· 较差") into Overview's focus opportunities!
                if comp_med_mention_pos is not None and comp_cmp_pos["quality"] == "bad":
                    continue
                sp_adv_opp = classify_selling_point_advantage(
                    pol["state"],
                    delta_vs_comp_pos,
                    fallback_label_cn=pol["label_cn"],
                )
                is_diff_adv = bool(sp_adv_opp["is_differentiated"])
                sp_badge_cn = str(sp_adv_opp["label_cn"])
                opp_type = "竞品短板反击" if is_diff_adv else "主图卖点放大"
                comp_gap_for_score = max(0.0, float(delta_vs_comp_pos or 0.0))
                opp_score = compute_opportunity_score(
                    own_pos_rate_pct=float(own_pos_for_comp or 0.0),
                    comp_neg_gap_pp=comp_gap_for_score,
                    growth_21d_pp=float(delta_pp or 0.0),
                    positive_count=pub_pos_n if pub_denominator > 0 else num,
                )
                listing_compliant = (tid not in NON_LISTING_OPPORTUNITY_THEMES) and (tid not in GENERIC_EMOTION_THEMES)
                expert = _recommended_expert(dept_owner, False, "opportunity", theme_id=tid)
                picked = _pick_multilingual_quotes(
                    pos_voices,
                    prefer_positive=True,
                    limit=20,
                    theme_id=tid,
                    voice_theme_counts=vid_theme_counts,
                )
                langs_cn = " / ".join(
                    dict.fromkeys(localize_lang(str(v.get("source_lang") or "en")) for v in pos_voices)
                )
                disp_pub_rate = own_pub_pos_pct if own_pub_pos_pct is not None else rate_pct
                disp_pub_num = pub_pos_n if pub_denominator > 0 else num
                disp_pub_den = pub_denominator if pub_denominator > 0 else denominator
                if insufficient:
                    summary = f"「{product['title']}」在「{pos_tname}」方向收到 {num} 条正面原话（总样本 {denominator} 条，样本不足，暂不出比例）。"
                elif comp_med_mention_pos is not None and comp_cmp_pos["text_cn"]:
                    summary = (
                        f"本品在「{pos_tname}」公开好评占比 {disp_pub_rate:.2f}%（{disp_pub_num}/{disp_pub_den}，主题内负面仅 {pol['within_neg_rate_pct']:.1f}%），"
                        f"对标 {comp_count_for_opp} 款竞品公开好评中位 {comp_med_mention_pos:.2f}%（{comp_cmp_pos['text_cn']}）。"
                    )
                else:
                    summary = f"本品在「{pos_tname}」收获正面提及 {disp_pub_rate:.2f}%（{disp_pub_num}/{disp_pub_den}，主题内负面仅 {pol['within_neg_rate_pct']:.1f}%，语种覆盖：{langs_cn}）。"
                fid_opp = f"f_opp_{pid}_{tid}"
                wf_step, wf_status, cause_confirmed, handoff_state, active_action = _finding_workflow_state(
                    actions, pid, tid, layer="opportunity", finding_id=fid_opp, confirmed_keys=confirmed_keys
                )
                opp_priority_reason = (
                    f"{sp_badge_cn} · 公开评论{comp_cmp_pos['text_cn']}"
                    if comp_cmp_pos["text_cn"]
                    else f"{sp_badge_cn}（{disp_pub_num} 条 · 负面浓度 {pol['within_neg_rate_pct']:.1f}%）"
                )
                opp_candidates.append(
                    {
                        "finding_id": fid_opp,
                        "layer": "opportunity",
                        "opportunity_type": opp_type,
                        "opportunity_score": opp_score,
                        "listing_compliant": listing_compliant,
                        "priority": "P2",
                        "priority_score": opp_score,
                        "priority_reason": opp_priority_reason,
                        "is_safety": False,
                        "counter_quotes_exempt": False,
                        "product_id": pid,
                        "product_title": product["title"],
                        "sku": product["external_sku_or_asin"],
                        "is_own": int(product["is_own_product"]) == 1,
                        "theme_id": tid,
                        "theme_name": pos_tname,
                        "short_name": short_t,
                        "negative_label": tname,
                        "positive_label": pos_tname,
                        "polarity_state": pol["state"],
                        "polarity_label_cn": pol["label_cn"],
                        "is_differentiated_advantage": is_diff_adv,
                        "selling_point_badge_cn": sp_badge_cn,
                        "within_neg_rate_pct": pol["within_neg_rate_pct"],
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
                        "own_public_rate_pct": own_pub_pos_pct,
                        "own_public_numerator": pub_pos_n if pub_denominator > 0 else None,
                        "own_public_denominator": pub_denominator if pub_denominator > 0 else None,
                        "own_public_ci_pct": (
                            [_pct(wilson_ci(pub_pos_n, pub_denominator)[1]), _pct(wilson_ci(pub_pos_n, pub_denominator)[2])]
                            if (pub_denominator > 0 and not insufficient)
                            else None
                        ),
                        "competitor_count": comp_count_for_opp,
                        "competitor_median_rate_pct": comp_med_mention_pos,
                        "delta_vs_comp_pp": delta_vs_comp_pos,
                        "comp_benchmark_caliber_cn": "公开评论同口径 · 竞品好评中位",
                        "competitor_pain_rate_pct": None,
                        "competitor_pain_quotes": comp_base["pain_quotes"] if (is_diff_adv and comp_base) else [],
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
                        "label_method_note": "模型打标（去重原话级分母，已通过纯净正向双门禁校验）",
                        "workflow_step": wf_step,
                        "cause_confirmed": cause_confirmed,
                        "action_status_cn": wf_status,
                        "handoff_state": handoff_state,
                        "active_action": active_action,
                        "handoff_target": expert,
                        "_note_flags": {
                            "is_comp_counter": is_diff_adv,
                            "one_star_high": False,
                            "worse_than_comp": False,
                        },
                        "_sort_key": (1 if tid in GENERIC_EMOTION_THEMES else 0, 0 if is_diff_adv else 1, -opp_score, -num, pid, tid),
                    }
                )

    # PRD v1.3 P1-06 & P1-09: Competitor gap opportunities (Brand KPI 1 & Section 2 lead strip) MUST:
    # 1) Pass unified 3-state pure_advantage polarity gate AND exclude generic emotion themes (THM-ME-10 / THM-CS-10);
    # 2) Use 100% IDENTICAL OVERALL PUBLIC-REVIEW DENOMINATOR (`own_pub_labeled_total` vs all valid competitors median)
    #    so `own_neg_pct`, `competitor_median_neg_pct`, `advantage_pp`, `own_pub_labeled_total`, and `competitor_count`
    #    close with 0.0pp arithmetic error!
    comp_products_all = [p for p in idx.products if int(p["is_own_product"]) == 0]
    comp_pos_mention_rates: Dict[str, List[float]] = defaultdict(list)
    for cp in comp_products_all:
        cpid = str(cp["product_id"])
        cp_tot = idx.unique_labeled_count(cpid, public_review_only=True)
        if cp_tot <= 0:
            continue
        cp_stats = {str(st["theme_id"]): st for st in idx.theme_stats(cpid, public_review_only=True)}
        for tid_k in set(own_pub_theme_stats.keys()) | set(comp_baselines.keys()) | set(comp_mention_medians.keys()):
            st_c = cp_stats.get(tid_k)
            c_pos = int(st_c["positive_count"]) if st_c else 0
            comp_pos_mention_rates[tid_k].append(_pct(c_pos / cp_tot))

    competitor_gap_opportunities: List[Dict[str, Any]] = []
    competitor_pos_lead_fallback: List[Dict[str, Any]] = []
    for tid, pub_st in own_pub_theme_stats.items():
        if tid in P0_HARDWARE_SAFETY_THEME_IDS or tid in GENERIC_EMOTION_THEMES:
            continue
        if own_pub_labeled_total <= 0:
            continue
        own_pos_c = int(pub_st["positive_count"])
        own_neg_c = int(pub_st["negative_count"])
        own_neu_c = int(pub_st.get("neutral_count", 0))
        own_all_st = next((st for st in idx.theme_stats(primary_product_id, public_review_only=False) if str(st["theme_id"]) == tid), None) if primary_product_id else None
        pol_p = int(own_all_st["positive_count"]) if own_all_st else own_pos_c
        pol_n = int(own_all_st["negative_count"]) if own_all_st else own_neg_c
        pol_u = int(own_all_st.get("neutral_count", 0)) if own_all_st else own_neu_c
        pol_tot = idx.unique_labeled_count(primary_product_id, public_review_only=False) if primary_product_id else own_pub_labeled_total
        own_pol = classify_theme_polarity(
            pol_p,
            pol_n,
            pol_u,
            workspace_labeled_total=max(1, pol_tot),
        )
        # Strict unified pure_advantage gate (P1-02: ZERO >25% negative concentration backdoor!)
        if not own_pol["is_pure_advantage"]:
            continue
        own_pub_neg_overall = round(_pct(own_neg_c / own_pub_labeled_total), 1)
        own_pub_pos_overall = round(_pct(own_pos_c / own_pub_labeled_total), 1)
        cb = comp_baselines.get(tid)
        cm_info = comp_mention_medians.get(tid)
        tname_raw = idx.theme_names.get(tid, tid)
        if cm_info is not None:
            n_comp_valid, comp_med_overall_neg_raw = cm_info
            comp_med_overall_neg = round(float(comp_med_overall_neg_raw), 1)
            neg_gap_pp = round(comp_med_overall_neg - own_pub_neg_overall, 1)
            if comp_med_overall_neg >= 2.0 and neg_gap_pp >= 1.5:
                competitor_gap_opportunities.append(
                    {
                        "theme_id": tid,
                        "theme_name": positive_theme_label(tid, tname_raw),
                        "negative_theme_name": tname_raw,
                        "competitor_count": n_comp_valid,
                        "competitor_median_neg_pct": comp_med_overall_neg,
                        "own_neg_pct": own_pub_neg_overall,
                        "own_pos_pct": own_pub_pos_overall,
                        "own_pos_count": own_pos_c,
                        "own_neg_count": own_neg_c,
                        "own_pub_labeled_total": own_pub_labeled_total,
                        "advantage_pp": neg_gap_pp,
                        "lead_mode": "comp_pain_gap",
                        "pain_quotes": (cb["pain_quotes"][:2] if cb else []),
                        "handoff_target": "品牌增长与详情页专家",
                    }
                )
                continue
        # Tier 2 fallback: public positive mention lead vs all valid competitors median (same denominator!)
        c_pos_list = comp_pos_mention_rates.get(tid, [])
        if len(c_pos_list) >= 3:
            comp_med_pos_pct = round(float(statistics.median(c_pos_list)), 1)
            pos_lead_pp = round(own_pub_pos_overall - comp_med_pos_pct, 1)
            comp_med_neg_disp = round(float(cm_info[1]), 1) if cm_info else 0.0
            neg_lead_pp = round(comp_med_neg_disp - own_pub_neg_overall, 1)
            if max(pos_lead_pp, neg_lead_pp) >= 1.0:
                use_pos_mode = pos_lead_pp >= neg_lead_pp
                competitor_pos_lead_fallback.append(
                    {
                        "theme_id": tid,
                        "theme_name": positive_theme_label(tid, tname_raw),
                        "negative_theme_name": tname_raw,
                        "competitor_count": len(c_pos_list),
                        "competitor_median_neg_pct": comp_med_neg_disp,
                        "competitor_median_pos_pct": comp_med_pos_pct,
                        "own_pos_pct": own_pub_pos_overall,
                        "own_neg_pct": own_pub_neg_overall,
                        "own_pos_count": own_pos_c,
                        "own_neg_count": own_neg_c,
                        "own_pub_labeled_total": own_pub_labeled_total,
                        "advantage_pp": pos_lead_pp if use_pos_mode else neg_lead_pp,
                        "lead_mode": "positive_mention_lead" if use_pos_mode else "comp_pain_gap",
                        "pain_quotes": (cb["pain_quotes"][:2] if cb else []),
                        "handoff_target": "品牌增长与详情页专家",
                    }
                )

    if not competitor_gap_opportunities and competitor_pos_lead_fallback:
        competitor_gap_opportunities = list(competitor_pos_lead_fallback)
    competitor_gap_opportunities.sort(key=lambda x: (-x["advantage_pp"], -x["own_pos_count"], x["theme_id"]))

    # PRD v1.3 P1-09: Filter out generic emotion themes (THM-ME-10 / THM-CS-10) from concrete product selling points
    # across ALL 5 roles whenever >= 2 concrete product attributes exist; on tiny demo workspaces with < 2 concrete
    # attributes, demote generic advocacy strictly to the tail.
    concrete_opps = [c for c in opp_candidates if c["theme_id"] not in GENERIC_EMOTION_THEMES]
    if len(concrete_opps) >= 2:
        opp_candidates = concrete_opps

    urgent_candidates.sort(key=lambda x: x["_sort_key"])
    opp_candidates.sort(key=lambda x: x["_sort_key"])

    safety_urgent = [c for c in urgent_candidates if c["is_safety"]]
    other_urgent = [c for c in urgent_candidates if not c["is_safety"]]
    if include_all:
        selected_urgent = safety_urgent + other_urgent
        selected_opp = opp_candidates
    else:
        # PRD v1.2 Item 4: P0 pinned independently WITHOUT stealing regular core risk slots!
        selected_urgent = safety_urgent + other_urgent[:MIN_REGULAR_RISKS_BELOW_P0]
        # PRD v1.2 【待定-05】: return up to 6 opportunities so Brand & Ops can expand Top 5-6 natively
        selected_opp = opp_candidates[:6]

    # PRD v1.2 Item 5: Global same-screen lead quote deduplication across Section 1 & Section 2
    _deduplicate_card_lead_quotes(selected_urgent + selected_opp)

    findings: List[Dict[str, Any]] = []
    for rank, item in enumerate(selected_urgent + selected_opp, start=1):
        dept_owner = item.pop("dept_owner")
        note_flags = item.pop("_note_flags", {})
        item.pop("_sort_key", None)
        if item["layer"] == "opportunity":
            # Strictly preserve PRD 6.4 #2 Opportunity Score ranking across all roles;
            # Ops elevates Listing-compliant product attributes ahead of shipping/CS/promo praise.
            is_listing_ok = bool(item.get("listing_compliant", True))
            item["role_order"] = {
                "老板": rank,
                "产品": rank,
                "品牌": rank,
                "运营": (rank if is_listing_ok else 500 + rank),
                "客服": rank,
            }
        else:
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
        products,
        filtered_voices,
        labels,
        themes,
        actions,
        orders=orders,
        findings=urgent_candidates + opp_candidates,
    )

    # PRD v1.2 Item 2: Strictly 100% closed own-product channel & labeled breakdown
    own_filtered_voices = [v for v in filtered_voices if str(v.get("product_id")) in own_pids]
    labeled_vid_set: Set[str] = set()
    for pid in own_pids:
        labeled_vid_set.update(idx.unique_labeled_vids_by_product.get(pid, set()))
    own_labeled_voices = [v for v in own_filtered_voices if str(v["voice_id"]) in labeled_vid_set]

    def _closed_split(vs: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        pub_c: Counter = Counter()
        priv_c: Counter = Counter()
        for v in vs:
            dom = str(v.get("source_domain") or "review").lower()
            if dom in _PUBLIC_SOURCE_DOMAINS:
                pub_c[dom] += 1
            else:
                priv_c[dom] += 1
        pub_items = [{"domain": d, "label_cn": localize_domain(d), "count": c} for d, c in sorted(pub_c.items(), key=lambda kv: (-kv[1], kv[0]))]
        priv_items = [{"domain": d, "label_cn": localize_domain(d), "count": c} for d, c in sorted(priv_c.items(), key=lambda kv: (-kv[1], kv[0]))]
        return {
            "total": len(vs),
            "public_total": sum(pub_c.values()),
            "private_total": sum(priv_c.values()),
            "public_by_domain": pub_items,
            "private_by_domain": priv_items,
        }

    labeled_split = _closed_split(own_labeled_voices)
    all_valid_split = _closed_split(own_filtered_voices)
    pub_dom_map = {item["domain"]: item["count"] for item in labeled_split["public_by_domain"]}
    priv_dom_map = {item["domain"]: item["count"] for item in labeled_split["private_by_domain"]}
    comp_review_count = sum(
        1
        for v in filtered_voices
        if str(v.get("product_id")) not in own_pids and str(v.get("source_domain") or "review").lower() == "review"
    )
    comp_products_count = sum(1 for p in idx.products if int(p["is_own_product"]) == 0)
    part_texts: List[str] = []
    for item in labeled_split["public_by_domain"]:
        part_texts.append(f"{item['label_cn']} {item['count']}")
    if labeled_split["private_total"] > 0:
        part_texts.append(f"私有声音 {labeled_split['private_total']}")
    parts_str = " + ".join(part_texts)
    summary_cn = (
        f"本品 {len(own_products)} 款：已打标可计数 {labeled_split['total']} / 共 {all_valid_split['total']} 条有效声音"
        + (f"（已打标：{parts_str}）" if parts_str else "")
        + f" · 对比竞品 {comp_products_count} 款（公开评论 {comp_review_count} 条）"
    )

    own_sample_breakdown = {
        "labeled": labeled_split,
        "all_valid": all_valid_split,
        "labeled_countable": labeled_split["total"],
        "public_review": pub_dom_map.get("review", 0),
        "public_social": pub_dom_map.get("social", 0),
        "public_qa": pub_dom_map.get("qa", 0),
        "public_total": labeled_split["public_total"],
        "private_labeled": labeled_split["private_total"],
        "private_raw_total": all_valid_split["private_total"],
        "private_breakdown": priv_dom_map,
        "private_raw_breakdown": {item["domain"]: item["count"] for item in all_valid_split["private_by_domain"]},
        "raw_total_own_voices": all_valid_split["total"],
        "orders_count": len(orders),
        "competitor_review_count": comp_review_count,
        "summary_cn": summary_cn,
    }

    return {
        "primary_product_id": primary_product_id,
        "min_samples": FINDING_MIN_SAMPLES,
        "findings": findings,
        "all_urgent_count": len(urgent_candidates),
        "all_opportunity_count": len(opp_candidates),
        "competitor_gap_opportunities": competitor_gap_opportunities[:4],
        "kpi_pulse": kpi_pulse,
        "own_sample_breakdown": own_sample_breakdown,
        **filter_meta,
    }


def build_finding_quotes_page(
    products: Sequence[Mapping[str, Any]],
    voices: Sequence[Mapping[str, Any]],
    labels: Sequence[Mapping[str, Any]],
    themes: Sequence[Mapping[str, Any]],
    *,
    product_id: str,
    theme_id: str,
    sentiment: str = "negative",
    window_days: Optional[int] = None,
    country_code: Optional[str] = None,
    source_domain: Optional[str] = None,
    lang: Optional[str] = None,
    rating: Optional[str] = None,
    include_vine: bool = False,
    page: int = 1,
    page_size: int = 20,
) -> Dict[str, Any]:
    """Server-side paginated quotes for FindingDrawer Tab 2 (P1-06: full 109+ quotes + full lang/domain facets)."""
    filtered_voices, _ = filter_voices(
        voices,
        window_days=window_days,
        country_code=country_code,
        include_vine=include_vine,
    )
    prod_by_id = {str(p["product_id"]): p for p in products}
    product = prod_by_id.get(str(product_id))
    if product is None:
        return {
            "total_count": 0,
            "filtered_count": 0,
            "page": 1,
            "page_size": page_size,
            "total_pages": 1,
            "available_langs": [],
            "available_domains": [],
            "quotes": [],
        }

    voice_by_id = {str(v["voice_id"]): v for v in filtered_voices if str(v.get("product_id")) == str(product_id)}
    theme_names = {
        **{tid: str(t["name_cn"]) for tid, t in _CORE_THEMES_BY_ID.items()},
        **{str(t["theme_id"]): str(t["name_cn"]) for t in themes},
    }
    sent_norm = str(sentiment or "negative").strip().lower()
    tname = (
        positive_theme_label(theme_id, theme_names.get(theme_id, theme_id))
        if sent_norm == "positive"
        else theme_names.get(theme_id, theme_id)
    )

    matched_v_map: Dict[str, Mapping[str, Any]] = {}
    for lb in countable_labels(labels):
        vid = str(lb["voice_id"])
        if vid not in voice_by_id:
            continue
        if str(lb["theme_id"]) != str(theme_id):
            continue
        s_lb = str(lb.get("sentiment") or "neutral").lower()
        if sent_norm == "positive" and s_lb != "positive":
            continue
        if sent_norm == "negative" and s_lb != "negative":
            continue
        matched_v_map[vid] = voice_by_id[vid]

    all_matched = list(matched_v_map.values())
    all_langs = sorted({str(v.get("source_lang") or "en").upper() for v in all_matched})
    all_domains = sorted({str(v.get("source_domain") or "review").lower() for v in all_matched})

    # Apply drawer-level sub-filters
    dom_f = str(source_domain or "").strip().lower()
    lang_f = str(lang or "").strip().upper()
    rat_f = str(rating or "").strip().lower()

    scoped: List[Mapping[str, Any]] = []
    for v in all_matched:
        v_dom = str(v.get("source_domain") or "review").lower()
        v_lang = str(v.get("source_lang") or "en").upper()
        if dom_f and dom_f != "all":
            if dom_f == "private_all":
                if v_dom in _PUBLIC_SOURCE_DOMAINS:
                    continue
            elif v_dom != dom_f:
                continue
        if lang_f and lang_f != "ALL" and v_lang != lang_f:
            continue
        if rat_f and rat_f != "all":
            if rat_f == "unrated":
                if v.get("rating") is not None:
                    continue
            elif rat_f == "low":
                if v.get("rating") is None or float(v["rating"]) > 2.0:
                    continue
            elif rat_f == "high":
                if v.get("rating") is None or float(v["rating"]) < 4.0:
                    continue
            elif rat_f.isdigit():
                if v.get("rating") is None or int(round(float(v["rating"]))) != int(rat_f):
                    continue
        scoped.append(v)

    scoped.sort(
        key=lambda v: (
            -(float(v["rating"]) if v.get("rating") is not None else 3.0)
            if sent_norm == "positive"
            else (float(v["rating"]) if v.get("rating") is not None else 3.0),
            str(v.get("occurred_at") or ""),
            str(v.get("voice_id") or ""),
        )
    )
    safe_ps = max(1, min(100, int(page_size or 20)))
    filtered_count = len(scoped)
    total_pages = max(1, (filtered_count + safe_ps - 1) // safe_ps)
    safe_page = max(1, min(total_pages, int(page or 1)))
    start = (safe_page - 1) * safe_ps
    page_items = [_format_finding_quote(v, tname, product) for v in scoped[start : start + safe_ps]]

    return {
        "product_id": product_id,
        "theme_id": theme_id,
        "sentiment": sent_norm,
        "total_count": len(all_matched),
        "filtered_count": filtered_count,
        "page": safe_page,
        "page_size": safe_ps,
        "total_pages": total_pages,
        "available_langs": all_langs,
        "available_domains": all_domains,
        "quotes": page_items,
    }
