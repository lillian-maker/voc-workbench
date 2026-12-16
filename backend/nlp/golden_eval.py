"""Gold-set evaluation harness for the labelling model (A7).

Scores any predictor against a gold JSONL file with the workbench's three-layer gate:
overall hit rate, Cohen's kappa, and per-class Wilson 95% lower bound. Stored predictions in the
gold file give today's baseline; a live model endpoint plugs in through `Predictor`.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from .tagger_router import (
    GATE_COHENS_KAPPA_MIN,
    GATE_OVERALL_HIT_RATE_MIN,
    GATE_WILSON_LOWER_MIN,
    GoldEvalRecord,
    compute_cohens_kappa,
    evaluate_gold_gate,
    wilson_lower_bound_95,
)


@dataclass(frozen=True)
class GoldItem:
    item_id: str
    text: str
    language: str
    sentiment: Optional[str]
    nps_class: Optional[str]
    tags: Optional[frozenset]  # None when the gold row carries no human tag judgement


@dataclass(frozen=True)
class Prediction:
    sentiment: Optional[str]
    nps_class: Optional[str]
    tags: frozenset = field(default_factory=frozenset)


Predictor = Callable[[GoldItem], Prediction]

# Stands in for a prediction the model did not return, so a failed call counts as a miss rather than
# silently shrinking the denominator.
MISSING = "__missing__"


def _tag_ids(raw: object) -> frozenset:
    """Tag lists appear both as [{"tag_id": ...}] and as plain ["TAG_..."] in the vendored gold files."""
    out = set()
    for t in raw or []:
        if isinstance(t, str):
            tid = t
        elif isinstance(t, Mapping):
            tid = t.get("tag_id")
        else:
            tid = None
        if tid:
            out.add(str(tid))
    return frozenset(out)


def load_gold(path: Path, *, tags_trusted: bool) -> List[GoldItem]:
    items = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        tags = _tag_ids(row.get("golden_labels"))
        items.append(
            GoldItem(
                item_id=str(row["review_id"]),
                text=str(row.get("text") or ""),
                language=str(row.get("language") or ""),
                sentiment=row.get("golden_overall_sentiment"),
                nps_class=row.get("golden_proxy_nps"),
                tags=tags if tags_trusted else None,
            )
        )
    return items


def stored_predictor(path: Path, prefix: str) -> Predictor:
    """Replay predictions saved next to the gold rows (e.g. prefix 'llm' or 'kimi')."""
    saved: Dict[str, Prediction] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if f"{prefix}_pred" not in row:
            continue
        saved[str(row["review_id"])] = Prediction(
            sentiment=row.get(f"{prefix}_overall_sentiment"),
            nps_class=row.get(f"{prefix}_proxy_nps"),
            tags=_tag_ids(row.get(f"{prefix}_pred")),
        )

    def predict(item: GoldItem) -> Prediction:
        return saved.get(item.item_id, Prediction(None, None))

    return predict


def _single_label_gate(rows: Sequence[Tuple[str, str, str]]) -> Dict[str, object]:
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


def _tag_scores(pairs: Iterable[Tuple[frozenset, frozenset]], min_support: int) -> Dict[str, object]:
    tp = fp = fn = 0
    per_tp: Counter = Counter()
    per_pred: Counter = Counter()
    per_gold: Counter = Counter()
    exact = n = 0
    for gold, pred in pairs:
        n += 1
        exact += int(gold == pred)
        tp += len(gold & pred)
        fp += len(pred - gold)
        fn += len(gold - pred)
        for t in pred:
            per_pred[t] += 1
            per_tp[t] += int(t in gold)
        for t in gold:
            per_gold[t] += 1
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    per_tag = {}
    for t in sorted(set(per_pred) | set(per_gold)):
        if per_pred[t] < min_support and per_gold[t] < min_support:
            continue
        per_tag[t] = {
            "predicted": per_pred[t],
            "gold": per_gold[t],
            "precision": round(per_tp[t] / per_pred[t], 4) if per_pred[t] else None,
            "precision_wilson_lower_95": round(wilson_lower_bound_95(per_tp[t], per_pred[t]), 4) if per_pred[t] else None,
            "recall": round(per_tp[t] / per_gold[t], 4) if per_gold[t] else None,
        }
    gate_tags = [t for t, v in per_tag.items() if v["predicted"] >= min_support]
    return {
        "n": n,
        "exact_match": round(exact / n, 4) if n else None,
        "micro_precision": round(precision, 4),
        "micro_recall": round(recall, 4),
        "micro_f1": round(f1, 4),
        "tags_with_support": len(gate_tags),
        "tags_passing_wilson": sum(
            1 for t in gate_tags if (per_tag[t]["precision_wilson_lower_95"] or 0) >= GATE_WILSON_LOWER_MIN
        ),
        "per_tag": per_tag,
    }


def evaluate(items: Sequence[GoldItem], predictor: Predictor, *, min_tag_support: int = 5) -> Dict[str, object]:
    preds = [(item, predictor(item)) for item in items]
    covered = [(i, p) for i, p in preds if p.sentiment is not None]
    result: Dict[str, object] = {"items": len(items), "predicted": len(covered)}
    # Every row with a gold judgement is scored; a missing prediction is a miss.
    sent = [(i.item_id, i.sentiment, p.sentiment or MISSING) for i, p in preds if i.sentiment]
    if sent:
        result["sentiment"] = _single_label_gate(sent)
    nps = [(i.item_id, i.nps_class, p.nps_class or MISSING) for i, p in preds if i.nps_class]
    if nps:
        result["nps_class"] = _single_label_gate(nps)
    # Tag scoring skips rows the model failed on entirely; they already count against sentiment/NPS.
    tag_pairs = [(i.tags, p.tags) for i, p in covered if i.tags is not None]
    if tag_pairs:
        result["tags"] = _tag_scores(tag_pairs, min_tag_support)
    result["thresholds"] = {
        "hit_rate_min": GATE_OVERALL_HIT_RATE_MIN,
        "kappa_min": GATE_COHENS_KAPPA_MIN,
        "wilson_lower_min": GATE_WILSON_LOWER_MIN,
    }
    return result


def agreement_kappa(a: Sequence[str], b: Sequence[str]) -> float:
    return round(compute_cohens_kappa(list(a), list(b)), 4)


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="Score stored or live OpenAI-compatible predictions against a gold JSONL file.")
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
    parser.add_argument("--max-budget-usd", type=float, default=5.0, help="hard USD budget cap for live eval")
    parser.add_argument("--tags-trusted", action="store_true", help="gold rows carry human tag judgements")
    parser.add_argument("--min-tag-support", type=int, default=5)
    parser.add_argument("--out", type=Path, help="also write the JSON report to this path")
    args = parser.parse_args(argv)
    items = load_gold(args.gold, tags_trusted=args.tags_trusted)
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
        )
        predictor = adapter
    report = evaluate(items, predictor, min_tag_support=args.min_tag_support)
    if adapter is not None:
        report["adapter_stats"] = adapter.stats_dict()
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
