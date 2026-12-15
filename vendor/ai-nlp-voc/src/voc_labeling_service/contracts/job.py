"""Job creation contracts independent of the HTTP framework."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, field_validator

from .common import StrictFrozenModel, normalize_sha256
from .input import validate_input_field_map
from .output import EvidenceMode


class InputFormat(StrEnum):
    CSV = "csv"
    XLSX = "xlsx"
    JSON = "json"
    JSONL = "jsonl"


class ServiceProfile(StrEnum):
    EVALUATION = "evaluation"
    PRODUCTION = "production"


class ReviewPolicy(StrEnum):
    STRICT = "strict"
    BALANCED = "balanced"


class InputReference(StrictFrozenModel):
    input_id: str = Field(min_length=1)
    format: InputFormat
    field_map: dict[str, str] = Field(min_length=1)

    @field_validator("field_map")
    @classmethod
    def _validate_field_map(cls, value: dict[str, str]) -> dict[str, str]:
        validate_input_field_map(value)
        return value


class JobOptions(StrictFrozenModel):
    profile: ServiceProfile = ServiceProfile.EVALUATION
    include_evidence: EvidenceMode = EvidenceMode.HASH
    review_policy: ReviewPolicy = ReviewPolicy.STRICT
    max_labels: int = Field(default=5, ge=1, le=5)


class LabelJobRequest(StrictFrozenModel):
    dictionary_release_id: str = Field(min_length=1)
    dictionary_manifest_sha256: str
    input_ref: InputReference
    options: JobOptions = Field(default_factory=JobOptions)

    @field_validator("dictionary_manifest_sha256", mode="before")
    @classmethod
    def _normalize_manifest_sha256(cls, value: str) -> str:
        return normalize_sha256(value)
