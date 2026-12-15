#!/usr/bin/env python3
"""Build a local review pack for Meltwater evidence-only Gold candidates.

This script samples documents that have Meltwater relation evidence but no
usable VOC text. It writes a JSON summary and a CSV worksheet for manual
precision review. It does not include body/title/opening/hit_sentence text,
call providers, connect to a database, write staging tables, run labeling, or
modify production state.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from . import gold


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SOURCE_ROOT = PROJECT_ROOT / "system_data" / "voc_data" / "meltwater"
DEFAULT_OUTPUT_JSON = PROJECT_ROOT / "tmp" / "outputs" / "meltwater_evidence_only_precision_review_20260620.json"
DEFAULT_OUTPUT_CSV = PROJECT_ROOT / "tmp" / "outputs" / "meltwater_evidence_only_precision_review_worksheet_20260620.csv"

REVIEW_SCOPE = "meltwater_evidence_only_precision_review_no_db_no_provider_no_staging"
REVIEW_STATUS_PENDING = "pending_manual_precision_review"
PRECISION_GATE_STATUS = "manual_review_pending"
BOUNDARY_STATUS = {
    "provider_call_status": "not_called",
    "database_connection_status": "not_connected",
    "staging_write_status": "none",
    "production_side_effect": "none",
    "labeling_run_status": "not_run",
    "manual_review_status": "pending",
}
CSV_FIELDS = [
    "review_id",
    "doc_id",
    "review_status",
    "manual_precision_decision",
    "rejection_reason",
    "reviewer",
    "reviewed_at",
    "category_candidates",
    "source_aliases",
    "review_date",
    "source_name",
    "content_type",
    "language_code",
    "country_code",
    "sentiment",
    "evidence_total",
    "evidence_profile",
    "keyphrases_sample",
    "entities_sample",
    "hashtags_sample",
    "matched_keywords_sample",
    "brand_entity_hit_count",
    "engagement_total_present",
    "multi_category_flag",
    "multi_source_flag",
    "label_context_mode",
    "requires_precision_review",
    "raw_text_included",
    "body_title_opening_hit_sentence_included",
    "review_instruction",
]
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_RE = re.compile(r"\+?\d[\d\s().-]{7,}\d")
URL_RE = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>\"']+")
HANDLE_RE = re.compile(r"(?<![\w@])@[A-Za-z0-9_][A-Za-z0-9_.-]{1,}")
REVIEW_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LANGUAGE_CODE_RE = re.compile(r"^[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{2,8})?$")
COUNTRY_CODE_RE = re.compile(r"^[A-Za-z]{2}$")
ALLOWED_CONTENT_TYPES = frozenset({"forum", "forum post", "social post"})
PERSON_ENTITY_TYPES = frozenset({"person", "people", "individual", "author", "per"})
ALLOWED_ENTITY_TYPES = frozenset({"organization", "organisation", "org", "company", "brand", "product"})


class MeltwaterEvidenceReviewError(RuntimeError):
    pass


silver = gold.silver


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a Meltwater evidence-only precision review pack.")
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    parser.add_argument("--package-name", default="latest", help="Package directory name, or latest by lexical order.")
    parser.add_argument("--output-json", type=Path, default=DEFAULT_OUTPUT_JSON)
    parser.add_argument("--output-csv", type=Path, default=DEFAULT_OUTPUT_CSV)
    parser.add_argument("--sample-size", type=int, default=120)
    parser.add_argument("--per-stratum-limit", type=int, default=5)
    parser.add_argument("--min-evidence-count", type=int, default=1)
    parser.add_argument("--evidence-value-limit", type=int, default=4)
    parser.add_argument("--evidence-value-max-chars", type=int, default=80)
    args = parser.parse_args(argv)
    if args.sample_size < 1:
        parser.error("--sample-size must be >= 1")
    if args.per_stratum_limit < 1:
        parser.error("--per-stratum-limit must be >= 1")
    if args.min_evidence_count < 1:
        parser.error("--min-evidence-count must be >= 1")
    if args.evidence_value_limit < 1:
        parser.error("--evidence-value-limit must be >= 1")
    if args.evidence_value_max_chars < 12:
        parser.error("--evidence-value-max-chars must be >= 12")
    return args


def redact_sensitive_text(value: Any) -> str:
    text = str(value or "").strip()
    text = EMAIL_RE.sub("[email_redacted]", text)
    text = PHONE_RE.sub("[phone_redacted]", text)
    text = URL_RE.sub("[url_redacted]", text)
    text = HANDLE_RE.sub("[handle_redacted]", text)
    return " ".join(text.split())


def clean_value(value: Any, max_chars: int) -> str:
    text = redact_sensitive_text(value)
    if len(text) > max_chars:
        return text[: max_chars - 3] + "..."
    return text


def safe_identifier(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    if redact_sensitive_text(raw) != " ".join(raw.split()):
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
        return f"MW-DOC-{digest}"
    return raw


def normalize_review_date(value: Any) -> str:
    raw = str(value or "").strip()
    if not REVIEW_DATE_RE.fullmatch(raw):
        return ""
    try:
        date.fromisoformat(raw)
    except ValueError:
        return ""
    return raw


def normalize_content_type(value: Any) -> str:
    raw = " ".join(str(value or "").strip().lower().split())
    return raw if raw in ALLOWED_CONTENT_TYPES else "unknown"


def normalize_language_code(value: Any) -> str:
    raw = str(value or "").strip()
    if not LANGUAGE_CODE_RE.fullmatch(raw):
        return "unknown"
    return raw.replace("_", "-").lower()


def normalize_country_code(value: Any) -> str:
    raw = str(value or "").strip()
    return raw.upper() if COUNTRY_CODE_RE.fullmatch(raw) else ""


def normalize_sentiment(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"positive", "pos", "正向", "正面"}:
        return "positive"
    if raw in {"negative", "neg", "负向", "负面"}:
        return "negative"
    if raw in {"neutral", "neu", "中性"}:
        return "neutral"
    if raw in {"mixed", "混合"}:
        return "mixed"
    return "unknown"


def relation_sample(record: dict[str, Any], path: str, args: argparse.Namespace, name_key: str | None = None) -> list[str]:
    values = gold.relation_values(record, path)
    sampled: list[str] = []
    for value in values:
        raw_value = value.get(name_key) if isinstance(value, dict) and name_key else value
        cleaned = clean_value(raw_value, args.evidence_value_max_chars)
        if cleaned:
            sampled.append(cleaned)
        if len(sampled) >= args.evidence_value_limit:
            break
    return sampled


def entity_sample(record: dict[str, Any], args: argparse.Namespace) -> list[str]:
    sampled: list[str] = []
    for value in gold.relation_values(record, "enrichments.named_entities"):
        if not isinstance(value, dict):
            cleaned = "[entity_redacted]"
        else:
            entity_type = str(value.get("type") or "").strip().lower()
            if entity_type in PERSON_ENTITY_TYPES:
                cleaned = "[person_entity_redacted]"
            elif entity_type not in ALLOWED_ENTITY_TYPES:
                cleaned = "[entity_redacted]"
            else:
                cleaned = clean_value(value.get("name"), args.evidence_value_max_chars)
        if cleaned:
            sampled.append(cleaned)
        if len(sampled) >= args.evidence_value_limit:
            break
    return sampled


def evidence_samples(record: dict[str, Any], args: argparse.Namespace) -> dict[str, list[str]]:
    return {
        "keyphrases": relation_sample(record, "enrichments.keyphrases", args),
        "entities": entity_sample(record, args),
        "hashtags": relation_sample(record, "content.hashtags", args),
        "matched_keywords": relation_sample(record, "matched.keywords", args),
    }


def evidence_profile(evidence: dict[str, int]) -> str:
    present = [name for name, count in sorted(evidence.items()) if count > 0]
    return "+".join(present) if present else "none"


def json_cell(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def build_candidates(args: argparse.Namespace) -> tuple[Path, list[dict[str, Any]]]:
    package_dir = silver.select_package(args.source_root, args.package_name)
    inventory = silver.gate.read_json(package_dir / "source_inventory.json")
    sources = [source for source in inventory.get("sources", []) if isinstance(source, dict)]

    docs: dict[str, dict[str, Any]] = {}
    categories_by_doc: dict[str, set[str]] = defaultdict(set)
    aliases_by_doc: dict[str, set[str]] = defaultdict(set)

    for source in sources:
        alias = str(source.get("alias") or "")
        category = str(source.get("category") or "")
        records = silver.load_records(silver.resolve_raw_source(package_dir, source))
        for record in records:
            doc_id = str(record.get("id") or "")
            if not doc_id:
                continue
            categories_by_doc[doc_id].add(category)
            aliases_by_doc[doc_id].add(alias)
            features = gold.base_features(record)
            features["_record"] = record
            current = docs.get(doc_id)
            current_score = (current["text_score"], current["evidence_total"]) if current else None
            next_score = (features["text_score"], features["evidence_total"])
            if current is None or next_score > current_score:
                docs[doc_id] = features

    candidates: list[dict[str, Any]] = []
    for doc_id, item in docs.items():
        if item["voc_text_primary_present"] or item["evidence_total"] < args.min_evidence_count:
            continue
        categories = sorted(categories_by_doc[doc_id])
        aliases = sorted(aliases_by_doc[doc_id])
        samples = evidence_samples(item["_record"], args)
        profile = evidence_profile(item["evidence_counts"])
        candidates.append(
            {
                "doc_id": safe_identifier(doc_id),
                "category_candidates": [clean_value(value, args.evidence_value_max_chars) for value in categories],
                "source_aliases": [clean_value(value, args.evidence_value_max_chars) for value in aliases],
                "review_date": normalize_review_date(item["review_date"]),
                "source_name": clean_value(item["source_name"], args.evidence_value_max_chars),
                "content_type": normalize_content_type(item["content_type"]),
                "language_code": normalize_language_code(item["language_code"]),
                "country_code": normalize_country_code(item["country_code"]),
                "sentiment": normalize_sentiment(item["sentiment"]),
                "evidence_total": item["evidence_total"],
                "evidence_counts": item["evidence_counts"],
                "evidence_profile": profile,
                "evidence_samples": samples,
                "brand_entity_hit_count": item["brand_entity_hit_count"],
                "engagement_total_present": item["engagement_total"] is not None,
                "multi_category_flag": len(categories) > 1,
                "multi_source_flag": len(aliases) > 1,
            }
        )
    return package_dir, sorted(candidates, key=lambda row: row["doc_id"])


def stratum_key(row: dict[str, Any]) -> tuple[str, str, str, str]:
    categories = "+".join(row["category_candidates"]) or "uncategorized"
    return (categories, str(row["content_type"]), str(row["language_code"]), str(row["evidence_profile"]))


def category_key(row: dict[str, Any]) -> str:
    return "+".join(row["category_candidates"]) or "uncategorized"


def stratum_queue(rows: list[dict[str, Any]], per_stratum_limit: int) -> list[dict[str, Any]]:
    strata: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        strata[stratum_key(row)].append(row)

    queue: list[dict[str, Any]] = []
    selected_ids: set[str] = set()
    round_index = 0
    while True:
        added = False
        for key in sorted(strata):
            rows_for_key = strata[key]
            if round_index >= per_stratum_limit or round_index >= len(rows_for_key):
                continue
            row = rows_for_key[round_index]
            if row["doc_id"] in selected_ids:
                continue
            queue.append(row)
            selected_ids.add(row["doc_id"])
            added = True
        if not added:
            break
        round_index += 1
    return queue


def stratified_sample(candidates: list[dict[str, Any]], args: argparse.Namespace) -> list[dict[str, Any]]:
    by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in candidates:
        by_category[category_key(row)].append(row)

    category_queues = {
        category: stratum_queue(rows, args.per_stratum_limit) for category, rows in sorted(by_category.items())
    }

    selected: list[dict[str, Any]] = []
    selected_ids: set[str] = set()
    round_index = 0
    while len(selected) < args.sample_size:
        added = False
        for category in sorted(category_queues):
            queue = category_queues[category]
            if round_index >= len(queue):
                continue
            row = queue[round_index]
            if row["doc_id"] in selected_ids:
                continue
            selected.append(row)
            selected_ids.add(row["doc_id"])
            added = True
            if len(selected) >= args.sample_size:
                return selected
        if not added:
            break
        round_index += 1

    # If the category-balanced capped queues are exhausted, fill deterministically.
    for row in candidates:
        if len(selected) >= args.sample_size:
            break
        if row["doc_id"] in selected_ids:
            continue
        selected.append(row)
        selected_ids.add(row["doc_id"])
    return selected


def worksheet_row(index: int, row: dict[str, Any]) -> dict[str, Any]:
    samples = row["evidence_samples"]
    return {
        "review_id": f"MW-EOR-{index:04d}",
        "doc_id": row["doc_id"],
        "review_status": "pending",
        "manual_precision_decision": "",
        "rejection_reason": "",
        "reviewer": "",
        "reviewed_at": "",
        "category_candidates": json_cell(row["category_candidates"]),
        "source_aliases": json_cell(row["source_aliases"]),
        "review_date": row["review_date"],
        "source_name": row["source_name"],
        "content_type": row["content_type"],
        "language_code": row["language_code"],
        "country_code": row["country_code"],
        "sentiment": row["sentiment"],
        "evidence_total": row["evidence_total"],
        "evidence_profile": row["evidence_profile"],
        "keyphrases_sample": json_cell(samples["keyphrases"]),
        "entities_sample": json_cell(samples["entities"]),
        "hashtags_sample": json_cell(samples["hashtags"]),
        "matched_keywords_sample": json_cell(samples["matched_keywords"]),
        "brand_entity_hit_count": row["brand_entity_hit_count"],
        "engagement_total_present": str(row["engagement_total_present"]).lower(),
        "multi_category_flag": str(row["multi_category_flag"]).lower(),
        "multi_source_flag": str(row["multi_source_flag"]).lower(),
        "label_context_mode": gold.CONTEXT_EVIDENCE_ONLY,
        "requires_precision_review": "true",
        "raw_text_included": "false",
        "body_title_opening_hit_sentence_included": "false",
        "review_instruction": "decide whether evidence-only context is safe for generic_or_brand Meltwater VOC labeling",
    }


def write_worksheet(rows: list[dict[str, Any]], output_csv: Path) -> None:
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def summarize(args: argparse.Namespace) -> dict[str, Any]:
    package_dir, candidates = build_candidates(args)
    sampled = stratified_sample(candidates, args)
    worksheet_rows = [worksheet_row(index, row) for index, row in enumerate(sampled, start=1)]
    write_worksheet(worksheet_rows, args.output_csv)

    language_counts = Counter(str(row["language_code"]) for row in candidates)
    content_type_counts = Counter(str(row["content_type"]) for row in candidates)
    evidence_profile_counts = Counter(str(row["evidence_profile"]) for row in candidates)
    category_counts: Counter[str] = Counter()
    for row in candidates:
        category_counts.update(row["category_candidates"])

    summary = {
        "review_scope": REVIEW_SCOPE,
        "review_status": REVIEW_STATUS_PENDING,
        "precision_gate_status": PRECISION_GATE_STATUS,
        "release_gate_status": "pending_precision_review_for_evidence_only_fallback",
        "source_policy": silver.gate.SOURCE_POLICY,
        "source_root": str(args.source_root),
        "package_name": package_dir.name,
        "candidate_count": len(candidates),
        "sample_size_requested": args.sample_size,
        "sample_row_count": len(sampled),
        "sample_strategy": "deterministic_category_round_robin_stratified_by_content_type_language_evidence_profile",
        "per_stratum_limit": args.per_stratum_limit,
        "min_evidence_count": args.min_evidence_count,
        "evidence_value_limit": args.evidence_value_limit,
        "evidence_value_max_chars": args.evidence_value_max_chars,
        "worksheet_path": str(args.output_csv),
        "summary_path": str(args.output_json),
        "language_counts_top": dict(language_counts.most_common(12)),
        "content_type_counts_top": dict(content_type_counts.most_common(12)),
        "category_counts": dict(sorted(category_counts.items())),
        "evidence_profile_counts_top": dict(evidence_profile_counts.most_common(12)),
        "multi_category_candidate_count": sum(1 for row in candidates if row["multi_category_flag"]),
        "multi_source_candidate_count": sum(1 for row in candidates if row["multi_source_flag"]),
        "raw_text_included": False,
        "evidence_values_included": True,
        "body_title_opening_hit_sentence_included": False,
        **BOUNDARY_STATUS,
    }
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> None:
    print(json.dumps(summarize(parse_args(argv)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
