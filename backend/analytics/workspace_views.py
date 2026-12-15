"""Seller-facing product views built from a workspace's stored voices and labels."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

from .applications import compute_calibrated_nps, compute_product_health
from .sound_base import wilson_ci

MATRIX_MIN_SAMPLES = 3
MATRIX_DIMENSIONS = 6
_LANG_CN = {"en": "英语", "de": "德语", "ja": "日语", "fr": "法语", "es": "西班牙语", "it": "意大利语"}


def countable_labels(labels: Iterable[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    """Rule-fallback labels never count toward metrics, even if flagged countable."""
    return [
        lb
        for lb in labels
        if int(lb.get("is_countable") or 0) == 1 and str(lb.get("label_method") or "") != "rule"
    ]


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
        self.theme_names = {str(t["theme_id"]): str(t["name_cn"]) for t in themes}
        self.theme_risk = {str(t["theme_id"]): str(t.get("risk_level") or "P2") for t in themes}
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
        negative = sum(1 for r in rated if r <= 2.0)
        positive = sum(1 for r in rated if r >= 4.0)
        one_star = sum(1 for r in rated if r < 1.5)
        avg = round(sum(rated) / n, 2) if n else None
        neg_rate, neg_lo, neg_hi = wilson_ci(negative, n)
        themes = self.theme_stats(pid)

        stars, sents = product_nps_inputs(voices, self.labels_by_product.get(pid, []))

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
                    "return_rate": 0.0,
                    "p0_alerts": self.open_p0[pid],
                    "p1_alerts": self.open_p1[pid],
                    "themes": themes,
                }
            )
            nps = compute_calibrated_nps(stars, sents, object_id=pid)

        negatives = [t for t in themes if t["negative_count"] > 0]
        top_issue = max(negatives, key=lambda t: (t["negative_count"], t["total_count"]), default=None)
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
            "avg_rating": avg,
            "negative_count": negative,
            "negative_rate_pct": _pct(neg_rate),
            "negative_rate_ci_pct": [_pct(neg_lo), _pct(neg_hi)],
            "health_score": health["health_score"] if health else None,
            "recommendation": health["recommendation_category"] if health else None,
            "nps_estimate": nps["calibrated_nps"] if nps else None,
            "nps_ci": [nps["ci_low"], nps["ci_high"]] if nps else None,
            "top_issue": top_issue["name"] if top_issue else None,
            "top_strength": top_strength["name"] if top_strength else None,
            "safety_alerts": self.open_p0[pid],
            "open_actions": self.open_actions[pid],
            "_health": health,
            "_nps": nps,
            "_stars": stars,
            "_themes": themes,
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
) -> Optional[Dict[str, Any]]:
    """The product page's health result, so capabilities and pages never disagree."""
    idx = _Index(products, voices, labels, themes, actions)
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
) -> Dict[str, Any]:
    idx = _Index(products, voices, labels, themes, actions)
    summaries = [idx.summary(p) for p in idx.products]

    volume: Counter = Counter()
    for lb in idx.labels:
        volume[str(lb["theme_id"])] += 1
    dims = [
        {"theme_id": tid, "name": idx.theme_names.get(tid, "未命名主题")}
        for tid, _ in sorted(volume.items(), key=lambda kv: (-kv[1], kv[0]))[:MATRIX_DIMENSIONS]
    ]

    rows = []
    for s in summaries:
        pid = s["product_id"]
        by_theme: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
        for lb in idx.labels_by_product.get(pid, []):
            by_theme[str(lb["theme_id"])].append(lb)
        cells: Dict[str, Any] = {}
        for d in dims:
            lbs = by_theme.get(d["theme_id"], [])
            n = len(lbs)
            if n == 0:
                cells[d["theme_id"]] = {"samples": 0, "empty_reason": "暂无相关评论"}
                continue
            if n < MATRIX_MIN_SAMPLES:
                # Too few to compute a rate, but the raw quotes are still shown so the seller can judge them directly.
                few = _sort_quotes([idx.voice_by_id[lb["voice_id"]] for lb in lbs])
                cells[d["theme_id"]] = {
                    "samples": n,
                    "empty_reason": f"样本不足（{n} 条）",
                    "insufficient": True,
                    "quotes": [_quote(v, d["name"]) for v in few],
                }
                continue
            neg = sum(1 for lb in lbs if lb.get("sentiment") == "negative")
            rate, lo, hi = wilson_ci(neg, n)
            tone = "bad" if rate >= 0.35 else "warn" if rate >= 0.18 else "ok"
            quote_voices = _sort_quotes([idx.voice_by_id[lb["voice_id"]] for lb in lbs])
            cells[d["theme_id"]] = {
                "samples": n,
                "negative_count": neg,
                "negative_rate_pct": _pct(rate),
                "ci_pct": [_pct(lo), _pct(hi)],
                "tone": tone,
                "quotes": [_quote(v, d["name"]) for v in quote_voices[:3]],
            }
        rows.append(
            {
                "product_id": pid,
                "title": s["title"],
                "is_own": s["is_own"],
                "avg_rating": s["avg_rating"],
                "samples": s["samples"],
                "cells": cells,
            }
        )

    return {
        "own_products": [_public(s) for s in summaries if s["is_own"]],
        "competitor_products": [_public(s) for s in summaries if not s["is_own"]],
        "matrix": {
            "metric": "负面提及率",
            "min_samples": MATRIX_MIN_SAMPLES,
            "dimensions": dims,
            "rows": rows,
        },
    }


def build_product_detail(
    product_id: str,
    products: Sequence[Mapping[str, Any]],
    voices: Sequence[Mapping[str, Any]],
    labels: Sequence[Mapping[str, Any]],
    themes: Sequence[Mapping[str, Any]],
    actions: Sequence[Mapping[str, Any]],
) -> Optional[Dict[str, Any]]:
    product = next((p for p in products if str(p["product_id"]) == product_id), None)
    if product is None:
        return None
    idx = _Index(products, voices, labels, themes, actions)
    s = idx.summary(product)
    health = s["_health"]
    nps = s["_nps"]

    label_theme = {}
    for lb in idx.labels_by_product.get(product_id, []):
        label_theme.setdefault(lb["voice_id"], idx.theme_names.get(str(lb["theme_id"])))
    product_voices = idx.voices_by_product.get(product_id, [])
    langs = Counter(str(v.get("source_lang") or "en") for v in product_voices)

    recs = {r["theme_id"]: r["recommendation"] for r in (health or {}).get("theme_recommendations", [])}
    theme_rows = []
    for t in s["_themes"]:
        rate, lo, hi = wilson_ci(t["negative_count"], t["total_count"])
        theme_rows.append(
            {
                "theme_id": t["theme_id"],
                "name": t["name"],
                "samples": t["total_count"],
                "negative_count": t["negative_count"],
                "positive_count": t["positive_count"],
                "negative_rate_pct": _pct(rate),
                "ci_pct": [_pct(lo), _pct(hi)],
                "positive_rate_pct": _pct(t["positive_count"] / t["total_count"]) if t["total_count"] else 0.0,
                "recommendation": recs.get(t["theme_id"]),
            }
        )

    nps_view = None
    if nps:
        nps_view = {
            "estimate": nps["calibrated_nps"],
            "ci": [nps["ci_low"], nps["ci_high"]],
            "samples": nps["effective_n"],
            "promoters": s["_stars"][5],
            "detractors": s["_stars"][1] + s["_stars"][2] + s["_stars"][3],
        }

    return {
        "product": _public(s),
        "rating_distribution": {str(k): v for k, v in s["_stars"].items()},
        "one_star_gap": (health or {}).get("one_star_gap_impact"),
        "nps": nps_view,
        "themes": theme_rows,
        "languages": [
            {"lang": k, "lang_cn": _LANG_CN.get(k, k), "samples": c}
            for k, c in sorted(langs.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "quotes": [_quote(v, label_theme.get(v["voice_id"])) for v in _sort_quotes(product_voices)[:20]],
    }
