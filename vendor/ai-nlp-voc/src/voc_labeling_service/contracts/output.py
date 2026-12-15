"""Sanitized row-level labeling result contracts."""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import Field, field_validator, model_validator

from .common import StrictFrozenModel, normalize_sha256


class EvidenceMode(StrEnum):
    HASH = "hash"
    OFFSET = "offset"
    REDACTED = "redacted"


class EvidenceReference(StrictFrozenModel):
    mode: EvidenceMode = EvidenceMode.HASH
    sha256: str | None = None
    start: int | None = Field(default=None, ge=0)
    end: int | None = Field(default=None, ge=0)
    length: int | None = Field(default=None, ge=0)

    @field_validator("sha256", mode="before")
    @classmethod
    def _normalize_evidence_sha256(cls, value: str | None) -> str | None:
        return None if value is None else normalize_sha256(value)

    @model_validator(mode="after")
    def _validate_mode_fields(self) -> "EvidenceReference":
        if self.mode is EvidenceMode.HASH and self.sha256 is None:
            raise ValueError("hash evidence requires sha256")
        if self.mode is EvidenceMode.OFFSET:
            if self.start is None or self.end is None or self.end < self.start:
                raise ValueError("offset evidence requires a valid start and end")
        return self


class Label(StrictFrozenModel):
    tag_id: str = Field(min_length=1)
    canonical_tag_id: str | None = None
    display_name: str | None = None
    confidence: float = Field(ge=0, le=1)
    evidence: EvidenceReference | None = None
    reason_code: str | None = None


class LabelResultStatus(StrEnum):
    COMPLETED = "completed"
    NEEDS_REVIEW = "needs_review"
    BLOCKED = "blocked"
    FAILED = "failed"


class LabelResult(StrictFrozenModel):
    client_row_id: str = Field(min_length=1)
    service_row_id: str = Field(min_length=1)
    status: LabelResultStatus
    labels: tuple[Label, ...] = Field(default=(), max_length=5)
    semantic_summary: dict[str, Any] = Field(default_factory=dict)
    needs_manual_review: bool
    quality_flags: tuple[str, ...] = ()
