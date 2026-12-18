"""Gold-set evaluation harness for the labelling model (A7).

Implements the full PRD 8.1 three-layer gate plus auxiliary sentiment/NPS gates:
1. Overall primary-theme accuracy >= 0.80 (< 0.60 veto) without shrinking denominators on failed calls.
2. Pre-adjudication dual-annotator Cohen's kappa >= 0.61.
3. Per-theme precision Wilson 95% lower bound >= 0.70 (default min_tag_support=30); zero-prediction
   required/high-support themes fail explicitly and under-supported themes are marked `unverified`
   instead of silently disappearing.

Strict input validation rejects empty files, duplicate review_ids, invalid enums, and (in closed-set
mode) out-of-catalog theme IDs. CLI returns non-zero exit code when any gate fails.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from .tagger_router import (
    GATE_COHENS_KAPPA_MIN,
    GATE_OVERALL_HIT_RATE_MIN,
    GATE_WILSON_LOWER_MIN,
    GoldEvalRecord,
    compute_cohens_kappa,
    evaluate_gold_gate,
    wilson_lower_bound_95,
)

THEMES_60_PATH = Path(__file__).resolve().parent / "themes_60_core.json"

VALID_SENTIMENTS: FrozenSet[str] = frozenset({"positive", "neutral", "negative"})
VALID_NPS_CLASSES: FrozenSet[str] = frozenset({"promoter", "passive", "detractor"})
PRIMARY_THEME_VETO_BELOW: float = 0.60
DEFAULT_MIN_TAG_SUPPORT: int = 30
DEFAULT_MIN_COVERAGE: float = 0.90
DEFAULT_PRD_MIN_VERIFIED_THEMES: int = 4

# Stands in for a prediction the model did not return, so a failed call counts as a miss rather than
# silently shrinking the denominator.
MISSING = "__missing__"


class GoldValidationError(ValueError):
    """Raised when a gold JSONL file fails schema, enum, uniqueness, or closed-set checks."""


@dataclass(frozen=True)
class GoldItem:
    item_id: str
    text: str
    language: str
    sentiment: Optional[str]
    nps_class: Optional[str]
    tags: Optional[frozenset]  # None when the gold row carries no human tag judgement
    first_theme: Optional[str] = None
    annotator_a: Optional[str] = None
    annotator_b: Optional[str] = None


@dataclass(frozen=True)
class Prediction:
    sentiment: Optional[str]
    nps_class: Optional[str]
    tags: frozenset = field(default_factory=frozenset)
    first_theme: Optional[str] = None
    confidences: Mapping[str, float] = field(default_factory=dict)
    theme_sentiments: Mapping[str, str] = field(default_factory=dict)

    @property
    def is_missing(self) -> bool:
        return (
            self.sentiment is None
            and self.nps_class is None
            and not self.tags
            and self.first_theme is None
        )


Predictor = Callable[[GoldItem], Prediction]


def load_closed_set_catalog(
    path: Path = THEMES_60_PATH,
) -> Tuple[List[Dict[str, Any]], FrozenSet[str], str, str]:
    """Return (theme_dicts, theme_ids, catalog_version, sha256_prefix) from themes_60_core.json."""
    raw_bytes = Path(path).read_bytes()
    sha_hex = hashlib.sha256(raw_bytes).hexdigest()[:16]
    data = json.loads(raw_bytes.decode("utf-8"))
    themes = list(data["themes"] if isinstance(data, dict) else data)
    version = str(data.get("version") or "unknown") if isinstance(data, dict) else "unknown"
    return themes, frozenset(str(t["theme_id"]) for t in themes), version, sha_hex


def load_closed_set_theme_ids(path: Path = THEMES_60_PATH) -> Tuple[FrozenSet[str], str, str]:
    """Return (theme_ids, catalog_version, sha256_prefix) from themes_60_core.json."""
    _, valid_ids, version, sha_hex = load_closed_set_catalog(path)
    return valid_ids, version, sha_hex


def _tag_ids(raw: object) -> frozenset:
    """Tag lists appear both as [{"tag_id": ...}] and as plain ["TAG_..."] in gold files."""
    out = set()
    for t in raw or []:
        if isinstance(t, str):
            tid = t.strip()
        elif isinstance(t, Mapping):
            tid = str(t.get("tag_id") or t.get("theme_id") or "").strip()
        else:
            tid = ""
        if tid:
            out.add(tid)
    return frozenset(out)


def _optional_str(value: object) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip()
    return s or None


def load_gold(
    path: Path,
    *,
    tags_trusted: bool,
    validate_closed_set: bool = False,
    allowed_themes: Optional[FrozenSet[str]] = None,
) -> List[GoldItem]:
    """Load and validate a gold JSONL file. Rejects empty files, duplicate IDs, and invalid enums."""
    p = Path(path)
    if not p.exists():
        raise GoldValidationError(f"Gold file not found: {p}")

    closed_set: Optional[FrozenSet[str]] = None
    if validate_closed_set:
        closed_set = allowed_themes if allowed_themes is not None else load_closed_set_theme_ids()[0]

    items: List[GoldItem] = []
    seen_ids: Set[str] = set()
    for line_no, line in enumerate(p.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise GoldValidationError(f"Invalid JSON at line {line_no}: {exc}") from exc
        if not isinstance(row, Mapping):
            raise GoldValidationError(f"Line {line_no} must be a JSON object")

        rid = _optional_str(row.get("review_id"))
        if not rid:
            raise GoldValidationError(f"Missing review_id at line {line_no}")
        if rid in seen_ids:
            raise GoldValidationError(f"Duplicate review_id '{rid}' at line {line_no}")
        seen_ids.add(rid)

        sentiment = _optional_str(row.get("golden_overall_sentiment"))
        if sentiment is not None:
            sentiment = sentiment.lower()
            if sentiment not in VALID_SENTIMENTS:
                raise GoldValidationError(
                    f"Invalid golden_overall_sentiment '{sentiment}' for '{rid}' (line {line_no})"
                )

        nps_class = _optional_str(row.get("golden_proxy_nps"))
        if nps_class is not None:
            nps_class = nps_class.lower()
            if nps_class not in VALID_NPS_CLASSES:
                raise GoldValidationError(
                    f"Invalid golden_proxy_nps '{nps_class}' for '{rid}' (line {line_no})"
                )

        tags = _tag_ids(row.get("golden_labels"))
        first_theme = _optional_str(row.get("golden_first_theme") or row.get("first_theme"))
        annotator_a = _optional_str(row.get("annotator_a_first_theme") or row.get("annotator_a"))
        annotator_b = _optional_str(row.get("annotator_b_first_theme") or row.get("annotator_b"))

        if closed_set is not None:
            if tags_trusted:
                bad_tags = sorted(t for t in tags if t not in closed_set)
                if bad_tags:
                    raise GoldValidationError(
                        f"Out-of-catalog golden_labels {bad_tags} for '{rid}' (line {line_no})"
                    )
            for field_name, val in (
                ("first_theme", first_theme),
                ("annotator_a", annotator_a),
                ("annotator_b", annotator_b),
            ):
                if val is not None and val not in closed_set:
                    raise GoldValidationError(
                        f"Out-of-catalog {field_name} '{val}' for '{rid}' (line {line_no})"
                    )

        if tags_trusted and first_theme is not None and tags and first_theme not in tags:
            raise GoldValidationError(
                f"first_theme '{first_theme}' is not included in golden_labels for '{rid}' (line {line_no})"
            )

        items.append(
            GoldItem(
                item_id=rid,
                text=str(row.get("text") or ""),
                language=str(row.get("language") or ""),
                sentiment=sentiment,
                nps_class=nps_class,
                tags=tags if tags_trusted else None,
                first_theme=first_theme,
                annotator_a=annotator_a,
                annotator_b=annotator_b,
            )
        )

    if not items:
        raise GoldValidationError(f"Gold file contains 0 records: {p}")
    return items


def stored_predictor(path: Path, prefix: str) -> Predictor:
    """Replay predictions saved next to the gold rows (e.g. prefix 'llm' or 'kimi')."""
    saved: Dict[str, Prediction] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        has_any = any(
            k in row
            for k in (
                f"{prefix}_pred",
                f"{prefix}_overall_sentiment",
                f"{prefix}_proxy_nps",
                f"{prefix}_first_theme",
            )
        )
        if not has_any:
            continue
        raw_pred = row.get(f"{prefix}_pred")
        tags = _tag_ids(raw_pred)
        first_theme = _optional_str(row.get(f"{prefix}_first_theme"))
        if first_theme is None and isinstance(raw_pred, list) and raw_pred:
            head = raw_pred[0]
            if isinstance(head, str):
                first_theme = _optional_str(head)
            elif isinstance(head, Mapping):
                first_theme = _optional_str(head.get("tag_id") or head.get("theme_id"))
        raw_sent = _optional_str(row.get(f"{prefix}_overall_sentiment"))
        raw_nps = _optional_str(row.get(f"{prefix}_proxy_nps"))
        saved[str(row["review_id"])] = Prediction(
            sentiment=raw_sent.lower() if raw_sent else None,
            nps_class=raw_nps.lower() if raw_nps else None,
            tags=tags,
            first_theme=first_theme,
        )

    def predict(item: GoldItem) -> Prediction:
        return saved.get(item.item_id, Prediction(None, None))

    return predict


def _single_label_gate(rows: Sequence[Tuple[str, str, str]]) -> Dict[str, Any]:
    """rows are (item_id, gold label, predicted label)."""
    records = [GoldEvalRecord(voice_id=i, gold_theme_id=g, predicted_theme_id=p) for i, g, p in rows]
    report = evaluate_gold_gate(records)
    return {
        "n": report.total_records,
        "hit_rate": report.overall_hit_rate,
        "kappa": report.cohens_kappa,
        "passed": report.passed,
        "per_class": {
            k: {"support": v.support, "hit_rate": v.hit_rate, "wilson_lower_95": v.wilson_lower_95, "passed": v.passed}
            for k, v in report.per_theme.items()
        },
        "missing_predictions": sum(1 for _, _, p in rows if p == MISSING),
        "failure_reasons": list(report.failure_reasons),
    }


def _first_theme_gate(rows: Sequence[Tuple[str, str, str]]) -> Dict[str, Any]:
    """PRD 8.1 Layer 1: overall primary-theme hit rate >= 0.80 (< 0.60 veto), no missing-row shrinkage."""
    n = len(rows)
    hits = sum(1 for _, g, p in rows if p == g)
    missing = sum(1 for _, _, p in rows if p == MISSING)
    hit_rate = round(hits / n, 4) if n else 0.0
    vetoed = hit_rate < PRIMARY_THEME_VETO_BELOW
    passed = n > 0 and hit_rate >= GATE_OVERALL_HIT_RATE_MIN
    reasons: List[str] = []
    if vetoed:
        reasons.append(f"Primary theme hit rate {hit_rate:.4f} < {PRIMARY_THEME_VETO_BELOW:.2f} (VETO)")
    elif not passed:
        reasons.append(f"Primary theme hit rate {hit_rate:.4f} < {GATE_OVERALL_HIT_RATE_MIN:.2f}")
    return {
        "n": n,
        "hits": hits,
        "hit_rate": hit_rate,
        "missing_predictions": missing,
        "vetoed": vetoed,
        "passed": passed,
        "failure_reasons": reasons,
    }


def _inter_annotator_gate(
    pairs: Sequence[Tuple[str, str]],
    *,
    total_items: Optional[int] = None,
    require_full_coverage: bool = False,
) -> Dict[str, Any]:
    """PRD 8.1 Layer 2: pre-adjudication dual-annotator Cohen's kappa >= 0.61."""
    n = len(pairs)
    denom_items = n if total_items is None else int(total_items)
    missing_annotators = max(0, denom_items - n)
    coverage = round(n / denom_items, 4) if denom_items else 0.0
    a_labels = [a for a, _ in pairs]
    b_labels = [b for _, b in pairs]
    kappa = round(compute_cohens_kappa(a_labels, b_labels), 4) if n else 0.0
    exact = round(sum(1 for a, b in pairs if a == b) / n, 4) if n else 0.0
    kappa_ok = n > 0 and kappa >= GATE_COHENS_KAPPA_MIN
    coverage_ok = not require_full_coverage or (denom_items > 0 and missing_annotators == 0)
    passed = kappa_ok and coverage_ok
    reasons: List[str] = []
    if require_full_coverage and missing_annotators > 0:
        reasons.append(
            f"incomplete_annotator_coverage: only {n}/{denom_items} items carry dual-annotator pairs"
        )
    if not kappa_ok:
        reasons.append(f"Pre-adjudication annotator kappa {kappa:.4f} < {GATE_COHENS_KAPPA_MIN:.2f}")
    return {
        "n": n,
        "total_items": denom_items,
        "missing_annotators": missing_annotators,
        "coverage": coverage,
        "raw_agreement": exact,
        "kappa": kappa,
        "passed": passed,
        "failure_reasons": reasons,
    }


def _tag_scores(
    rows: Sequence[Tuple[frozenset, frozenset, bool]],
    min_support: int,
    required_themes: FrozenSet[str] = frozenset(),
    min_verified_themes: int = 1,
) -> Dict[str, Any]:
    """Multi-label theme scoring.

    Contract guarantees:
    - Every row carrying gold tags stays in recall & exact_match denominators (no missing-row shrinkage).
    - Failed calls (is_missing=True) count as empty prediction sets and never count as exact matches.
    - Required or high-gold-support themes with 0 predictions fail explicitly (`failed_zero_prediction`),
      and under-predicted (`0 < pred < min_support`) fail explicitly (`unverified_required` /
      `insufficient_predicted_support`) instead of sliding into plain `unverified`.
    - At least `min_verified_themes` must reach `min_support` predictions and enter Wilson gating.
    """
    tp = fp = fn = 0
    per_tp: Counter = Counter()
    per_pred: Counter = Counter()
    per_gold: Counter = Counter()
    exact = n = missing_rows = 0

    for gold, pred, is_missing in rows:
        n += 1
        if is_missing:
            missing_rows += 1
            eff_pred: frozenset = frozenset()
        else:
            eff_pred = pred
            exact += int(gold == eff_pred)
        tp += len(gold & eff_pred)
        fp += len(eff_pred - gold)
        fn += len(gold - eff_pred)
        for t in eff_pred:
            per_pred[t] += 1
            per_tp[t] += int(t in gold)
        for t in gold:
            per_gold[t] += 1

    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0

    all_tags = sorted(set(per_pred) | set(per_gold) | set(required_themes))
    per_tag: Dict[str, Dict[str, Any]] = {}
    gate_tags: List[str] = []
    verified_tags: List[str] = []
    passing_tags: List[str] = []
    failed_tags: List[str] = []
    unverified_tags: List[str] = []
    failure_reasons: List[str] = []

    for t in all_tags:
        pred_c = per_pred[t]
        gold_c = per_gold[t]
        is_req = t in required_themes
        prec_val = round(per_tp[t] / pred_c, 4) if pred_c else None
        wilson_val = round(wilson_lower_bound_95(per_tp[t], pred_c), 4) if pred_c else None
        rec_val = round(per_tp[t] / gold_c, 4) if gold_c else None

        if (is_req or gold_c >= min_support) and pred_c == 0:
            status = "failed_zero_prediction"
            tag_passed: Optional[bool] = False
            gate_tags.append(t)
            failed_tags.append(t)
            failure_reasons.append(f"Theme '{t}' has 0 model predictions (gold={gold_c}, required={is_req})")
        elif pred_c >= min_support:
            tag_passed = (wilson_val or 0.0) >= GATE_WILSON_LOWER_MIN
            status = "passed" if tag_passed else "failed_wilson"
            gate_tags.append(t)
            verified_tags.append(t)
            if tag_passed:
                passing_tags.append(t)
            else:
                failed_tags.append(t)
                failure_reasons.append(
                    f"Theme '{t}' precision Wilson 95% lower {wilson_val:.4f} < {GATE_WILSON_LOWER_MIN:.2f} (n={pred_c})"
                )
        elif is_req:
            status = "unverified_required"
            tag_passed = False
            gate_tags.append(t)
            failed_tags.append(t)
            unverified_tags.append(t)
            failure_reasons.append(
                f"Required theme '{t}' predicted {pred_c} < min_support {min_support} (unverified_required)"
            )
        elif gold_c >= min_support:
            status = "insufficient_predicted_support"
            tag_passed = False
            gate_tags.append(t)
            failed_tags.append(t)
            unverified_tags.append(t)
            failure_reasons.append(
                f"Theme '{t}' gold support {gold_c} >= {min_support} but predicted {pred_c} < {min_support} (insufficient_predicted_support)"
            )
        else:
            status = "unverified"
            tag_passed = None
            unverified_tags.append(t)

        per_tag[t] = {
            "predicted": pred_c,
            "gold": gold_c,
            "required": is_req,
            "precision": prec_val,
            "precision_wilson_lower_95": wilson_val,
            "recall": rec_val,
            "gate_status": status,
            "passed": tag_passed,
        }

    total_predicted_instances = sum(per_pred.values())
    if n > 0 and total_predicted_instances == 0 and sum(per_gold.values()) > 0:
        failure_reasons.append("Zero theme predictions returned across all gold-tagged rows")
    elif not gate_tags and n > 0:
        failure_reasons.append(f"No theme reached min_tag_support={min_support}; all themes remain unverified")

    eff_min_verified = max(1, int(min_verified_themes))
    if n > 0 and len(verified_tags) < eff_min_verified:
        failure_reasons.append(
            f"Verified themes reaching min_tag_support={min_support} count {len(verified_tags)} < min_verified_themes={eff_min_verified}"
        )

    tags_passed = (
        n > 0
        and len(verified_tags) >= eff_min_verified
        and len(failed_tags) == 0
        and total_predicted_instances > 0
    )

    return {
        "n": n,
        "missing_predictions": missing_rows,
        "exact_match": round(exact / n, 4) if n else None,
        "micro_precision": round(precision, 4),
        "micro_recall": round(recall, 4),
        "micro_f1": round(f1, 4),
        "min_tag_support": min_support,
        "min_verified_themes": eff_min_verified,
        "required_themes": sorted(required_themes),
        "tags_with_support": len(verified_tags),
        "verified_themes": verified_tags,
        "gate_evaluated_tags": len(gate_tags),
        "tags_passing_wilson": len(passing_tags),
        "failed_tags": failed_tags,
        "unverified_tags": unverified_tags,
        "passed": tags_passed,
        "failure_reasons": failure_reasons,
        "per_tag": per_tag,
    }


def _l1_domain_summary(
    preds: Sequence[Tuple[GoldItem, Prediction]],
    catalog_themes: Sequence[Mapping[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """Aggregate gold/prediction support and full-denominator accuracy by L1 domain."""
    theme_to_domain: Dict[str, str] = {}
    domain_order: List[str] = []
    domain_catalog_counts: Counter = Counter()
    for entry in catalog_themes:
        tid = str(entry.get("theme_id") or "")
        dom = str(entry.get("domain") or "Unknown")
        if dom not in domain_catalog_counts:
            domain_order.append(dom)
        if tid:
            theme_to_domain[tid] = dom
            domain_catalog_counts[dom] += 1

    ft_gold: Counter = Counter()
    ft_hits: Counter = Counter()
    tag_gold: Counter = Counter()
    tag_pred: Counter = Counter()
    tag_tp: Counter = Counter()
    covered: Dict[str, Set[str]] = {d: set() for d in domain_order}

    for item, pred in preds:
        if item.first_theme and item.first_theme in theme_to_domain:
            dom = theme_to_domain[item.first_theme]
            ft_gold[dom] += 1
            covered[dom].add(item.first_theme)
            if not pred.is_missing and pred.first_theme == item.first_theme:
                ft_hits[dom] += 1
        gold_tags = item.tags or frozenset()
        pred_tags = frozenset() if pred.is_missing else pred.tags
        for tid in gold_tags:
            dom = theme_to_domain.get(tid)
            if dom:
                tag_gold[dom] += 1
                covered[dom].add(tid)
                if tid in pred_tags:
                    tag_tp[dom] += 1
        for tid in pred_tags:
            dom = theme_to_domain.get(tid)
            if dom:
                tag_pred[dom] += 1

    summary: Dict[str, Dict[str, Any]] = {}
    for dom in domain_order:
        fg = ft_gold[dom]
        tg = tag_gold[dom]
        tp_c = tag_pred[dom]
        tp_hit = tag_tp[dom]
        summary[dom] = {
            "catalog_themes": domain_catalog_counts[dom],
            "covered_catalog_themes": len(covered[dom]),
            "first_theme_gold": fg,
            "first_theme_hits": ft_hits[dom],
            "first_theme_hit_rate": round(ft_hits[dom] / fg, 4) if fg else None,
            "gold_tag_instances": tg,
            "predicted_tag_instances": tp_c,
            "tag_precision": round(tp_hit / tp_c, 4) if tp_c else None,
            "tag_recall": round(tp_hit / tg, 4) if tg else None,
        }
    return summary


def evaluate(
    items: Sequence[GoldItem],
    predictor: Predictor,
    *,
    min_tag_support: int = DEFAULT_MIN_TAG_SUPPORT,
    required_themes: Optional[Sequence[str]] = None,
    min_coverage: float = DEFAULT_MIN_COVERAGE,
    require_prd_three_layer: bool = False,
    min_verified_themes: Optional[int] = None,
    gold_sha256: Optional[str] = None,
    strict_closed_set: bool = False,
) -> Dict[str, Any]:
    """Run all applicable evaluation layers and compute an explicit top-level `passed` verdict."""
    if not items:
        raise GoldValidationError("Cannot evaluate 0 gold items")

    eff_min_verified = (
        int(min_verified_themes)
        if min_verified_themes is not None
        else (DEFAULT_PRD_MIN_VERIFIED_THEMES if require_prd_three_layer else 1)
    )
    req_set = frozenset(str(t).strip() for t in (required_themes or []) if str(t).strip())
    preds = [(item, predictor(item)) for item in items]
    missing_total = sum(1 for _, p in preds if p.is_missing)
    predicted_count = len(items) - missing_total
    coverage = round(predicted_count / len(items), 4)

    result: Dict[str, Any] = {
        "items": len(items),
        "predicted": predicted_count,
        "missing_predictions": missing_total,
        "coverage": coverage,
        "gold_sha256": gold_sha256,
        "strict_closed_set": bool(strict_closed_set),
    }

    top_failures: List[str] = []
    if coverage < min_coverage:
        top_failures.append(f"Prediction coverage {coverage:.4f} < {min_coverage:.2f}")

    # Auxiliary sentiment & NPS gates (clearly separated from PRD 8.1 theme gates)
    sent = [(i.item_id, i.sentiment, p.sentiment or MISSING) for i, p in preds if i.sentiment]
    if sent:
        result["sentiment"] = _single_label_gate(sent)
        if not result["sentiment"]["passed"]:
            top_failures.extend(f"sentiment: {r}" for r in result["sentiment"]["failure_reasons"])

    nps = [(i.item_id, i.nps_class, p.nps_class or MISSING) for i, p in preds if i.nps_class]
    if nps:
        result["nps_class"] = _single_label_gate(nps)
        if not result["nps_class"]["passed"]:
            top_failures.extend(f"nps_class: {r}" for r in result["nps_class"]["failure_reasons"])

    # PRD 8.1 Layer 1: overall primary-theme hit rate (never shrinks denominator on failed calls)
    first_theme_rows = [
        (i.item_id, i.first_theme, MISSING if p.is_missing or not p.first_theme else p.first_theme)
        for i, p in preds
        if i.first_theme is not None
    ]
    if first_theme_rows:
        result["first_theme"] = _first_theme_gate(first_theme_rows)
        if not result["first_theme"]["passed"]:
            top_failures.extend(f"first_theme: {r}" for r in result["first_theme"]["failure_reasons"])

    # PRD 8.1 Layer 2: pre-adjudication dual-annotator Cohen's kappa
    annotator_pairs = [
        (i.annotator_a, i.annotator_b)
        for i, _ in preds
        if i.annotator_a is not None and i.annotator_b is not None
    ]
    if annotator_pairs:
        result["inter_annotator"] = _inter_annotator_gate(
            annotator_pairs,
            total_items=len(items),
            require_full_coverage=require_prd_three_layer,
        )
        if not result["inter_annotator"]["passed"]:
            top_failures.extend(f"inter_annotator: {r}" for r in result["inter_annotator"]["failure_reasons"])

    # PRD 8.1 Layer 3: multi-label per-theme precision Wilson lower bound + full-denominator recall
    tag_rows = [
        (i.tags, p.tags, p.is_missing)
        for i, p in preds
        if i.tags is not None
    ]
    if tag_rows:
        result["tags"] = _tag_scores(
            tag_rows,
            min_tag_support,
            required_themes=req_set,
            min_verified_themes=eff_min_verified,
        )
        if not result["tags"]["passed"]:
            top_failures.extend(f"tags: {r}" for r in result["tags"]["failure_reasons"])

    catalog_themes, _, _ = load_closed_set_catalog()[:3]
    result["l1_domain_summary"] = _l1_domain_summary(preds, catalog_themes)

    # Explicit PRD 8.1 three-layer status — never disguise sentiment/NPS as PRD theme-gate PASS.
    missing_prd_layers: List[str] = []
    if not first_theme_rows:
        missing_prd_layers.append("first_theme")
    if not annotator_pairs:
        missing_prd_layers.append("inter_annotator")
    if not tag_rows:
        missing_prd_layers.append("tags")

    if missing_prd_layers:
        prd_status = "incomplete_gold_schema"
        prd_passed = False
        prd_reasons = [f"Missing PRD 8.1 gold layers: {', '.join(missing_prd_layers)}"]
    else:
        prd_reasons = []
        if coverage < min_coverage:
            prd_reasons.append(f"Coverage {coverage:.4f} < {min_coverage:.2f}")
        if not result["first_theme"]["passed"]:
            prd_reasons.extend(result["first_theme"]["failure_reasons"])
        if len(annotator_pairs) < len(items):
            cov_msg = (
                f"incomplete_annotator_coverage: dual-annotator pairs "
                f"{len(annotator_pairs)}/{len(items)} < 100%"
            )
            if cov_msg not in prd_reasons:
                prd_reasons.append(cov_msg)
        if not result["inter_annotator"]["passed"]:
            for r in result["inter_annotator"]["failure_reasons"]:
                if r.startswith("incomplete_annotator_coverage:") and any(
                    x.startswith("incomplete_annotator_coverage:") for x in prd_reasons
                ):
                    continue
                prd_reasons.append(r)
        if not result["tags"]["passed"]:
            prd_reasons.extend(result["tags"]["failure_reasons"])
        prd_passed = len(prd_reasons) == 0
        if prd_passed:
            prd_status = "passed"
        elif len(annotator_pairs) < len(items):
            prd_status = "incomplete_annotator_coverage"
        else:
            prd_status = "failed"

    result["prd_three_layer_gate"] = {
        "status": prd_status,
        "passed": prd_passed,
        "missing_layers": missing_prd_layers,
        "failure_reasons": prd_reasons,
    }

    if require_prd_three_layer and not prd_passed:
        for r in prd_reasons:
            if r not in top_failures:
                top_failures.append(f"prd_three_layer_gate: {r}")

    scored_any = bool(sent or nps or first_theme_rows or annotator_pairs or tag_rows)
    if not scored_any:
        top_failures.append("No gold judgements found on any item")

    result["passed"] = scored_any and len(top_failures) == 0
    result["failure_reasons"] = top_failures
    result["thresholds"] = {
        "hit_rate_min": GATE_OVERALL_HIT_RATE_MIN,
        "primary_theme_veto_below": PRIMARY_THEME_VETO_BELOW,
        "kappa_min": GATE_COHENS_KAPPA_MIN,
        "wilson_lower_min": GATE_WILSON_LOWER_MIN,
        "min_tag_support": min_tag_support,
        "min_verified_themes": eff_min_verified,
        "min_coverage": min_coverage,
    }
    return result


def agreement_kappa(a: Sequence[str], b: Sequence[str]) -> float:
    return round(compute_cohens_kappa(list(a), list(b)), 4)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Score stored or live OpenAI-compatible predictions against a gold JSONL file."
    )
    parser.add_argument("gold", type=Path)
    parser.add_argument(
        "--provider",
        choices=("stored", "deepseek", "kimi", "moonshot", "openai"),
        default="stored",
        help="prediction source: stored JSONL fields or live OpenAI-compatible provider",
    )
    parser.add_argument("--prefix", default="llm", help="stored prediction prefix when --provider=stored")
    parser.add_argument("--model", default=None, help="override model name for live provider")
    parser.add_argument("--base-url", default=None, help="override OpenAI-compatible base URL")
    parser.add_argument("--api-key-env", default=None, help="environment variable NAME holding the API key")
    parser.add_argument("--timeout", type=float, default=20.0, help="per-request timeout in seconds")
    parser.add_argument(
        "--max-budget-usd",
        type=float,
        default=5.0,
        help="estimated USD cap; stops before the next request once exceeded (pair with provider-side spend limit)",
    )
    parser.add_argument("--input-usd-per-1m", type=float, default=None, help="explicit input token USD/1M rate")
    parser.add_argument("--output-usd-per-1m", type=float, default=None, help="explicit output token USD/1M rate")
    parser.add_argument("--tags-trusted", action="store_true", help="gold rows carry human tag judgements")
    parser.add_argument(
        "--strict-closed-set",
        action="store_true",
        help="reject any gold label/theme not in backend/nlp/themes_60_core.json",
    )
    parser.add_argument("--prd-gate", action="store_true", help="require full PRD 8.1 three-layer gate to pass")
    parser.add_argument("--min-tag-support", type=int, default=DEFAULT_MIN_TAG_SUPPORT)
    parser.add_argument("--min-coverage", type=float, default=DEFAULT_MIN_COVERAGE)
    parser.add_argument(
        "--required-themes",
        default="",
        help="comma-separated theme IDs that must appear and pass Wilson gate",
    )
    parser.add_argument(
        "--min-verified-themes",
        type=int,
        default=None,
        help="minimum distinct themes reaching min_tag_support (defaults to 4 under --prd-gate, 1 otherwise)",
    )
    parser.add_argument("--out", type=Path, help="also write the JSON report to this path (creates parent dirs)")
    parser.add_argument(
        "--no-fail-exit",
        action="store_true",
        help="always exit 0 even when quality gates fail (baseline inspection only)",
    )
    args = parser.parse_args(argv)

    validate_closed_set = bool(args.strict_closed_set or args.prd_gate)
    try:
        items = load_gold(
            args.gold,
            tags_trusted=args.tags_trusted,
            validate_closed_set=validate_closed_set,
        )
    except GoldValidationError as exc:
        print(json.dumps({"passed": False, "error": "gold_validation_error", "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2

    adapter = None
    if args.provider == "stored":
        predictor = stored_predictor(args.gold, args.prefix)
    else:
        from .openai_predictor import OpenAICompatiblePredictor

        adapter = OpenAICompatiblePredictor.from_env(
            args.provider,
            model=args.model,
            base_url=args.base_url,
            api_key_env=args.api_key_env,
            timeout_s=args.timeout,
            max_budget_usd=args.max_budget_usd,
            input_usd_per_1m=args.input_usd_per_1m,
            output_usd_per_1m=args.output_usd_per_1m,
        )
        predictor = adapter

    gold_sha256 = hashlib.sha256(args.gold.read_bytes()).hexdigest()
    eff_min_verified = (
        int(args.min_verified_themes)
        if args.min_verified_themes is not None
        else (DEFAULT_PRD_MIN_VERIFIED_THEMES if args.prd_gate else 1)
    )
    required_list = [t.strip() for t in args.required_themes.split(",") if t.strip()]
    report = evaluate(
        items,
        predictor,
        min_tag_support=args.min_tag_support,
        required_themes=required_list,
        min_coverage=args.min_coverage,
        require_prd_three_layer=args.prd_gate,
        min_verified_themes=eff_min_verified,
        gold_sha256=gold_sha256,
        strict_closed_set=validate_closed_set,
    )
    _, cat_ver, cat_sha = load_closed_set_theme_ids()
    report["catalog_binding"] = {"version": cat_ver, "sha256_prefix": cat_sha}
    if adapter is not None:
        report["adapter_stats"] = adapter.stats_dict()

    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    if args.no_fail_exit:
        return 0
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
