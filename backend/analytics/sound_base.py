"""Sound Base statistical primitives, N5 frozen sub-clustering, X1-X6 self-checks, and digests."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from ..core.pii import redact_pii

_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]+", re.IGNORECASE)


def wilson_ci(k: float, n: float, z: float = 1.96) -> Tuple[float, float, float]:
    """Compute Wilson score binomial proportion and confidence interval.

    Returns:
        (rate, ci_low, ci_high) all bounded in [0.0, 1.0].
    """
    if n <= 0:
        return 0.0, 0.0, 0.0
    k_clamped = max(0.0, min(float(k), float(n)))
    n_f = float(n)
    p = k_clamped / n_f
    z2 = z * z
    denom = 1.0 + z2 / n_f
    center = (p + z2 / (2.0 * n_f)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n_f)) / n_f)) / denom
    ci_low = max(0.0, center - half)
    ci_high = min(1.0, center + half)
    return round(p, 6), round(ci_low, 6), round(ci_high, 6)


def bayesian_shrinkage(
    k: float,
    n: float,
    prior_rate: float,
    prior_weight: float = 10.0,
) -> float:
    """Empirical-Bayes shrinkage toward a prior rate for low-volume stability."""
    n_f = max(0.0, float(n))
    w_f = max(0.0, float(prior_weight))
    if n_f + w_f <= 0:
        return round(float(prior_rate), 6)
    k_f = max(0.0, float(k))
    shrunk = (k_f + w_f * float(prior_rate)) / (n_f + w_f)
    return round(shrunk, 6)


def build_five_tuple(
    metric_name: str,
    numerator: float,
    denominator: float,
    caliber: str,
    param_version: str,
    *,
    z: float = 1.96,
    object_id: Optional[str] = None,
    time_window: Optional[str] = None,
    value_override: Optional[float] = None,
    ci_override: Optional[Tuple[float, float]] = None,
) -> Dict[str, Any]:
    """Build a CR-11/CR-14 compliant 5-tuple metric record."""
    num_f = float(numerator)
    den_f = max(0.0, float(denominator))

    if value_override is not None:
        val = round(float(value_override), 6)
        if ci_override is not None:
            ci_low = round(float(ci_override[0]), 6)
            ci_high = round(float(ci_override[1]), 6)
        else:
            margin = round(1.96 / math.sqrt(max(den_f, 1.0)), 6) if den_f > 0 else 0.0
            ci_low = round(val - margin, 6)
            ci_high = round(val + margin, 6)
        if ci_low > val:
            ci_low = val
        if ci_high < val:
            ci_high = val
    else:
        val, ci_low, ci_high = wilson_ci(num_f, den_f, z=z)

    result: Dict[str, Any] = {
        "metric_name": metric_name,
        "value": val,
        "numerator": num_f,
        "denominator": den_f,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "caliber": caliber,
        "param_version": param_version,
    }
    if object_id is not None:
        result["object_id"] = object_id
    if time_window is not None:
        result["time_window"] = time_window
    return result


def dual_sort_themes(
    theme_counts: Sequence[Mapping[str, Any]],
    *,
    prior_rate: Optional[float] = None,
    prior_weight: float = 10.0,
) -> Dict[str, List[Dict[str, Any]]]:
    """Produce dual theme rankings: by absolute volume and by severity/negative rate."""
    enriched: List[Dict[str, Any]] = []
    total_neg = 0.0
    total_vol = 0.0
    for item in theme_counts:
        vol = float(item.get("volume", item.get("count", 0)))
        neg = float(item.get("negative_count", item.get("severe_count", vol)))
        denom = float(item.get("denominator", item.get("total", vol)))
        total_vol += max(denom, vol)
        total_neg += neg

    inferred_prior = (
        float(prior_rate)
        if prior_rate is not None
        else (total_neg / total_vol if total_vol > 0 else 0.1)
    )

    for item in theme_counts:
        theme_id = str(item.get("theme_id") or item.get("theme") or "unknown")
        vol = int(item.get("volume", item.get("count", 0)))
        denom = float(item.get("denominator", item.get("total", max(vol, 1))))
        if "severity_rate" in item and item["severity_rate"] is not None:
            sev_rate = round(float(item["severity_rate"]), 6)
            neg_count = float(item.get("negative_count", round(sev_rate * denom, 2)))
        else:
            neg_count = float(item.get("negative_count", item.get("severe_count", vol)))
            sev_rate = round(neg_count / denom, 6) if denom > 0 else 0.0

        _, ci_low, ci_high = wilson_ci(neg_count, denom)
        shrunk = bayesian_shrinkage(neg_count, denom, inferred_prior, prior_weight=prior_weight)

        entry = dict(item)
        entry.update(
            {
                "theme_id": theme_id,
                "volume": vol,
                "denominator": denom,
                "negative_count": neg_count,
                "severity_rate": sev_rate,
                "shrunk_severity_rate": shrunk,
                "ci_low": ci_low,
                "ci_high": ci_high,
            }
        )
        enriched.append(entry)

    by_volume = sorted(
        enriched,
        key=lambda x: (-x["volume"], -x["severity_rate"], x["theme_id"]),
    )
    by_severity_rate = sorted(
        enriched,
        key=lambda x: (-x["severity_rate"], -x["shrunk_severity_rate"], -x["volume"], x["theme_id"]),
    )
    return {
        "by_volume": by_volume,
        "by_severity_rate": by_severity_rate,
    }


def _tokenize(text: str) -> Counter:
    tokens: List[str] = []
    for tok in _TOKEN_RE.findall((text or "").lower()):
        if re.match(r"^[\u4e00-\u9fff]+$", tok) and len(tok) > 2:
            # Add bigrams for Chinese phrases to improve deterministic matching
            tokens.append(tok)
            for idx in range(len(tok) - 1):
                tokens.append(tok[idx : idx + 2])
        else:
            tokens.append(tok)
    return Counter(tokens)


def _cosine_dense(a: Sequence[float], b: Sequence[float]) -> float:
    n = min(len(a), len(b))
    if n == 0:
        return 0.0
    dot = sum(float(a[i]) * float(b[i]) for i in range(n))
    na = math.sqrt(sum(float(a[i]) * float(a[i]) for i in range(n)))
    nb = math.sqrt(sum(float(b[i]) * float(b[i]) for i in range(n)))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _cosine_sparse(a: Mapping[str, float], b: Mapping[str, float]) -> float:
    if not a or not b:
        return 0.0
    dot = sum(float(v) * float(b.get(k, 0.0)) for k, v in a.items())
    na = math.sqrt(sum(float(v) * float(v) for v in a.values()))
    nb = math.sqrt(sum(float(v) * float(v) for v in b.values()))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def subcluster_same_label(
    quotes: Sequence[Mapping[str, Any]],
    frozen_centroids: Sequence[Mapping[str, Any]],
    *,
    subcluster_version: Optional[str] = None,
) -> Dict[str, Any]:
    """N5 deterministic sub-clustering under a single theme using frozen quarterly centroids."""
    if not frozen_centroids:
        return {
            "subcluster_version": subcluster_version or "unversioned",
            "frozen_quarter": None,
            "assignments": [],
            "clusters": {},
        }

    resolved_version = (
        subcluster_version
        or str(frozen_centroids[0].get("subcluster_version") or "frozen-v1")
    )
    frozen_quarter = frozen_centroids[0].get("frozen_quarter")

    # Prepare deterministic centroid representations sorted by subcluster_id
    ordered_centroids = sorted(
        frozen_centroids,
        key=lambda c: str(c.get("subcluster_id") or ""),
    )
    centroid_profiles: List[Dict[str, Any]] = []
    for c in ordered_centroids:
        cid = str(c.get("subcluster_id") or "sub_0")
        vec = c.get("centroid_vector")
        dense_vec = vec if isinstance(vec, list) and vec and isinstance(vec[0], (int, float)) else None
        sparse_vec: Dict[str, float] = {}
        if isinstance(vec, dict):
            sparse_vec = {str(k).lower(): float(v) for k, v in vec.items()}
        else:
            kw_text_parts = [str(c.get("label_cn") or ""), str(c.get("label_en") or "")]
            kws = c.get("keywords") or []
            if isinstance(kws, (list, tuple)):
                kw_text_parts.extend(str(k) for k in kws)
            sparse_vec = {k: float(v) for k, v in _tokenize(" ".join(kw_text_parts)).items()}

        centroid_profiles.append(
            {
                "subcluster_id": cid,
                "label_cn": str(c.get("label_cn") or cid),
                "label_en": str(c.get("label_en") or cid),
                "dense_vec": dense_vec,
                "sparse_vec": sparse_vec,
            }
        )

    assignments: List[Dict[str, Any]] = []
    clusters: Dict[str, Dict[str, Any]] = {
        cp["subcluster_id"]: {
            "subcluster_id": cp["subcluster_id"],
            "label_cn": cp["label_cn"],
            "label_en": cp["label_en"],
            "count": 0,
            "quote_ids": [],
        }
        for cp in centroid_profiles
    }

    for idx, q in enumerate(quotes):
        qid = str(q.get("quote_id") or q.get("voice_id") or f"q_{idx}")
        q_vec = q.get("embedding") or q.get("vector")
        q_dense = q_vec if isinstance(q_vec, list) and q_vec and isinstance(q_vec[0], (int, float)) else None
        q_text = str(q.get("content_redacted") or q.get("text") or q.get("quote") or "")
        q_sparse = {k: float(v) for k, v in _tokenize(q_text).items()}

        best_cp = centroid_profiles[0]
        best_sim = -1.0
        for cp in centroid_profiles:
            if q_dense is not None and cp["dense_vec"] is not None:
                sim = _cosine_dense(q_dense, cp["dense_vec"])
            else:
                sim = _cosine_sparse(q_sparse, cp["sparse_vec"])
            if sim > best_sim + 1e-12:
                best_sim = sim
                best_cp = cp

        cid = best_cp["subcluster_id"]
        assignments.append(
            {
                "quote_id": qid,
                "subcluster_id": cid,
                "label_cn": best_cp["label_cn"],
                "label_en": best_cp["label_en"],
                "similarity": round(max(0.0, best_sim), 6),
                "subcluster_version": resolved_version,
            }
        )
        clusters[cid]["count"] += 1
        clusters[cid]["quote_ids"].append(qid)

    return {
        "subcluster_version": resolved_version,
        "frozen_quarter": frozen_quarter,
        "assignments": assignments,
        "clusters": clusters,
    }


def _max_share(mix: Any) -> float:
    if isinstance(mix, (int, float)):
        return float(mix)
    if isinstance(mix, Mapping) and mix:
        total = sum(float(v) for v in mix.values() if float(v) >= 0)
        if total <= 0:
            return 0.0
        return max(float(v) for v in mix.values()) / total
    return 0.0


def run_self_checks_x1_to_x6(dataset_stats: Mapping[str, Any]) -> Dict[str, Any]:
    """Run X1-X6 data quality & invariant self-checks.

    Returns:
        {status: "PASS" | "SOFT_DEGRADE" | "HARD_BLOCK", checks: [...]}
    """
    checks: List[Dict[str, Any]] = []

    # X1: Sample-size floor (< 5 hard block, < 30 soft degrade)
    sample_size = int(dataset_stats.get("sample_size", dataset_stats.get("total_voices", 0)))
    if sample_size < 5:
        x1_status = "HARD_BLOCK"
        x1_msg = f"Sample size {sample_size} is below hard floor (5)"
    elif sample_size < 30:
        x1_status = "SOFT_DEGRADE"
        x1_msg = f"Sample size {sample_size} is below recommended floor (30); wide CI applies"
    else:
        x1_status = "PASS"
        x1_msg = f"Sample size {sample_size} meets floor (>= 30)"
    checks.append(
        {
            "code": "X1",
            "name": "sample_size_floor",
            "status": x1_status,
            "value": sample_size,
            "threshold": {"soft_degrade": 30, "hard_block": 5},
            "message": x1_msg,
        }
    )

    # X2: Language / source mix skew
    source_mix = dataset_stats.get("source_mix")
    lang_mix = dataset_stats.get("language_mix")
    explicit_skew = dataset_stats.get("mix_skew")
    max_source = _max_share(source_mix) if source_mix is not None else 0.0
    max_lang = _max_share(lang_mix) if lang_mix is not None else 0.0
    skew_val = float(explicit_skew) if explicit_skew is not None else max(max_source, max_lang)
    expected_multi = (
        (isinstance(source_mix, Mapping) and len(source_mix) >= 2)
        or (isinstance(lang_mix, Mapping) and len(lang_mix) >= 2)
        or explicit_skew is not None
        or int(dataset_stats.get("expected_sources", 1)) > 1
    )
    if expected_multi and skew_val > 0.85:
        x2_status = "SOFT_DEGRADE"
        x2_msg = f"Language/source mix skew {skew_val:.2%} exceeds 85% threshold"
    else:
        x2_status = "PASS"
        x2_msg = f"Language/source mix skew {skew_val:.2%} within acceptable bounds"
    checks.append(
        {
            "code": "X2",
            "name": "language_source_mix_skew",
            "status": x2_status,
            "value": round(skew_val, 6),
            "threshold": {"soft_degrade": 0.85},
            "message": x2_msg,
        }
    )

    # X3: Duplicate / bot burst (> 35% hard block, > 15% soft degrade)
    dup_rate = float(
        dataset_stats.get("duplicate_rate", dataset_stats.get("bot_burst_rate", 0.0))
    )
    if dup_rate > 0.35:
        x3_status = "HARD_BLOCK"
        x3_msg = f"Duplicate/bot burst rate {dup_rate:.2%} exceeds 35% hard block threshold"
    elif dup_rate > 0.15:
        x3_status = "SOFT_DEGRADE"
        x3_msg = f"Duplicate/bot burst rate {dup_rate:.2%} exceeds 15% soft degrade threshold"
    else:
        x3_status = "PASS"
        x3_msg = f"Duplicate/bot burst rate {dup_rate:.2%} is healthy"
    checks.append(
        {
            "code": "X3",
            "name": "duplicate_bot_burst",
            "status": x3_status,
            "value": round(dup_rate, 6),
            "threshold": {"soft_degrade": 0.15, "hard_block": 0.35},
            "message": x3_msg,
        }
    )

    # X4: Time-gap missing window (> 7d soft degrade)
    max_gap_days = float(
        dataset_stats.get("max_time_gap_days", dataset_stats.get("missing_window_days", 0.0))
    )
    if max_gap_days > 7.0:
        x4_status = "SOFT_DEGRADE"
        x4_msg = f"Missing time window of {max_gap_days:.1f} days exceeds 7-day threshold"
    else:
        x4_status = "PASS"
        x4_msg = f"Time continuity healthy (max gap {max_gap_days:.1f} days)"
    checks.append(
        {
            "code": "X4",
            "name": "time_gap_missing_window",
            "status": x4_status,
            "value": round(max_gap_days, 2),
            "threshold": {"soft_degrade": 7.0},
            "message": x4_msg,
        }
    )

    # X5: Rule-only label contamination (> 0% counted rule labels -> HARD_BLOCK, P15 invariant)
    rule_counted = float(
        dataset_stats.get(
            "rule_counted_labels",
            dataset_stats.get("rule_counted_rate", dataset_stats.get("countable_rule_count", 0.0)),
        )
    )
    if rule_counted > 0.0:
        x5_status = "HARD_BLOCK"
        x5_msg = (
            f"P15 invariant violated: detected {rule_counted} countable rule-only labels "
            "(rule labels must never enter metric denominators/numerators)"
        )
    else:
        x5_status = "PASS"
        x5_msg = "Zero countable rule-only label contamination (P15 compliant)"
    checks.append(
        {
            "code": "X5",
            "name": "rule_label_contamination",
            "status": x5_status,
            "value": rule_counted,
            "threshold": {"hard_block": 0.0},
            "message": x5_msg,
        }
    )

    # X6: Metric denominator mismatch -> HARD_BLOCK
    denom_mismatch = bool(dataset_stats.get("denominator_mismatch", False))
    mismatch_count = int(dataset_stats.get("denominator_mismatches", 0))
    if (
        "metric_denominator" in dataset_stats
        and "expected_denominator" in dataset_stats
        and abs(
            float(dataset_stats["metric_denominator"])
            - float(dataset_stats["expected_denominator"])
        )
        > 1e-6
    ):
        denom_mismatch = True
        mismatch_count = max(mismatch_count, 1)

    if denom_mismatch or mismatch_count > 0:
        x6_status = "HARD_BLOCK"
        x6_msg = f"Metric denominator mismatch detected (count={max(mismatch_count, 1)})"
    else:
        x6_status = "PASS"
        x6_msg = "Metric denominators consistent across snapshots"
    checks.append(
        {
            "code": "X6",
            "name": "metric_denominator_mismatch",
            "status": x6_status,
            "value": mismatch_count if mismatch_count > 0 else (1 if denom_mismatch else 0),
            "threshold": {"hard_block": 0},
            "message": x6_msg,
        }
    )

    statuses = {c["status"] for c in checks}
    if "HARD_BLOCK" in statuses:
        overall = "HARD_BLOCK"
    elif "SOFT_DEGRADE" in statuses:
        overall = "SOFT_DEGRADE"
    else:
        overall = "PASS"

    return {
        "status": overall,
        "checks": checks,
    }


def _parse_ts(ts: Any, fallback: datetime) -> datetime:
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
            return fallback
    return fallback


def generate_daily_and_weekly_digest(
    voices: Sequence[Mapping[str, Any]],
    alerts: Sequence[Mapping[str, Any]],
    *,
    reference_time: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Generate structured daily negative-review digest and weekly executive brief."""
    now = (
        reference_time.astimezone(timezone.utc)
        if reference_time is not None and reference_time.tzinfo is not None
        else (reference_time.replace(tzinfo=timezone.utc) if reference_time is not None else datetime.now(timezone.utc))
    )
    day_cutoff = now - timedelta(days=1)
    week_cutoff = now - timedelta(days=7)

    daily_negatives: List[Dict[str, Any]] = []
    weekly_voices: List[Mapping[str, Any]] = []
    weekly_theme_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"volume": 0, "negative": 0})
    daily_theme_counts: Counter = Counter()

    for v in voices:
        occurred = _parse_ts(v.get("occurred_at"), now)
        sentiment = str(v.get("sentiment") or "").lower()
        rating = v.get("rating")
        is_negative = sentiment == "negative" or (rating is not None and float(rating) <= 2.0)
        theme_id = str(v.get("theme_id") or "unclassified")

        if occurred >= week_cutoff:
            weekly_voices.append(v)
            weekly_theme_stats[theme_id]["volume"] += 1
            if is_negative:
                weekly_theme_stats[theme_id]["negative"] += 1

        if occurred >= day_cutoff and is_negative:
            raw_text = str(v.get("content_redacted") or v.get("text") or "")
            safe_text, _ = redact_pii(raw_text)
            daily_theme_counts[theme_id] += 1
            daily_negatives.append(
                {
                    "voice_id": v.get("voice_id"),
                    "product_id": v.get("product_id"),
                    "theme_id": theme_id,
                    "rating": rating,
                    "occurred_at": occurred.isoformat(),
                    "content_redacted": safe_text,
                }
            )

    weekly_total = len(weekly_voices)
    weekly_neg_total = sum(s["negative"] for s in weekly_theme_stats.values())
    neg_rate, neg_ci_low, neg_ci_high = wilson_ci(weekly_neg_total, weekly_total)

    theme_rows = [
        {
            "theme_id": tid,
            "volume": stats["volume"],
            "negative_count": stats["negative"],
            "denominator": max(weekly_total, 1),
        }
        for tid, stats in weekly_theme_stats.items()
    ]
    ranked = dual_sort_themes(theme_rows)

    p0_p1_alerts = [
        dict(a) for a in alerts if str(a.get("severity") or "").upper() in ("P0", "P1")
    ]

    return {
        "generated_at": now.isoformat(),
        "daily_negative_digest": {
            "window_hours": 24,
            "negative_count": len(daily_negatives),
            "top_themes": [
                {"theme_id": tid, "count": cnt}
                for tid, cnt in daily_theme_counts.most_common(5)
            ],
            "active_high_alerts": p0_p1_alerts,
            "samples": daily_negatives[:10],
        },
        "weekly_brief": {
            "window_days": 7,
            "total_voices": weekly_total,
            "negative_voices": weekly_neg_total,
            "negative_rate": neg_rate,
            "negative_rate_ci": [neg_ci_low, neg_ci_high],
            "top_themes_by_volume": ranked["by_volume"][:5],
            "top_themes_by_severity_rate": ranked["by_severity_rate"][:5],
            "alert_summary": {
                "total": len(alerts),
                "p0_p1": len(p0_p1_alerts),
            },
        },
    }
