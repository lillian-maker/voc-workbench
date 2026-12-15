"""Canonical third-party VOC input contracts."""

from __future__ import annotations

import hashlib
import hmac
from datetime import datetime
from typing import Any, Mapping, Sequence

from pydantic import Field, field_validator

from .common import StrictFrozenModel, normalize_sha256


MAPPABLE_INPUT_FIELDS = frozenset(
    {
        "client_row_id",
        "text",
        "source_name",
        "source_type",
        "actual_platform",
        "language",
        "rating",
        "review_date",
        "category",
        "product_line",
        "spu_id",
        "source_record_id",
    }
)
REQUIRED_INPUT_FIELDS = frozenset({"client_row_id", "text"})


def validate_input_field_map(field_map: Mapping[str, str]) -> None:
    """Reject unsupported, incomplete or blank canonical field mappings."""

    unknown_fields = set(field_map) - MAPPABLE_INPUT_FIELDS
    if unknown_fields:
        unknown = ", ".join(sorted(unknown_fields))
        raise ValueError(f"unsupported canonical fields: {unknown}")
    missing_required = REQUIRED_INPUT_FIELDS - set(field_map)
    if missing_required:
        missing = ", ".join(sorted(missing_required))
        raise ValueError(f"missing required field mappings: {missing}")
    blank_sources = sorted(
        canonical_name
        for canonical_name, source_name in field_map.items()
        if not source_name.strip()
    )
    if blank_sources:
        blank = ", ".join(blank_sources)
        raise ValueError(f"blank source field mappings: {blank}")


def derive_service_row_id(
    *,
    tenant_id: str,
    input_sha256: str,
    client_row_id: str,
    secret: bytes,
) -> str:
    """Derive a stable row identifier without exposing source-system keys."""

    tenant = tenant_id.strip()
    client_id = client_row_id.strip()
    digest = normalize_sha256(input_sha256)
    if not tenant:
        raise ValueError("tenant_id must not be blank")
    if not client_id:
        raise ValueError("client_row_id must not be blank")
    if not isinstance(secret, bytes) or not secret:
        raise ValueError("service row id secret must be non-empty bytes")

    message = "\x1f".join((tenant, digest, client_id)).encode("utf-8")
    row_digest = hmac.new(secret, message, hashlib.sha256).hexdigest()
    return f"svc_{row_digest}"


class CanonicalInputRow(StrictFrozenModel):
    """Normalized VOC row at the external service boundary."""

    tenant_id: str = Field(min_length=1)
    input_sha256: str
    client_row_id: str = Field(min_length=1)
    service_row_id: str = Field(pattern=r"^svc_[0-9a-f]{64}$")
    text: str = Field(min_length=1, repr=False)
    source_name: str | None = None
    source_type: str | None = None
    actual_platform: str | None = None
    language: str | None = None
    rating: float | None = None
    review_date: datetime | None = None
    category: str | None = None
    product_line: str | None = None
    spu_id: str | None = None
    source_record_id: str | None = None

    @field_validator("input_sha256", mode="before")
    @classmethod
    def _normalize_input_sha256(cls, value: str) -> str:
        return normalize_sha256(value)

    @classmethod
    def from_mapping(
        cls,
        mapping: Mapping[str, Any],
        *,
        field_map: Mapping[str, str],
        tenant_id: str,
        input_sha256: str,
        id_secret: bytes,
    ) -> "CanonicalInputRow":
        """Map one source record into the canonical contract."""

        validate_input_field_map(field_map)

        values = {
            canonical_name: mapping.get(source_name)
            for canonical_name, source_name in field_map.items()
        }
        client_row_id = str(values.get("client_row_id") or "").strip()
        normalized_sha256 = normalize_sha256(input_sha256)
        values.update(
            {
                "tenant_id": tenant_id,
                "input_sha256": normalized_sha256,
                "service_row_id": derive_service_row_id(
                    tenant_id=tenant_id,
                    input_sha256=normalized_sha256,
                    client_row_id=client_row_id,
                    secret=id_secret,
                ),
            }
        )
        return cls.model_validate(values)


class CanonicalInputBatch(StrictFrozenModel):
    """Immutable batch with duplicate client-row protection."""

    rows: tuple[CanonicalInputRow, ...]

    @classmethod
    def from_mappings(
        cls,
        mappings: Sequence[Mapping[str, Any]],
        *,
        field_map: Mapping[str, str],
        tenant_id: str,
        input_sha256: str,
        id_secret: bytes,
    ) -> "CanonicalInputBatch":
        rows = tuple(
            CanonicalInputRow.from_mapping(
                mapping,
                field_map=field_map,
                tenant_id=tenant_id,
                input_sha256=input_sha256,
                id_secret=id_secret,
            )
            for mapping in mappings
        )
        seen: set[str] = set()
        duplicate_ids: set[str] = set()
        for row in rows:
            if row.client_row_id in seen:
                duplicate_ids.add(row.client_row_id)
            seen.add(row.client_row_id)
        if duplicate_ids:
            duplicates = ", ".join(sorted(duplicate_ids))
            raise ValueError(f"duplicate client_row_id: {duplicates}")
        return cls(rows=rows)
