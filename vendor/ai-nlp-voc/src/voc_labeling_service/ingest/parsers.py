"""Bounded parsers for supported third-party VOC file formats."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from dataclasses import dataclass
from typing import Any, Iterable

from ..contracts.job import InputFormat
from .errors import InputLimitExceeded, InputParseError
from .pii_policy import escape_csv_formula


@dataclass(frozen=True, slots=True)
class ParseLimits:
    max_rows: int = 100_000
    max_cell_chars: int = 100_000
    max_uncompressed_bytes: int = 100 * 1024 * 1024
    max_archive_entries: int = 2_000
    max_compression_ratio: float = 200.0

    def __post_init__(self) -> None:
        for name in (
            "max_rows",
            "max_cell_chars",
            "max_uncompressed_bytes",
            "max_archive_entries",
        ):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")
        if self.max_compression_ratio <= 0:
            raise ValueError("max_compression_ratio must be positive")


def parse_source_rows(
    data: bytes,
    input_format: str | InputFormat,
    *,
    limits: ParseLimits | None = None,
) -> list[dict[str, Any]]:
    """Parse an in-memory object after enforcing format-specific limits."""

    if not isinstance(data, bytes):
        raise TypeError("data must be bytes")
    active_limits = limits or ParseLimits()
    try:
        format_value = InputFormat(input_format)
    except ValueError as exc:
        raise InputParseError("unsupported input format") from exc

    try:
        if format_value is InputFormat.CSV:
            rows = _parse_csv(data)
        elif format_value is InputFormat.JSON:
            rows = _parse_json(data)
        elif format_value is InputFormat.JSONL:
            rows = _parse_jsonl(data)
        else:
            rows = _parse_xlsx(data, active_limits)
    except InputLimitExceeded:
        raise
    except (UnicodeDecodeError, csv.Error, json.JSONDecodeError, zipfile.BadZipFile) as exc:
        raise InputParseError("input payload is malformed") from exc

    return _validate_rows(rows, active_limits)


def _parse_csv(data: bytes) -> list[dict[str, Any]]:
    text = data.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if not reader.fieldnames or any(not name for name in reader.fieldnames):
        raise InputParseError("CSV header is required")
    if len(reader.fieldnames) != len(set(reader.fieldnames)):
        raise InputParseError("CSV header contains duplicate fields")
    return [dict(row) for row in reader]


def _parse_json(data: bytes) -> list[dict[str, Any]]:
    payload = json.loads(data.decode("utf-8-sig"))
    if not isinstance(payload, list):
        raise InputParseError("JSON input must be an array of objects")
    return _require_object_rows(payload)


def _parse_jsonl(data: bytes) -> list[dict[str, Any]]:
    rows: list[Any] = []
    for line in data.decode("utf-8-sig").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return _require_object_rows(rows)


def _parse_xlsx(data: bytes, limits: ParseLimits) -> list[dict[str, Any]]:
    # Keep the CSV/JSON service startup path independent from the optional
    # XLSX reader. The worker/API runtime may legitimately accept only CSV in
    # a constrained deployment, while XLSX callers still receive the same
    # dependency error at the format boundary instead of during module import.
    from openpyxl import load_workbook

    _validate_xlsx_archive(data, limits)
    workbook = load_workbook(
        io.BytesIO(data),
        read_only=True,
        data_only=False,
        keep_links=False,
    )
    try:
        if not workbook.worksheets:
            raise InputParseError("XLSX workbook has no worksheets")
        values = workbook.worksheets[0].iter_rows(values_only=True)
        header_values = next(values, None)
        if header_values is None:
            raise InputParseError("XLSX header is required")
        headers = [str(value).strip() if value is not None else "" for value in header_values]
        if any(not header for header in headers):
            raise InputParseError("XLSX header contains blank fields")
        if len(headers) != len(set(headers)):
            raise InputParseError("XLSX header contains duplicate fields")

        rows: list[dict[str, Any]] = []
        for values_row in values:
            if len(rows) >= limits.max_rows:
                raise InputLimitExceeded("row limit exceeded")
            rows.append(
                {
                    header: escape_csv_formula(value)
                    for header, value in zip(headers, values_row, strict=False)
                }
            )
        return rows
    finally:
        workbook.close()


def _validate_xlsx_archive(data: bytes, limits: ParseLimits) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = archive.infolist()
        if len(members) > limits.max_archive_entries:
            raise InputLimitExceeded("archive entry limit exceeded")
        total_uncompressed = sum(member.file_size for member in members)
        if total_uncompressed > limits.max_uncompressed_bytes:
            raise InputLimitExceeded("uncompressed archive size limit exceeded")
        for member in members:
            if member.file_size == 0:
                continue
            ratio = member.file_size / max(member.compress_size, 1)
            if ratio > limits.max_compression_ratio:
                raise InputLimitExceeded("archive compression ratio limit exceeded")


def _require_object_rows(rows: Iterable[Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            raise InputParseError("every source row must be an object")
        result.append(row)
    return result


def _validate_rows(
    rows: list[dict[str, Any]],
    limits: ParseLimits,
) -> list[dict[str, Any]]:
    if len(rows) > limits.max_rows:
        raise InputLimitExceeded("row limit exceeded")
    for row in rows:
        for value in row.values():
            if isinstance(value, str) and len(value) > limits.max_cell_chars:
                raise InputLimitExceeded("cell character limit exceeded")
    return rows
