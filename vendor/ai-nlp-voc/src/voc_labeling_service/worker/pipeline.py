"""Sequential provider-neutral worker with deterministic checkpoint resume."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime

from ..contracts.dictionary import (
    DictionaryRelease,
    DictionaryReleaseStatus,
)
from ..contracts.input import CanonicalInputRow
from ..contracts.output import LabelResult, LabelResultStatus
from ..jobs.models import JobStatus, LabelJob
from ..ports import CheckpointStore
from .checkpoint import (
    CheckpointMismatch,
    CheckpointStatus,
    WorkerCheckpoint,
    fingerprint_input_rows,
)
from .models import (
    CandidateLabel,
    JobExecutionSummary,
    ProviderCallStatus,
    ProviderUsage,
    RowExecutionResult,
    WorkerExecutionStatus,
    WorkerPolicy,
)
from .normalizer import ProviderPayloadInvalid, normalize_provider_payload
from .provider_adapter import (
    FIXED_SYSTEM_CONTRACT,
    ProviderAdapter,
    ProviderError,
    ProviderRequest,
    ProviderResponse,
)


class WorkerContextError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class WorkerContext:
    job: LabelJob
    rows: tuple[CanonicalInputRow, ...]
    release: DictionaryRelease
    policy: WorkerPolicy
    provider: ProviderAdapter
    checkpoint_store: CheckpointStore


_CJK_FAST_LOGISTICS_TAG_IDS = frozenset({"L0-GEN-108"})
_CJK_PACKAGING_DAMAGE_TAG_IDS = frozenset({"L0-GEN-089"})
_FAST_CUSTOMER_RESOLUTION_TAG_IDS = frozenset({"L0-GEN-106"})
_UNSCOPED_GENERAL_SCOPES = frozenset({"global", "general", "l0-通用"})
_CJK_FAST_LOGISTICS_PHRASES = (
    "物流很快",
    "配送很快",
    "快递很快",
    "发货很快",
    "运输很快",
    "物流快",
    "配送快",
    "快递快",
    "发货快",
    "运输快",
)
_CJK_PACKAGING_DAMAGE_PHRASES = (
    "包装破损",
    "包装损坏",
    "包装破了",
    "包装坏了",
    "外包装破损",
    "外包装损坏",
    "包裹破损",
    "包裹损坏",
    "箱子破损",
    "盒子破损",
)
_FAST_CUSTOMER_RESOLUTION_PHRASES = (
    "resolved my issue quickly",
    "resolved the issue quickly",
    "solved my issue quickly",
    "solved the issue quickly",
)


def select_candidates(
    row: CanonicalInputRow,
    release: DictionaryRelease,
    policy: WorkerPolicy,
) -> tuple[CandidateLabel, ...]:
    """Apply the current keyword and negative-blocker gate to a pinned release."""

    lowered = row.text.casefold()
    scored: list[tuple[int, int, str, CandidateLabel]] = []
    for tag in release.tags:
        if tag.status.casefold() in {"deprecated", "retired", "disabled"}:
            continue
        if not _tag_is_in_scope(row, tag, policy):
            continue
        blockers = [
            blocker.strip()
            for blocker in tag.negative_blockers
            if blocker.strip() and blocker.strip().casefold() in lowered
        ]
        if blockers:
            continue
        hits = sorted(
            _keyword_hits(lowered, tag, policy)
            | set(_curated_customer_alias_hits(row.text, tag, policy)),
            key=lambda value: (-len(value), value.casefold()),
        )
        if not hits:
            continue
        candidate = CandidateLabel(
            tag_id=tag.tag_id,
            canonical_tag_id=tag.canonical_tag_id or tag.tag_id,
            display_name=tag.display_name,
            short_definition=tag.short_definition,
            matched_keywords=tuple(hits[:8]),
        )
        scored.append((len(hits), max(map(len, hits)), tag.tag_id, candidate))
    scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
    return tuple(item[3] for item in scored[: policy.candidate_limit])


def _keyword_hits(
    lowered_text: str,
    tag,
    policy: WorkerPolicy,
) -> set[str]:
    return {
        keyword.strip()
        for keyword in tag.keywords
        if len(keyword.strip()) >= 2
        and _contains_keyword(
            lowered_text,
            keyword.strip().casefold(),
            token_boundaries=policy.unscoped_general_only,
        )
    }


def _contains_keyword(
    lowered_text: str,
    keyword: str,
    *,
    token_boundaries: bool,
) -> bool:
    if (
        token_boundaries
        and keyword.isascii()
        and any(character.isalnum() for character in keyword)
    ):
        return re.search(
            rf"(?<![A-Za-z0-9_]){re.escape(keyword)}(?![A-Za-z0-9_])",
            lowered_text,
        ) is not None
    return keyword in lowered_text


def _tag_is_in_scope(row: CanonicalInputRow, tag, policy: WorkerPolicy) -> bool:
    if not policy.unscoped_general_only:
        return True
    if row.category or row.product_line or row.spu_id:
        return True
    return (tag.scope or "").strip().casefold() in _UNSCOPED_GENERAL_SCOPES


def _curated_customer_alias_hits(
    text: str,
    tag,
    policy: WorkerPolicy,
) -> tuple[str, ...]:
    """Add narrow release-owned aliases for the customer review lane.

    This is intentionally narrow and release-owned: it only adds exact evidence
    phrases for approved general tags instead of mining arbitrary definition
    text, which would over-recall exclusion clauses and product-specific tags.
    """

    if not policy.enable_curated_customer_aliases:
        return ()
    hits: list[str] = []
    if _contains_cjk(text):
        if tag.tag_id in _CJK_FAST_LOGISTICS_TAG_IDS:
            phrase = _first_present_phrase(text, _CJK_FAST_LOGISTICS_PHRASES)
            if phrase is not None:
                hits.append(phrase)
        if tag.tag_id in _CJK_PACKAGING_DAMAGE_TAG_IDS:
            phrase = _first_present_phrase(text, _CJK_PACKAGING_DAMAGE_PHRASES)
            if phrase is not None:
                hits.append(phrase)
    if tag.tag_id in _FAST_CUSTOMER_RESOLUTION_TAG_IDS:
        phrase = _first_present_phrase(
            text.casefold(),
            _FAST_CUSTOMER_RESOLUTION_PHRASES,
        )
        if phrase is not None:
            hits.append(phrase)
    return tuple(dict.fromkeys(hits))


def _first_present_phrase(text: str, phrases: tuple[str, ...]) -> str | None:
    return next((phrase for phrase in phrases if phrase in text), None)


def _contains_cjk(text: str) -> bool:
    return any("\u4e00" <= character <= "\u9fff" for character in text)


def label_row(
    row: CanonicalInputRow,
    release: DictionaryRelease,
    policy: WorkerPolicy,
    provider: ProviderAdapter,
    *,
    job_id: str,
) -> RowExecutionResult:
    candidates = select_candidates(row, release, policy)
    if not candidates:
        return RowExecutionResult(
            result=LabelResult(
                client_row_id=row.client_row_id,
                service_row_id=row.service_row_id,
                status=LabelResultStatus.NEEDS_REVIEW,
                labels=(),
                semantic_summary={},
                needs_manual_review=True,
                quality_flags=("no_candidates",),
            ),
            provider_call_status=ProviderCallStatus.NOT_CALLED,
            provider_attempts=0,
        )

    request = ProviderRequest(
        job_id=job_id,
        tenant_id=row.tenant_id,
        service_row_id=row.service_row_id,
        text=row.text,
        candidates=candidates,
        max_labels=policy.max_labels,
        confidence_floor=policy.confidence_floor,
        system_contract=FIXED_SYSTEM_CONTRACT,
    )

    for attempt in range(1, policy.max_provider_attempts + 1):
        try:
            response = provider.label(request)
        except ProviderError as exc:
            if exc.retryable and attempt < policy.max_provider_attempts:
                continue
            return _failed_row(
                row,
                error_code=exc.code,
                attempts=attempt,
            )

        if not isinstance(response, ProviderResponse):
            return _failed_row(
                row,
                error_code="PROVIDER_PAYLOAD_INVALID",
                attempts=attempt,
            )
        try:
            normalized = normalize_provider_payload(
                response.payload,
                row,
                release,
                candidates=candidates,
                policy=policy,
            )
        except ProviderPayloadInvalid:
            return _failed_row(
                row,
                error_code="PROVIDER_PAYLOAD_INVALID",
                attempts=attempt,
                usage=_usage_with_attempts(response.usage, attempt),
            )
        return RowExecutionResult(
            result=normalized,
            provider_call_status=ProviderCallStatus.CALLED,
            provider_attempts=attempt,
            usage=_usage_with_attempts(response.usage, attempt),
        )

    raise AssertionError("provider attempt loop must return")


def process_job(job_id: str, worker_context: WorkerContext) -> JobExecutionSummary:
    _validate_context(job_id, worker_context)
    fingerprint = fingerprint_input_rows(worker_context.rows)
    checkpoint = worker_context.checkpoint_store.create(
        tenant_id=worker_context.job.tenant_id,
        job_id=job_id,
        release_id=worker_context.release.release_id,
        manifest_sha256=worker_context.release.manifest_sha256,
        input_fingerprint=fingerprint,
        total_rows=len(worker_context.rows),
    )
    return _continue_job(checkpoint, worker_context, resumed=False)


def resume_from_checkpoint(
    job_id: str,
    worker_context: WorkerContext,
) -> JobExecutionSummary:
    _validate_context(job_id, worker_context)
    checkpoint = worker_context.checkpoint_store.load(
        tenant_id=worker_context.job.tenant_id,
        job_id=job_id,
    )
    expected_fingerprint = fingerprint_input_rows(worker_context.rows)
    if checkpoint.input_fingerprint != expected_fingerprint:
        raise CheckpointMismatch("checkpoint input fingerprint mismatch")
    if (
        checkpoint.dictionary_release_id != worker_context.release.release_id
        or checkpoint.dictionary_manifest_sha256
        != worker_context.release.manifest_sha256
    ):
        raise CheckpointMismatch("checkpoint dictionary release mismatch")
    return _continue_job(checkpoint, worker_context, resumed=True)


def _continue_job(
    checkpoint: WorkerCheckpoint,
    context: WorkerContext,
    *,
    resumed: bool,
) -> JobExecutionSummary:
    current = checkpoint
    for index in range(current.next_row_index, len(context.rows)):
        execution = label_row(
            context.rows[index],
            context.release,
            context.policy,
            context.provider,
            job_id=context.job.job_id,
        )
        next_index = index + 1
        status = (
            CheckpointStatus.COMPLETED
            if next_index == len(context.rows)
            else CheckpointStatus.ACTIVE
        )
        updated = WorkerCheckpoint.model_validate(
            {
                **current.model_dump(),
                "next_row_index": next_index,
                "row_results": (*current.row_results, execution),
                "status": status,
                "version": current.version + 1,
                "updated_at": datetime.now(UTC),
            }
        )
        current = context.checkpoint_store.save(
            updated,
            expected_version=current.version,
        )
    return _build_summary(current, resumed=resumed)


def _validate_context(job_id: str, context: WorkerContext) -> None:
    if context.job.job_id != job_id:
        raise WorkerContextError("job id mismatch")
    if context.release.release_id != context.job.dictionary_release_id:
        raise WorkerContextError("dictionary release id mismatch")
    if (
        context.release.manifest_sha256
        != context.job.dictionary_manifest_sha256
    ):
        raise WorkerContextError("dictionary manifest hash mismatch")
    if context.job.status is not JobStatus.LABELING:
        raise WorkerContextError("job must be in labeling status")
    if context.release.status not in {
        DictionaryReleaseStatus.EVALUATION,
        DictionaryReleaseStatus.APPROVED,
        DictionaryReleaseStatus.ACTIVE,
    }:
        raise WorkerContextError("dictionary release is not executable")
    if not context.release.is_visible_to(context.job.tenant_id):
        raise WorkerContextError("dictionary release is not visible to tenant")
    if not context.rows:
        raise WorkerContextError("worker input must contain rows")
    if any(row.tenant_id != context.job.tenant_id for row in context.rows):
        raise WorkerContextError("worker input tenant scope mismatch")


def _failed_row(
    row: CanonicalInputRow,
    *,
    error_code: str,
    attempts: int,
    usage: ProviderUsage | None = None,
) -> RowExecutionResult:
    return RowExecutionResult(
        result=LabelResult(
            client_row_id=row.client_row_id,
            service_row_id=row.service_row_id,
            status=LabelResultStatus.FAILED,
            labels=(),
            semantic_summary={},
            needs_manual_review=True,
            quality_flags=(error_code.casefold(),),
        ),
        provider_call_status=ProviderCallStatus.ERROR,
        provider_attempts=attempts,
        usage=usage or ProviderUsage(provider_calls=attempts),
        error_code=error_code,
    )


def _usage_with_attempts(usage: ProviderUsage, attempts: int) -> ProviderUsage:
    return ProviderUsage.model_validate(
        {
            **usage.model_dump(),
            "provider_calls": max(usage.provider_calls, attempts),
        }
    )


def _build_summary(
    checkpoint: WorkerCheckpoint,
    *,
    resumed: bool,
) -> JobExecutionSummary:
    results = checkpoint.row_results
    completed = sum(
        result.result.status is LabelResultStatus.COMPLETED for result in results
    )
    needs_review = sum(
        result.result.status is LabelResultStatus.NEEDS_REVIEW for result in results
    )
    failed = sum(
        result.result.status is LabelResultStatus.FAILED for result in results
    )
    if failed == checkpoint.total_rows:
        status = WorkerExecutionStatus.FAILED
    elif failed or needs_review:
        status = WorkerExecutionStatus.PARTIAL
    else:
        status = WorkerExecutionStatus.COMPLETED
    return JobExecutionSummary(
        job_id=checkpoint.job_id,
        tenant_id=checkpoint.tenant_id,
        status=status,
        total_rows=checkpoint.total_rows,
        processed_rows=len(results),
        completed_rows=completed,
        needs_review_rows=needs_review,
        failed_rows=failed,
        provider_calls=sum(result.usage.provider_calls for result in results),
        input_tokens=sum(result.usage.input_tokens for result in results),
        output_tokens=sum(result.usage.output_tokens for result in results),
        resumed_from_checkpoint=resumed,
        results=results,
    )
