"""Active learning queue manager.

Post-processes the active_learning_queue.jsonl produced by llm_consensus.py:
  - Dedupes by review_id (keeps the most recent entry)
  - Sorts by queue_priority (high → medium → low) then by data_source
  - Optionally slices a subset for human triage (--slice-top N)
  - Reports queue health stats (size by priority, by source, by reason)

Output:
  --output       cleaned + sorted full queue (jsonl)
  --slice-top N  optional --slice-top-out subset for immediate triage
  --stats-out    JSON summary
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, OrderedDict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass
class QueueStats:
    rows_seen: int = 0
    rows_loaded: int = 0
    parse_errors: int = 0
    skipped_non_object: int = 0
    skipped_missing_review_id: int = 0
    dedupe_removed: int = 0


def stream_jsonl(path: Path, stats: QueueStats | None = None) -> Iterator[dict]:
    with path.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            if stats is not None:
                stats.rows_seen += 1
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                if stats is not None:
                    stats.parse_errors += 1
                print(f"Skipping malformed JSONL line {line_no} in {path}: {exc}", file=sys.stderr)
                continue
            if not isinstance(row, dict):
                if stats is not None:
                    stats.skipped_non_object += 1
                continue
            if stats is not None:
                stats.rows_loaded += 1
            yield row


def load_jsonl(path: Path, stats: QueueStats | None = None) -> list[dict]:
    return list(stream_jsonl(path, stats=stats))


def dedupe_keep_last(records: Iterable[dict], stats: QueueStats | None = None) -> list[dict]:
    seen: OrderedDict[str, dict] = OrderedDict()
    for r in records:
        rid = r.get("review_id")
        if not isinstance(rid, str) or not rid.strip():
            if stats is not None:
                stats.skipped_missing_review_id += 1
            continue
        if rid in seen and stats is not None:
            stats.dedupe_removed += 1
        seen[rid] = r
    return list(seen.values())


def priority_label(rec: dict) -> str:
    value = rec.get("queue_priority", "low")
    if not isinstance(value, str):
        return "low"
    value = value.strip().lower()
    return value if value in PRIORITY_ORDER else "low"


def text_field(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def sort_key(rec: dict) -> tuple[int, str, str]:
    return (
        PRIORITY_ORDER[priority_label(rec)],
        text_field(rec.get("data_source")),
        text_field(rec.get("review_id")),
    )


def reason_keys(rec: dict) -> list[str]:
    reason = rec.get("disagreement_reason") or ""
    if not isinstance(reason, str):
        return []
    keys: list[str] = []
    for item in reason.split(";"):
        key = item.strip().split(":")[0].split("=")[0].strip()
        if key:
            keys.append(key)
    return keys


def write_jsonl(path: Path, records: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")


def build_queue(records: Iterable[dict], stats: QueueStats | None = None) -> list[dict]:
    deduped = dedupe_keep_last(records, stats=stats)
    deduped.sort(key=sort_key)
    return deduped


def build_summary(raw: list[dict], queue: list[dict], stats: QueueStats) -> dict:
    by_priority = Counter(priority_label(r) for r in queue)
    by_source = Counter(r.get("data_source") or "?" for r in queue)
    by_reason = Counter()
    for r in queue:
        by_reason.update(reason_keys(r))

    return {
        "n_total": len(queue),
        "n_raw_input": len(raw),
        "by_priority": dict(by_priority),
        "by_source": dict(by_source),
        "by_reason": dict(by_reason),
        "n_dedupe_removed": stats.dedupe_removed,
        "n_parse_errors": stats.parse_errors,
        "n_skipped_non_object": stats.skipped_non_object,
        "n_skipped_missing_review_id": stats.skipped_missing_review_id,
    }


def run_queue(
    input_path: Path,
    output_path: Path,
    *,
    slice_top: int | None = None,
    slice_top_out: Path | None = None,
    stats_out: Path | None = None,
) -> dict:
    stats = QueueStats()
    raw = load_jsonl(input_path, stats=stats)
    queue = build_queue(raw, stats=stats)
    write_jsonl(output_path, queue)

    summary = build_summary(raw, queue, stats)
    by_reason = Counter(summary["by_reason"])

    print(f"Loaded:  {len(raw)}")
    print(f"Deduped: {len(queue)}")
    print(f"\nBy priority:  {summary['by_priority']}")
    print(f"By source:    {summary['by_source']}")
    print("By reason:")
    for reason, n in by_reason.most_common(10):
        print(f"  {reason:30} ×{n}")

    if slice_top is not None and slice_top_out:
        slice_n = min(slice_top, len(queue))
        write_jsonl(slice_top_out, queue[:slice_n])
        print(f"\n📌 Top-{slice_n} slice: {slice_top_out}")

    if stats_out:
        stats_out.parent.mkdir(parents=True, exist_ok=True)
        stats_out.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"📊 Stats: {stats_out}")

    print(f"\n✅ Queue: {output_path}")
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--slice-top", type=int, default=None,
                    help="Take top N high-priority entries to a separate file")
    ap.add_argument("--slice-top-out", type=Path, default=None)
    ap.add_argument("--stats-out", type=Path, default=None)
    args = ap.parse_args(argv)

    if not args.input.exists():
        print(f"Not found: {args.input}", file=sys.stderr)
        return 2
    if args.slice_top is not None and args.slice_top < 0:
        print("--slice-top must be non-negative", file=sys.stderr)
        return 2

    run_queue(
        args.input,
        args.output,
        slice_top=args.slice_top,
        slice_top_out=args.slice_top_out,
        stats_out=args.stats_out,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
