#!/usr/bin/env python3
"""Read-only source gate for Meltwater graph-storage intake packages.

This script validates package manifests, raw API JSON/JSONL source readability,
and exported workbook artifact readability before any Silver/Gold ETL is
allowed to run. It does not call providers, connect to a database, write staging
tables, or modify production state.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SOURCE_ROOT = PROJECT_ROOT / "system_data" / "voc_data" / "meltwater"
DEFAULT_OUTPUT = PROJECT_ROOT / "tmp" / "outputs" / "meltwater_graph_source_gate_20260620.json"

GATE_SCOPE = "meltwater_graph_source_gate_read_only_no_provider_no_staging_no_production"
SOURCE_POLICY = "raw_json_jsonl_primary_excel_review_artifact_only"
GATE_PASS = "meltwater_graph_source_gate_passed_raw_sources_readable"
GATE_BLOCKED_RAW_MISSING = "blocked_raw_source_missing"
GATE_BLOCKED_RAW_INVALID = "blocked_raw_source_invalid"
GATE_BLOCKED_ROW_LEVEL = "blocked_source_row_level_unreadable"
GATE_BLOCKED_MANIFEST = "blocked_invalid_meltwater_package_manifest"

REQUIRED_PACKAGE_FILES = {"source_inventory.json", "validation_manifest.json"}
REQUIRED_VALIDATION_SUMMARY_KEYS = {
    "raw_document_occurrences",
    "unique_document_ids",
    "relation_rows",
    "relation_total_rows",
    "risk_metrics",
}
BOUNDARY_STATUS = {
    "provider_call_status": "not_called",
    "database_connection_status": "not_connected",
    "staging_write_status": "none",
    "production_side_effect": "none",
}
RAW_SCHEMA_COVERAGE_PATHS = {
    "id": ["id", "document_id", "documentId", "doc_id"],
    "published_at": ["published_at", "publishedAt", "published_date", "date", "created_at"],
    "url": ["url", "document.url", "content.url"],
    "content_text": [
        "content.title",
        "content.body",
        "content.opening_text",
        "matched.hit_sentence",
        "title",
        "body",
        "text",
    ],
    "source": ["source.name", "source_name", "sourceName", "source.type", "source.domain"],
    "metrics": [
        "metrics.engagement.total",
        "metrics.views",
        "metrics.estimated_views",
        "metrics.earned_media_value",
        "source.metrics.reach",
    ],
    "relations": [
        "content.hashtags",
        "content.mentions",
        "content.emojis",
        "enrichments.keyphrases",
        "enrichments.named_entities",
        "matched.inputs",
        "matched.keywords",
    ],
}


@dataclass(frozen=True)
class PackageFileCheck:
    file_name: str
    exists: bool
    manifest_bytes: int | None
    actual_bytes: int | None
    manifest_sha256: str
    actual_sha256: str
    size_matches_manifest: bool | None
    sha256_matches_manifest: bool | None
    xlsx_ooxml_readable: bool | None
    blocking_issues: list[str]

    def as_dict(self) -> dict[str, Any]:
        return {
            "file_name": self.file_name,
            "exists": self.exists,
            "manifest_bytes": self.manifest_bytes,
            "actual_bytes": self.actual_bytes,
            "manifest_sha256": self.manifest_sha256,
            "actual_sha256": self.actual_sha256,
            "size_matches_manifest": self.size_matches_manifest,
            "sha256_matches_manifest": self.sha256_matches_manifest,
            "xlsx_ooxml_readable": self.xlsx_ooxml_readable,
            "blocking_issues": self.blocking_issues,
        }


@dataclass(frozen=True)
class RawSourceCheck:
    alias: str
    category: str
    declared_path: str
    declared_absolute_path: str
    resolved_path: str
    candidate_paths: list[str]
    exists: bool
    declared_bytes: int | None
    actual_bytes: int | None
    manifest_sha256: str
    actual_sha256: str
    size_matches_manifest: bool | None
    sha256_matches_manifest: bool | None
    parse_status: str
    record_count: int | None
    declared_document_count: int | None
    document_count_matches_manifest: bool | None
    sample_record_count: int
    schema_coverage: dict[str, int]
    blocking_issues: list[str]

    def as_dict(self) -> dict[str, Any]:
        return {
            "alias": self.alias,
            "category": self.category,
            "declared_path": self.declared_path,
            "declared_absolute_path": self.declared_absolute_path,
            "resolved_path": self.resolved_path,
            "candidate_paths": self.candidate_paths,
            "exists": self.exists,
            "declared_bytes": self.declared_bytes,
            "actual_bytes": self.actual_bytes,
            "manifest_sha256": self.manifest_sha256,
            "actual_sha256": self.actual_sha256,
            "size_matches_manifest": self.size_matches_manifest,
            "sha256_matches_manifest": self.sha256_matches_manifest,
            "parse_status": self.parse_status,
            "record_count": self.record_count,
            "declared_document_count": self.declared_document_count,
            "document_count_matches_manifest": self.document_count_matches_manifest,
            "sample_record_count": self.sample_record_count,
            "schema_coverage": self.schema_coverage,
            "blocking_issues": self.blocking_issues,
        }


class MeltwaterGraphSourceGateFailure(RuntimeError):
    pass


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Validate Meltwater graph-storage source packages in read-only mode. "
            "Manifest PASS is not treated as proof that row-level workbook files are readable."
        )
    )
    parser.add_argument("--source-root", type=Path, default=DEFAULT_SOURCE_ROOT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--hash-files",
        action="store_true",
        help="Compute sha256 for package workbooks. This is slower for large packages.",
    )
    parser.add_argument(
        "--raw-root",
        type=Path,
        action="append",
        default=[],
        help=(
            "Additional local root to resolve source_inventory raw JSON/JSONL paths. "
            "Can be provided more than once."
        ),
    )
    parser.add_argument(
        "--sample-records",
        type=int,
        default=50,
        help="Maximum raw records to sample for schema coverage checks.",
    )
    return parser.parse_args(argv)


def read_json(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise MeltwaterGraphSourceGateFailure(f"missing_file:{path}") from exc
    except json.JSONDecodeError as exc:
        raise MeltwaterGraphSourceGateFailure(f"invalid_json:{path}:{exc}") from exc
    if not isinstance(payload, dict):
        raise MeltwaterGraphSourceGateFailure(f"json_payload_not_object:{path}")
    return payload


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_ooxml_workbook(path: Path) -> bool:
    if not path.exists() or path.suffix.lower() != ".xlsx":
        return False
    if not zipfile.is_zipfile(path):
        return False
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
    except zipfile.BadZipFile:
        return False
    return "[Content_Types].xml" in names and any(name.startswith("xl/worksheets/") for name in names)


def unique_paths(paths: list[Path]) -> list[Path]:
    seen: set[str] = set()
    unique: list[Path] = []
    for path in paths:
        key = str(path)
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def get_nested_value(payload: Any, dotted_path: str) -> Any:
    current = payload
    for part in dotted_path.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def has_meaningful_value(payload: dict[str, Any], paths: list[str]) -> bool:
    for path in paths:
        value = get_nested_value(payload, path)
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        if isinstance(value, list) and not value:
            continue
        if isinstance(value, dict) and not value:
            continue
        return True
    return False


def extract_record_list(payload: Any) -> list[Any]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for path in ("documents", "data", "results", "items", "mentions", "export.documents"):
            value = get_nested_value(payload, path)
            if isinstance(value, list):
                return value
        return [payload]
    return []


def load_raw_records(path: Path, sample_records: int) -> tuple[int, list[dict[str, Any]]]:
    suffix = path.suffix.lower()
    if suffix in {".jsonl", ".ndjson"}:
        total = 0
        sample: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                payload = json.loads(line)
                total += 1
                if isinstance(payload, dict) and len(sample) < sample_records:
                    sample.append(payload)
        return total, sample
    if suffix == ".json":
        with path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
        records = extract_record_list(payload)
        sample = [record for record in records[:sample_records] if isinstance(record, dict)]
        return len(records), sample
    raise MeltwaterGraphSourceGateFailure(f"unsupported_raw_source_extension:{path}")


def schema_coverage(sample: list[dict[str, Any]]) -> dict[str, int]:
    return {
        family: sum(1 for record in sample if has_meaningful_value(record, paths))
        for family, paths in RAW_SCHEMA_COVERAGE_PATHS.items()
    }


def raw_source_candidates(package_dir: Path, source: dict[str, Any], raw_roots: list[Path]) -> list[Path]:
    candidates: list[Path] = []
    declared_absolute = source.get("absolute_path")
    if isinstance(declared_absolute, str) and declared_absolute:
        candidates.append(Path(declared_absolute))
    declared_path = source.get("path")
    if isinstance(declared_path, str) and declared_path:
        path = Path(declared_path)
        path_variants = [path]
        path_parts = path.parts
        if len(path_parts) >= 2 and path_parts[0] == "data" and path_parts[1] == "exports":
            path_variants.append(Path(*path_parts[1:]))
        if path.is_absolute():
            candidates.append(path)
        else:
            for variant in path_variants:
                candidates.extend([package_dir / variant, package_dir.parent / variant])
                candidates.extend(root / variant for root in raw_roots)
    return unique_paths(candidates)


def discover_package_dirs(source_root: Path) -> list[Path]:
    if not source_root.exists():
        raise MeltwaterGraphSourceGateFailure(f"missing_source_root:{source_root}")
    packages = [
        path
        for path in sorted(source_root.iterdir())
        if path.is_dir() and REQUIRED_PACKAGE_FILES.issubset({child.name for child in path.iterdir() if child.is_file()})
    ]
    if not packages:
        raise MeltwaterGraphSourceGateFailure(f"no_meltwater_package_dirs:{source_root}")
    return packages


def validate_manifest_shape(package_dir: Path, source_inventory: dict[str, Any], validation: dict[str, Any]) -> list[str]:
    issues: list[str] = []
    if validation.get("status") != "PASS":
        issues.append(f"validation_manifest_status_not_pass:{package_dir.name}:{validation.get('status')}")
    summary = validation.get("summary")
    if not isinstance(summary, dict):
        issues.append(f"validation_manifest_missing_summary:{package_dir.name}")
        return issues
    missing_summary_keys = sorted(REQUIRED_VALIDATION_SUMMARY_KEYS - set(summary))
    if missing_summary_keys:
        issues.append(f"validation_manifest_missing_summary_keys:{package_dir.name}:{'|'.join(missing_summary_keys)}")
    risk_metrics = summary.get("risk_metrics")
    if not isinstance(risk_metrics, dict):
        issues.append(f"validation_manifest_missing_risk_metrics:{package_dir.name}")
    elif risk_metrics.get("documents_without_id") not in (0, None):
        issues.append(f"documents_without_id_nonzero:{package_dir.name}:{risk_metrics.get('documents_without_id')}")
    workbooks = validation.get("workbooks")
    if not isinstance(workbooks, dict) or not workbooks:
        issues.append(f"validation_manifest_missing_workbooks:{package_dir.name}")
    sources = source_inventory.get("sources")
    if not isinstance(sources, list) or not sources:
        issues.append(f"source_inventory_missing_sources:{package_dir.name}")
    inventory_source_count = source_inventory.get("source_count")
    if isinstance(sources, list) and inventory_source_count != len(sources):
        issues.append(f"source_inventory_source_count_mismatch:{package_dir.name}:{inventory_source_count}!={len(sources)}")
    if source_inventory.get("document_count") != summary.get("raw_document_occurrences"):
        issues.append(
            "source_inventory_document_count_mismatch:"
            f"{package_dir.name}:{source_inventory.get('document_count')}!={summary.get('raw_document_occurrences')}"
        )
    return issues


def check_raw_source_file(
    package_dir: Path,
    source: dict[str, Any],
    raw_roots: list[Path],
    hash_files: bool,
    sample_records: int,
) -> RawSourceCheck:
    alias = str(source.get("alias") or "")
    category = str(source.get("category") or "")
    declared_path = str(source.get("path") or "")
    declared_absolute = str(source.get("absolute_path") or "")
    declared_bytes = source.get("bytes")
    declared_document_count = source.get("document_count")
    manifest_sha = str(source.get("sha256") or "")
    candidates = raw_source_candidates(package_dir, source, raw_roots)
    resolved = next((candidate for candidate in candidates if candidate.exists()), candidates[0] if candidates else Path(declared_path or ""))
    exists = bool(candidates) and resolved.exists()
    issues: list[str] = []
    actual_bytes = resolved.stat().st_size if exists else None
    actual_sha = file_sha256(resolved) if exists and hash_files else ""
    size_matches = None
    sha_matches = None
    parse_status = "not_checked_missing_file"
    record_count: int | None = None
    doc_count_matches = None
    coverage: dict[str, int] = {family: 0 for family in RAW_SCHEMA_COVERAGE_PATHS}
    sample_count = 0

    if not candidates or not declared_path:
        issues.append(f"raw_source_path_missing:{package_dir.name}:{alias}")
    if not exists:
        issues.append(f"raw_source_file_missing:{package_dir.name}:{alias}:{declared_path}")
    if exists and isinstance(declared_bytes, int):
        size_matches = actual_bytes == declared_bytes
        if not size_matches:
            issues.append(f"raw_source_size_mismatch:{package_dir.name}:{alias}:{declared_path}")
    if exists and hash_files and manifest_sha:
        sha_matches = actual_sha == manifest_sha
        if not sha_matches:
            issues.append(f"raw_source_sha256_mismatch:{package_dir.name}:{alias}:{declared_path}")
    if exists:
        try:
            record_count, sample = load_raw_records(resolved, sample_records=sample_records)
            sample_count = len(sample)
            coverage = schema_coverage(sample)
            parse_status = "parsed"
            if record_count == 0:
                issues.append(f"raw_source_no_records:{package_dir.name}:{alias}:{declared_path}")
            if isinstance(declared_document_count, int):
                doc_count_matches = record_count == declared_document_count
                if not doc_count_matches:
                    issues.append(
                        f"raw_source_document_count_mismatch:{package_dir.name}:{alias}:"
                        f"{record_count}!={declared_document_count}"
                    )
            if coverage.get("id", 0) == 0:
                issues.append(f"raw_source_missing_id_coverage:{package_dir.name}:{alias}:{declared_path}")
        except Exception as exc:
            parse_status = f"parse_error:{type(exc).__name__}"
            issues.append(f"raw_source_parse_error:{package_dir.name}:{alias}:{declared_path}:{type(exc).__name__}")

    return RawSourceCheck(
        alias=alias,
        category=category,
        declared_path=declared_path,
        declared_absolute_path=declared_absolute,
        resolved_path=str(resolved),
        candidate_paths=[str(candidate) for candidate in candidates],
        exists=exists,
        declared_bytes=declared_bytes if isinstance(declared_bytes, int) else None,
        actual_bytes=actual_bytes,
        manifest_sha256=manifest_sha,
        actual_sha256=actual_sha,
        size_matches_manifest=size_matches,
        sha256_matches_manifest=sha_matches,
        parse_status=parse_status,
        record_count=record_count,
        declared_document_count=declared_document_count if isinstance(declared_document_count, int) else None,
        document_count_matches_manifest=doc_count_matches,
        sample_record_count=sample_count,
        schema_coverage=coverage,
        blocking_issues=issues,
    )


def check_workbook_file(
    package_dir: Path,
    file_name: str,
    workbook_manifest: dict[str, Any],
    hash_files: bool,
) -> PackageFileCheck:
    path = package_dir / file_name
    issues: list[str] = []
    exists = path.exists()
    manifest_bytes = workbook_manifest.get("bytes")
    manifest_sha = str(workbook_manifest.get("sha256") or "")
    actual_bytes = path.stat().st_size if exists else None
    actual_sha = file_sha256(path) if exists and hash_files else ""
    size_matches = None
    sha_matches = None
    if not exists:
        issues.append(f"missing_workbook_file:{package_dir.name}/{file_name}")
    if exists and isinstance(manifest_bytes, int):
        size_matches = actual_bytes == manifest_bytes
        if not size_matches:
            issues.append(f"workbook_size_mismatch:{package_dir.name}/{file_name}")
    if exists and hash_files and manifest_sha:
        sha_matches = actual_sha == manifest_sha
        if not sha_matches:
            issues.append(f"workbook_sha256_mismatch:{package_dir.name}/{file_name}")
    readable = is_ooxml_workbook(path) if exists and path.suffix.lower() == ".xlsx" else None
    if exists and path.suffix.lower() == ".xlsx" and not readable:
        issues.append(f"workbook_not_readable_ooxml:{package_dir.name}/{file_name}")
    return PackageFileCheck(
        file_name=file_name,
        exists=exists,
        manifest_bytes=manifest_bytes if isinstance(manifest_bytes, int) else None,
        actual_bytes=actual_bytes,
        manifest_sha256=manifest_sha,
        actual_sha256=actual_sha,
        size_matches_manifest=size_matches,
        sha256_matches_manifest=sha_matches,
        xlsx_ooxml_readable=readable,
        blocking_issues=issues,
    )


def validate_package(
    package_dir: Path,
    raw_roots: list[Path],
    hash_files: bool = False,
    sample_records: int = 50,
) -> dict[str, Any]:
    source_inventory = read_json(package_dir / "source_inventory.json")
    validation = read_json(package_dir / "validation_manifest.json")
    manifest_issues = validate_manifest_shape(package_dir, source_inventory, validation)
    sources = source_inventory.get("sources") if isinstance(source_inventory.get("sources"), list) else []
    raw_source_checks = [
        check_raw_source_file(package_dir, source, raw_roots, hash_files, sample_records)
        for source in sources
        if isinstance(source, dict)
    ]
    workbooks = validation.get("workbooks") if isinstance(validation.get("workbooks"), dict) else {}
    workbook_checks = [
        check_workbook_file(package_dir, file_name, workbook_manifest, hash_files)
        for file_name, workbook_manifest in sorted(workbooks.items())
        if isinstance(workbook_manifest, dict)
    ]
    raw_source_issues = [issue for check in raw_source_checks for issue in check.blocking_issues]
    workbook_issues = [issue for check in workbook_checks for issue in check.blocking_issues]
    blocking_issues = list(manifest_issues) + raw_source_issues
    raw_sources_readable = bool(raw_source_checks) and all(not check.blocking_issues for check in raw_source_checks)
    legacy_workbooks_readable = bool(workbook_checks) and all(check.xlsx_ooxml_readable is True for check in workbook_checks)
    summary = validation.get("summary") if isinstance(validation.get("summary"), dict) else {}
    return {
        "package_dir": str(package_dir),
        "package_name": package_dir.name,
        "validation_manifest_status": validation.get("status"),
        "source_count": summary.get("source_count"),
        "raw_document_occurrences": summary.get("raw_document_occurrences"),
        "unique_document_ids": summary.get("unique_document_ids"),
        "relation_total_rows": summary.get("relation_total_rows"),
        "known_gap_count": len(source_inventory.get("known_gaps") or []),
        "manifest_shape_issue_count": len(manifest_issues),
        "raw_source_count": len(raw_source_checks),
        "raw_sources_readable": raw_sources_readable,
        "raw_source_checks": [check.as_dict() for check in raw_source_checks],
        "raw_source_issue_count": len(raw_source_issues),
        "raw_source_issues": raw_source_issues,
        "legacy_workbook_readable": legacy_workbooks_readable,
        "row_level_workbook_readable": legacy_workbooks_readable,
        "workbook_checks": [check.as_dict() for check in workbook_checks],
        "workbook_issue_count": len(workbook_issues),
        "workbook_issues": workbook_issues,
        "blocking_issues": blocking_issues,
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    raw_roots = unique_paths([args.source_root, PROJECT_ROOT, *args.raw_root])
    packages = [
        validate_package(
            package_dir,
            raw_roots=raw_roots,
            hash_files=args.hash_files,
            sample_records=args.sample_records,
        )
        for package_dir in discover_package_dirs(args.source_root)
    ]
    blocking_issues = [issue for package in packages for issue in package["blocking_issues"]]
    workbook_issues = [issue for package in packages for issue in package["workbook_issues"]]
    if blocking_issues:
        if any(issue.startswith("validation_") or issue.startswith("source_inventory_") for issue in blocking_issues):
            gate = GATE_BLOCKED_MANIFEST
        elif any(issue.startswith("raw_source_file_missing:") or issue.startswith("raw_source_path_missing:") for issue in blocking_issues):
            gate = GATE_BLOCKED_RAW_MISSING
        elif any(issue.startswith("raw_source_") for issue in blocking_issues):
            gate = GATE_BLOCKED_RAW_INVALID
        else:
            gate = GATE_BLOCKED_ROW_LEVEL
    else:
        gate = GATE_PASS
    summary = {
        "gate_scope": GATE_SCOPE,
        "source_policy": SOURCE_POLICY,
        "meltwater_graph_source_gate": gate,
        "source_root": str(args.source_root),
        "raw_roots": [str(path) for path in raw_roots],
        "package_count": len(packages),
        "packages": packages,
        "blocking_issue_count": len(blocking_issues),
        "blocking_issues": blocking_issues,
        "workbook_issue_count": len(workbook_issues),
        "workbook_issues": workbook_issues,
        **BOUNDARY_STATUS,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> None:
    summary = run(parse_args(argv))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
