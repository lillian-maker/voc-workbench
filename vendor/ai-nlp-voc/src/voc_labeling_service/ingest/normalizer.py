"""Canonical row normalization with row-local, payload-free errors."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from ..contracts.input import CanonicalInputBatch, CanonicalInputRow


class InputNormalizationError(ValueError):
    def __init__(self, message: str, *, code: str, row_number: int) -> None:
        super().__init__(message)
        self.code = code
        self.row_number = row_number


def normalize_rows(
    source_rows: Sequence[Mapping[str, Any]],
    *,
    field_map: Mapping[str, str],
    tenant_id: str,
    input_sha256: str,
    id_secret: bytes,
    allowed_actual_platforms: frozenset[str],
) -> CanonicalInputBatch:
    """Normalize rows and reject ambiguity instead of silently dropping data."""

    normalized_rows: list[CanonicalInputRow] = []
    seen_client_row_ids: set[str] = set()
    platform_source_field = field_map.get("actual_platform")

    for row_number, source_row in enumerate(source_rows, start=1):
        if platform_source_field is not None:
            platform_value = source_row.get(platform_source_field)
            normalized_platform = (
                str(platform_value).strip() if platform_value is not None else None
            )
            if (
                normalized_platform
                and normalized_platform not in allowed_actual_platforms
            ):
                raise InputNormalizationError(
                    f"unknown actual_platform at row {row_number}",
                    code="unknown_platform",
                    row_number=row_number,
                )
        try:
            row = CanonicalInputRow.from_mapping(
                source_row,
                field_map=field_map,
                tenant_id=tenant_id,
                input_sha256=input_sha256,
                id_secret=id_secret,
            )
        except ValidationError as exc:
            fields = sorted({str(error["loc"][0]) for error in exc.errors()})
            field_summary = ", ".join(fields) or "unknown"
            raise InputNormalizationError(
                f"invalid row {row_number}; fields: {field_summary}",
                code="invalid_row",
                row_number=row_number,
            ) from exc
        except (TypeError, ValueError) as exc:
            raise InputNormalizationError(
                f"invalid row {row_number}",
                code="invalid_row",
                row_number=row_number,
            ) from exc

        if row.client_row_id in seen_client_row_ids:
            raise InputNormalizationError(
                f"duplicate client_row_id at row {row_number}",
                code="duplicate_client_row_id",
                row_number=row_number,
            )
        seen_client_row_ids.add(row.client_row_id)
        normalized_rows.append(row)

    return CanonicalInputBatch(rows=tuple(normalized_rows))
