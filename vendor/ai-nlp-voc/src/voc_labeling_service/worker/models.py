"""Immutable worker-side contracts without raw provider responses."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from ..contracts.common import StrictFrozenModel
from ..contracts.output import LabelResult


class CandidateLabel(StrictFrozenModel):
    tag_id: str = Field(min_length=1)
    canonical_tag_id: str = Field(min_length=1)
    display_name: str = Field(min_length=1)
    short_definition: str = Field(min_length=1)
    matched_keywords: tuple[str, ...] = ()


class ProviderUsage(StrictFrozenModel):
    provider_calls: int = Field(default=0, ge=0)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    cache_hit_tokens: int = Field(default=0, ge=0)


class ProviderCallStatus(StrEnum):
    NOT_CALLED = "not_called"
    CALLED = "called"
    ERROR = "error"


class WorkerExecutionStatus(StrEnum):
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class WorkerPolicy(StrictFrozenModel):
    candidate_limit: int = Field(default=16, ge=1, le=50)
    confidence_floor: float = Field(default=0.9, ge=0, le=1)
    max_labels: int = Field(default=5, ge=1, le=5)
    max_provider_attempts: int = Field(default=3, ge=1, le=5)
    unscoped_general_only: bool = False
    enable_curated_customer_aliases: bool = False
    deprioritize_tag_id_prefixes: tuple[str, ...] = ("L0-BRD-",)


class RowExecutionResult(StrictFrozenModel):
    result: LabelResult
    provider_call_status: ProviderCallStatus
    provider_attempts: int = Field(ge=0)
    usage: ProviderUsage = Field(default_factory=ProviderUsage)
    error_code: str | None = None


class JobExecutionSummary(StrictFrozenModel):
    job_id: str = Field(min_length=1)
    tenant_id: str = Field(min_length=1)
    status: WorkerExecutionStatus
    total_rows: int = Field(ge=0)
    processed_rows: int = Field(ge=0)
    completed_rows: int = Field(ge=0)
    needs_review_rows: int = Field(ge=0)
    failed_rows: int = Field(ge=0)
    provider_calls: int = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    resumed_from_checkpoint: bool
    results: tuple[RowExecutionResult, ...]
