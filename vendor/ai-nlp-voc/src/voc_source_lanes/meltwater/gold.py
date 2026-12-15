#!/usr/bin/env python3
"""Local no-DB dry-run for Meltwater Gold labeling rows.

This script reads raw Meltwater JSON through the Silver dry-run helpers and
evaluates whether unique documents can form label-ready Gold rows. It keeps
strict full-text readiness separate from evidence-only review fallback. It
writes bounded aggregate metrics and redacted samples only; raw text is not
included. It does not call providers, connect to a database, write staging
tables, run labeling, or modify production state.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from . import silver


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SOURCE_ROOT = PROJECT_ROOT / "system_data" / "voc_data" / "meltwater"
DEFAULT_OUTPUT = PROJECT_ROOT / "tmp" / "outputs" / "meltwater_gold_labeling_dryrun_20260620.json"

DRYRUN_SCOPE = "meltwater_gold_labeling_dryrun_no_db_no_provider_no_staging"
DRYRUN_PASS = "meltwater_gold_labeling_dryrun_passed"
DRYRUN_PASS_WITH_FALLBACK = "meltwater_gold_labeling_dryrun_passed_with_evidence_only_fallback"
DRYRUN_WARN_COVERAGE = "meltwater_gold_labeling_dryrun_warn_label_coverage_below_target"
FALLBACK_STRICT_TEXT = "strict_text"
FALLBACK_EVIDENCE_ONLY = "evidence_only_review"
CONTEXT_FULL_TEXT = "full_text_evidence"
CONTEXT_EVIDENCE_ONLY = "evidence_only_review"
CONTEXT_BLOCKED = "blocked_missing_context"
BOUNDARY_STATUS = {
    "provider_call_status": "not_called",
    "database_connection_status": "not_connected",
    "staging_write_status": "none",
    "production_side_effect": "none",
    "labeling_run_status": "not_run",
}
BRAND_TERMS = ("momcozy", "mom cozy")


class MeltwaterGoldDryRunError(RuntimeError):
    pass


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Dry-run Meltwater Gold labeling row readiness.")
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    parser.add_argument("--package-name", default="latest", help="Package directory name, or latest by lexical order.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--sample-limit", type=int, default=5)
    parser.add_argument("--target-coverage", type=float, default=0.80)
    parser.add_argument(
        "--fallback-policy",
        choices=[FALLBACK_STRICT_TEXT, FALLBACK_EVIDENCE_ONLY],
        default=FALLBACK_STRICT_TEXT,
        help="strict_text requires usable text and evidence; evidence_only_review adds no-text evidence rows as review-only.",
    )
    parser.add_argument(
        "--fallback-min-evidence-count",
        type=int,
        default=1,
        help="Minimum relation evidence count for evidence_only_review fallback rows.",
    )
    args = parser.parse_args(argv)
    if args.fallback_min_evidence_count < 1:
        parser.error("--fallback-min-evidence-count must be >= 1")
    return args


def relation_values(record: dict[str, Any], path: str) -> list[Any]:
    value = silver.get_nested(record, path)
    return value if isinstance(value, list) else []


def count_brand_hits(record: dict[str, Any]) -> int:
    hits = 0
    for entity in relation_values(record, "enrichments.named_entities"):
        if isinstance(entity, dict):
            name = str(entity.get("name") or "").lower()
            hits += int(any(term in name for term in BRAND_TERMS))
    for keyword in relation_values(record, "matched.keywords"):
        name = str(keyword or "").lower()
        hits += int(any(term in name for term in BRAND_TERMS))
    return hits


def evidence_counts(record: dict[str, Any]) -> dict[str, int]:
    return {
        "keyphrases": len(relation_values(record, "enrichments.keyphrases")),
        "entities": len(relation_values(record, "enrichments.named_entities")),
        "hashtags": len(relation_values(record, "content.hashtags")),
        "matched_keywords": len(relation_values(record, "matched.keywords")),
    }


def text_score(flags: dict[str, bool | int]) -> int:
    return int(flags.get("voc_text_primary_present") is True) * 100000 + int(flags.get("body_length") or 0) + int(
        flags.get("opening_text_length") or 0
    ) + int(flags.get("title_length") or 0) + int(flags.get("hit_sentence_length") or 0)


def published_date(value: Any) -> str:
    if not isinstance(value, str) or not value:
        return ""
    return value[:10]


def numeric_value(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def base_features(record: dict[str, Any]) -> dict[str, Any]:
    text_flags = silver.text_flags(record)
    evidence = evidence_counts(record)
    evidence_total = sum(evidence.values())
    return {
        "doc_id": str(record.get("id") or ""),
        "review_date": published_date(record.get("published_date")),
        "content_type": record.get("content_type"),
        "source_name": silver.get_nested(record, "source.name"),
        "source_type": silver.get_nested(record, "source.type"),
        "source_domain": silver.get_nested(record, "source.domain"),
        "language_code": silver.get_nested(record, "enrichments.language_code"),
        "country_code": silver.get_nested(record, "location.country_code"),
        "sentiment": silver.get_nested(record, "enrichments.sentiment"),
        "engagement_total": numeric_value(silver.get_nested(record, "metrics.engagement.total")),
        "brand_entity_hit_count": count_brand_hits(record),
        "text_flags": text_flags,
        "text_score": text_score(text_flags),
        "evidence_counts": evidence,
        "evidence_total": evidence_total,
        "voc_text_primary_present": bool(text_flags.get("voc_text_primary_present")),
        "strict_label_context_ready": bool(text_flags.get("voc_text_primary_present")) and evidence_total > 0,
        "label_context_ready": bool(text_flags.get("voc_text_primary_present")) and evidence_total > 0,
        "raw_text_included": False,
    }


def evidence_only_candidate(item: dict[str, Any], args: argparse.Namespace) -> bool:
    return (not item["voc_text_primary_present"]) and item["evidence_total"] >= args.fallback_min_evidence_count


def label_context_mode(item: dict[str, Any], args: argparse.Namespace) -> str:
    if item["strict_label_context_ready"]:
        return CONTEXT_FULL_TEXT
    if args.fallback_policy == FALLBACK_EVIDENCE_ONLY and evidence_only_candidate(item, args):
        return CONTEXT_EVIDENCE_ONLY
    return CONTEXT_BLOCKED


def ready_for_selected_policy(item: dict[str, Any], args: argparse.Namespace) -> bool:
    return label_context_mode(item, args) != CONTEXT_BLOCKED


def release_gate_status(coverage: float, evidence_only_count: int, target_coverage: float) -> str:
    if coverage < target_coverage:
        return "blocked_label_coverage_below_target"
    if evidence_only_count:
        return "pending_precision_review_for_evidence_only_fallback"
    return "ready_for_strict_context_review"


def build_aggregates(args: argparse.Namespace) -> dict[str, Any]:
    package_dir = silver.select_package(args.source_root, args.package_name)
    inventory = silver.gate.read_json(package_dir / "source_inventory.json")
    sources = [source for source in inventory.get("sources", []) if isinstance(source, dict)]

    docs: dict[str, dict[str, Any]] = {}
    categories_by_doc: dict[str, set[str]] = defaultdict(set)
    aliases_by_doc: dict[str, set[str]] = defaultdict(set)
    occurrence_count = 0

    for source in sources:
        alias = str(source.get("alias") or "")
        category = str(source.get("category") or "")
        records = silver.load_records(silver.resolve_raw_source(package_dir, source))
        for record in records:
            doc_id = str(record.get("id") or "")
            if not doc_id:
                continue
            occurrence_count += 1
            categories_by_doc[doc_id].add(category)
            aliases_by_doc[doc_id].add(alias)
            features = base_features(record)
            existing = docs.get(doc_id)
            if existing is None or features["text_score"] > existing["text_score"]:
                docs[doc_id] = features

    unique_count = len(docs)
    strict_ready_count = sum(1 for item in docs.values() if item["strict_label_context_ready"])
    evidence_only_candidate_count = sum(1 for item in docs.values() if evidence_only_candidate(item, args))
    selected_evidence_only_count = (
        evidence_only_candidate_count if args.fallback_policy == FALLBACK_EVIDENCE_ONLY else 0
    )
    fallback_ready_count = strict_ready_count + evidence_only_candidate_count
    ready_count = sum(1 for item in docs.values() if ready_for_selected_policy(item, args))
    primary_text_count = sum(1 for item in docs.values() if item["voc_text_primary_present"])
    evidence_count = sum(1 for item in docs.values() if item["evidence_total"] > 0)
    brand_hit_count = sum(1 for item in docs.values() if item["brand_entity_hit_count"] > 0)
    engagement_count = sum(1 for item in docs.values() if item["engagement_total"] is not None)
    multi_category_count = sum(1 for doc_id in docs if len(categories_by_doc[doc_id]) > 1)
    multi_source_count = sum(1 for doc_id in docs if len(aliases_by_doc[doc_id]) > 1)
    coverage = ready_count / unique_count if unique_count else 0.0

    language_counts = Counter(str(item.get("language_code") or "unknown") for item in docs.values())
    sentiment_counts = Counter(str(item.get("sentiment") or "unknown") for item in docs.values())
    content_type_counts = Counter(str(item.get("content_type") or "unknown") for item in docs.values())
    label_context_mode_counts = Counter(label_context_mode(item, args) for item in docs.values())
    noise_class_counts = label_context_mode_counts.copy()
    evidence_totals = Counter()
    for item in docs.values():
        evidence_totals.update(item["evidence_counts"])

    sample_rows = []
    for doc_id, item in docs.items():
        if len(sample_rows) >= args.sample_limit:
            break
        mode = label_context_mode(item, args)
        sample_rows.append(
            {
                "doc_id": doc_id,
                "category_count": len(categories_by_doc[doc_id]),
                "categories": sorted(categories_by_doc[doc_id]),
                "source_alias_count": len(aliases_by_doc[doc_id]),
                "source_aliases": sorted(aliases_by_doc[doc_id]),
                "review_date": item["review_date"],
                "source_name": item["source_name"],
                "content_type": item["content_type"],
                "language_code": item["language_code"],
                "sentiment": item["sentiment"],
                "label_scope_hint": "generic_or_brand",
                "label_context_mode": mode,
                "label_context_ready": mode != CONTEXT_BLOCKED,
                "requires_precision_review": mode == CONTEXT_EVIDENCE_ONLY,
                "noise_class": mode,
                "text_flags": item["text_flags"],
                "evidence_counts": item["evidence_counts"],
                "brand_entity_hit_count": item["brand_entity_hit_count"],
                "engagement_total_present": item["engagement_total"] is not None,
                "raw_text_included": False,
            }
        )

    status = (
        DRYRUN_PASS_WITH_FALLBACK
        if coverage >= args.target_coverage and selected_evidence_only_count
        else DRYRUN_PASS
        if coverage >= args.target_coverage
        else DRYRUN_WARN_COVERAGE
    )
    return {
        "dryrun_scope": DRYRUN_SCOPE,
        "dryrun_status": status,
        "release_gate_status": release_gate_status(coverage, selected_evidence_only_count, args.target_coverage),
        "source_policy": silver.gate.SOURCE_POLICY,
        "source_root": str(args.source_root),
        "package_name": package_dir.name,
        "fallback_policy": args.fallback_policy,
        "fallback_min_evidence_count": args.fallback_min_evidence_count,
        "occurrence_count": occurrence_count,
        "unique_document_count": unique_count,
        "gold_candidate_rows": unique_count,
        "label_context_ready_count": ready_count,
        "target_coverage": args.target_coverage,
        "label_context_ready_rate": round(coverage, 6),
        "strict_label_context_ready_count": strict_ready_count,
        "strict_label_context_ready_rate": round(strict_ready_count / unique_count, 6) if unique_count else 0.0,
        "fallback_label_context_ready_count": fallback_ready_count,
        "fallback_label_context_ready_rate": round(fallback_ready_count / unique_count, 6) if unique_count else 0.0,
        "evidence_only_review_candidate_count": evidence_only_candidate_count,
        "evidence_only_review_count": selected_evidence_only_count,
        "blocked_missing_context_count": label_context_mode_counts.get(CONTEXT_BLOCKED, 0),
        "voc_text_primary_present_count": primary_text_count,
        "evidence_present_count": evidence_count,
        "brand_entity_hit_count": brand_hit_count,
        "engagement_total_present_count": engagement_count,
        "multi_category_document_count": multi_category_count,
        "multi_source_document_count": multi_source_count,
        "single_doc_category_column_loss_risk_count": multi_category_count,
        "language_counts_top": dict(language_counts.most_common(12)),
        "sentiment_counts": dict(sorted(sentiment_counts.items())),
        "content_type_counts": dict(content_type_counts.most_common(12)),
        "label_context_mode_counts": dict(sorted(label_context_mode_counts.items())),
        "noise_class_counts": dict(sorted(noise_class_counts.items())),
        "evidence_totals": dict(sorted(evidence_totals.items())),
        "label_scope_hint_counts": {"generic_or_brand": unique_count, "spu_level": 0},
        "sample_gold_rows_redacted": sample_rows,
        "raw_text_included": False,
        **BOUNDARY_STATUS,
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    summary = build_aggregates(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> None:
    print(json.dumps(run(parse_args(argv)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
