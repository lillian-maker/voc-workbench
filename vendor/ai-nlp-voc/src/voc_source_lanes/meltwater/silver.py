#!/usr/bin/env python3
"""Local no-DB dry-run for Meltwater raw JSON to Silver graph tables.

This script reads the latest validated Meltwater source_inventory package by
default, resolves raw JSON/JSONL files using the same path policy as the source
gate, and produces bounded Silver-layer counts plus redacted samples. It does
not call providers, connect to a database, write staging tables, or modify
production state.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from . import source_gate as gate


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SOURCE_ROOT = PROJECT_ROOT / "system_data" / "voc_data" / "meltwater"
DEFAULT_OUTPUT = PROJECT_ROOT / "tmp" / "outputs" / "meltwater_silver_dryrun_20260620.json"

DRYRUN_SCOPE = "meltwater_raw_to_silver_dryrun_no_db_no_provider_no_staging"
DRYRUN_PASS = "meltwater_silver_dryrun_passed"
DRYRUN_BLOCKED_SOURCE = "blocked_source_gate_not_passed"
BOUNDARY_STATUS = {
    "provider_call_status": "not_called",
    "database_connection_status": "not_connected",
    "staging_write_status": "none",
    "production_side_effect": "none",
}

RELATION_PATHS = {
    "hashtag": "content.hashtags",
    "mention": "content.mentions",
    "emoji": "content.emojis",
    "link": "content.links",
    "keyphrase": "enrichments.keyphrases",
    "named_entity": "enrichments.named_entities",
    "matched_input": "matched.inputs",
    "matched_keyword": "matched.keywords",
    "outlet_type": "source.outlet_types",
    "custom_tag": "custom.tags",
    "custom_category": "custom.custom_categories",
    "custom_field": "custom.custom_fields",
}
METRIC_PATHS = {
    "source_reach": "source.metrics.reach",
    "source_ave": "source.metrics.ave",
    "source_global_reach": "source.metrics.global_reach",
    "source_national_reach": "source.metrics.national_reach",
    "source_local_reach": "source.metrics.local_reach",
    "source_reach_desktop": "source.metrics.reach_desktop",
    "source_reach_mobile": "source.metrics.reach_mobile",
    "source_national_viewership": "source.metrics.national_viewership",
    "editorial_echo": "metrics.editorial_echo",
    "social_echo_total": "metrics.social_echo.total",
    "social_echo_x": "metrics.social_echo.x",
    "social_echo_facebook": "metrics.social_echo.facebook",
    "social_echo_reddit": "metrics.social_echo.reddit",
    "views": "metrics.views",
    "estimated_views": "metrics.estimated_views",
    "earned_media_value": "metrics.earned_media_value",
    "episode_reach": "metrics.episode_reach",
    "engagement_total": "metrics.engagement.total",
    "engagement_likes": "metrics.engagement.likes",
    "engagement_replies": "metrics.engagement.replies",
    "engagement_comments": "metrics.engagement.comments",
    "engagement_shares": "metrics.engagement.shares",
    "engagement_quotes": "metrics.engagement.quotes",
    "engagement_reposts": "metrics.engagement.reposts",
    "engagement_reactions": "metrics.engagement.reactions",
}


class MeltwaterSilverDryRunError(RuntimeError):
    pass


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Dry-run Meltwater raw JSON into Silver graph-layer counts.")
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    parser.add_argument("--package-name", default="latest", help="Package directory name, or latest by lexical order.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--sample-limit", type=int, default=5)
    return parser.parse_args(argv)


def select_package(source_root: Path, package_name: str) -> Path:
    packages = gate.discover_package_dirs(source_root)
    if package_name == "latest":
        return packages[-1]
    package_dir = source_root / package_name
    if package_dir not in packages:
        raise MeltwaterSilverDryRunError(f"package_not_found:{package_name}")
    return package_dir


def get_nested(payload: Any, dotted_path: str) -> Any:
    current = payload
    for part in dotted_path.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def value_present(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict)):
        return bool(value)
    return True


def load_records(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix in {".jsonl", ".ndjson"}:
        records: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                payload = json.loads(line)
                if isinstance(payload, dict):
                    records.append(payload)
        return records
    if suffix == ".json":
        payload = json.loads(path.read_text(encoding="utf-8"))
        records = gate.extract_record_list(payload)
        return [record for record in records if isinstance(record, dict)]
    raise MeltwaterSilverDryRunError(f"unsupported_raw_source_extension:{path}")


def resolve_raw_source(package_dir: Path, source: dict[str, Any]) -> Path:
    candidates = gate.raw_source_candidates(package_dir, source, [package_dir.parent, PROJECT_ROOT])
    resolved = next((candidate for candidate in candidates if candidate.exists()), None)
    if resolved is None:
        raise MeltwaterSilverDryRunError(f"raw_source_missing:{source.get('alias')}:{source.get('path')}")
    return resolved


def relation_counts(record: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for relation_type, path in RELATION_PATHS.items():
        value = get_nested(record, path)
        counts[relation_type] = len(value) if isinstance(value, list) else 0
    return counts


def metric_names(record: dict[str, Any]) -> list[str]:
    names: list[str] = []
    for metric_name, path in METRIC_PATHS.items():
        value = get_nested(record, path)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            names.append(metric_name)
    return names


def text_flags(record: dict[str, Any]) -> dict[str, bool | int]:
    title = get_nested(record, "content.title")
    body = get_nested(record, "content.body")
    opening = get_nested(record, "content.opening_text")
    hit_sentence = get_nested(record, "matched.hit_sentence")
    primary_values = [body, opening, title, hit_sentence]
    return {
        "title_present": value_present(title),
        "body_present": value_present(body),
        "opening_text_present": value_present(opening),
        "hit_sentence_present": value_present(hit_sentence),
        "voc_text_primary_present": any(value_present(value) for value in primary_values),
        "title_length": len(title) if isinstance(title, str) else 0,
        "body_length": len(body) if isinstance(body, str) else 0,
        "opening_text_length": len(opening) if isinstance(opening, str) else 0,
        "hit_sentence_length": len(hit_sentence) if isinstance(hit_sentence, str) else 0,
    }


def redacted_document_sample(record: dict[str, Any], category: str, alias: str) -> dict[str, Any]:
    relations = relation_counts(record)
    return {
        "doc_id": record.get("id"),
        "category": category,
        "source_alias": alias,
        "published_at": record.get("published_date"),
        "indexed_at": record.get("indexed_date"),
        "content_type": record.get("content_type"),
        "source_name": get_nested(record, "source.name"),
        "source_type": get_nested(record, "source.type"),
        "language_code": get_nested(record, "enrichments.language_code"),
        "sentiment": get_nested(record, "enrichments.sentiment"),
        "url_present": value_present(record.get("url")),
        "text_flags": text_flags(record),
        "relation_counts": relations,
        "metric_names": metric_names(record),
    }


def summarize(args: argparse.Namespace) -> dict[str, Any]:
    package_dir = select_package(args.source_root, args.package_name)
    inventory = gate.read_json(package_dir / "source_inventory.json")
    validation = gate.read_json(package_dir / "validation_manifest.json")
    sources = [source for source in inventory.get("sources", []) if isinstance(source, dict)]

    doc_ids: set[str] = set()
    duplicate_occurrences = 0
    occurrence_count = 0
    category_counts: Counter[str] = Counter()
    source_counts: dict[str, int] = {}
    relation_totals: Counter[str] = Counter()
    metric_totals: Counter[str] = Counter()
    text_quality_totals: Counter[str] = Counter()
    sample_documents: list[dict[str, Any]] = []

    for source in sources:
        alias = str(source.get("alias") or "")
        category = str(source.get("category") or "")
        records = load_records(resolve_raw_source(package_dir, source))
        source_counts[alias] = len(records)
        for record in records:
            occurrence_count += 1
            category_counts[category] += 1
            doc_id = str(record.get("id") or "")
            if doc_id in doc_ids:
                duplicate_occurrences += 1
            elif doc_id:
                doc_ids.add(doc_id)
                if len(sample_documents) < args.sample_limit:
                    sample_documents.append(redacted_document_sample(record, category, alias))
            for relation_type, count in relation_counts(record).items():
                relation_totals[relation_type] += count
            for metric_name in metric_names(record):
                metric_totals[metric_name] += 1
            flags = text_flags(record)
            for name, value in flags.items():
                if name.endswith("_present") and value:
                    text_quality_totals[name] += 1

    validation_summary = validation.get("summary") if isinstance(validation.get("summary"), dict) else {}
    unique_document_count = len(doc_ids)
    silver_counts = {
        "mw_source_export": len(sources),
        "mw_document": unique_document_count,
        "mw_occurrence": occurrence_count,
        "mw_content_text": unique_document_count,
        "mw_relation_item_candidate": sum(relation_totals.values()),
        "mw_metric_candidate": sum(metric_totals.values()),
    }
    manifest_alignment = {
        "occurrence_count_matches_manifest": occurrence_count == validation_summary.get("raw_document_occurrences"),
        "unique_document_count_matches_manifest": unique_document_count == validation_summary.get("unique_document_ids"),
        "source_count_matches_manifest": len(sources) == validation_summary.get("source_count"),
    }
    status = DRYRUN_PASS if all(manifest_alignment.values()) else DRYRUN_BLOCKED_SOURCE
    return {
        "dryrun_scope": DRYRUN_SCOPE,
        "dryrun_status": status,
        "source_policy": gate.SOURCE_POLICY,
        "source_root": str(args.source_root),
        "package_name": package_dir.name,
        "source_count": len(sources),
        "occurrence_count": occurrence_count,
        "unique_document_count": unique_document_count,
        "duplicate_occurrence_count": duplicate_occurrences,
        "silver_counts": silver_counts,
        "category_counts": dict(sorted(category_counts.items())),
        "source_counts": dict(sorted(source_counts.items())),
        "relation_totals": dict(sorted(relation_totals.items())),
        "metric_totals": dict(sorted(metric_totals.items())),
        "text_quality_totals": dict(sorted(text_quality_totals.items())),
        "manifest_expected": {
            "source_count": validation_summary.get("source_count"),
            "raw_document_occurrences": validation_summary.get("raw_document_occurrences"),
            "unique_document_ids": validation_summary.get("unique_document_ids"),
            "relation_total_rows": validation_summary.get("relation_total_rows"),
        },
        "manifest_alignment": manifest_alignment,
        "sample_documents_redacted": sample_documents,
        "raw_text_included": False,
        **BOUNDARY_STATUS,
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    summary = summarize(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> None:
    print(json.dumps(run(parse_args(argv)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
