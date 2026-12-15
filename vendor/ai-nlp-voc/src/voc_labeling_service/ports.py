"""Public structural ports for replaceable runtime adapters."""

from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import datetime
from decimal import Decimal
from typing import Protocol, runtime_checkable

from .contracts.job import LabelJobRequest
from .contracts.output import LabelResult
from .ingest.file_registration import (
    InputRegistration,
    InputRegistrationRequest,
    ObjectMetadata,
    RegisteredInput,
    UploadStorage,
    ValidatedInput,
)
from .ingest.object_storage import ObjectDeletionReceipt
from .jobs.budget import (
    ActualUsage,
    BudgetAccount,
    BudgetEstimate,
    BudgetReservation,
    UsageRecord,
)
from .jobs.durable_queue import QueueDelivery, QueueDeliveryEvent
from .jobs.models import JobStatus, JobTransition, LabelJob
from .jobs.outbox import OutboxEvent
from .quality.report import QualityReport
from .security.audit import AuditEvent, RedactedAuditEvent
from .security.auth import Principal
from .worker.checkpoint import WorkerCheckpoint
from .worker.operation_ledger import ProviderOperationStore


@runtime_checkable
class ObjectStorage(UploadStorage, Protocol):
    """Object upload, authoritative metadata and bounded-read boundary."""

    def put_object_if_absent(
        self,
        *,
        object_key: str,
        data: bytes,
        content_type: str,
    ) -> ObjectMetadata: ...

    def delete_object(self, *, object_key: str) -> ObjectDeletionReceipt: ...


@runtime_checkable
class CredentialAuthenticator(Protocol):
    """Authenticate one bearer credential without exposing provisioning APIs."""

    def authenticate(
        self,
        api_key: str,
        *,
        now: datetime | None = None,
    ) -> Principal: ...


@runtime_checkable
class ExternalCredentialAuthenticator(CredentialAuthenticator, Protocol):
    """Authenticator whose verified identity originates outside tenant storage."""

    trust_boundary: str


@runtime_checkable
class RuntimeReadinessProbe(Protocol):
    """Return only aggregate readiness; dependency details stay private."""

    def is_ready(self) -> bool: ...


@runtime_checkable
class InputStore(Protocol):
    """Tenant-scoped registration and immutable validation snapshots."""

    def create_or_reuse(
        self,
        *,
        tenant_id: str,
        request: InputRegistrationRequest,
        idempotency_key: str,
        storage: UploadStorage,
        max_bytes: int,
    ) -> InputRegistration: ...

    def get(self, *, tenant_id: str, input_id: str) -> RegisteredInput: ...

    def validate(
        self,
        *,
        tenant_id: str,
        input_id: str,
        metadata: ObjectMetadata,
    ) -> ValidatedInput: ...

    def get_validated(
        self,
        *,
        tenant_id: str,
        input_id: str,
    ) -> ValidatedInput: ...


@runtime_checkable
class JobStateReader(Protocol):
    """Read the authoritative tenant-scoped job lifecycle state."""

    def get_job(self, *, tenant_id: str, job_id: str) -> LabelJob: ...


@runtime_checkable
class JobStateStore(JobStateReader, Protocol):
    """Read and optimistically transition authoritative job lifecycle state."""

    def transition_job(
        self,
        *,
        tenant_id: str,
        job_id: str,
        expected_status: JobStatus | str,
        next_status: JobStatus | str,
        expected_version: int,
        actor: str,
        reason_code: str | None = None,
    ) -> LabelJob: ...


@runtime_checkable
class JobRepository(JobStateStore, Protocol):
    """Tenant-scoped immutable jobs plus admission and lifecycle transitions."""

    def assert_new_job_capacity(self, *, tenant_id: str) -> None: ...

    def find_job_by_idempotency_key(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
    ) -> LabelJob | None: ...

    def create_or_reuse_job(
        self,
        *,
        tenant_id: str,
        request: LabelJobRequest,
        idempotency_key: str,
    ) -> LabelJob: ...

    def list_transitions(
        self,
        *,
        tenant_id: str,
        job_id: str,
    ) -> tuple[JobTransition, ...]: ...


@runtime_checkable
class SubmissionAdmissionGate(Protocol):
    """Serialize composite submission side effects within one tenant."""

    def acquire(
        self,
        *,
        tenant_id: str,
    ) -> AbstractContextManager[None]: ...


@runtime_checkable
class JobEnqueuer(Protocol):
    """Idempotent API/outbox handoff without delivery ownership methods."""

    def enqueue_once(self, *, tenant_id: str, job_id: str) -> bool: ...


@runtime_checkable
class JobQueue(JobEnqueuer, Protocol):
    """Job-id acknowledgement and metrics used only by the local reference."""

    def acknowledge(self, *, tenant_id: str, job_id: str) -> None: ...

    def list_jobs(self, *, tenant_id: str) -> tuple[str, ...]: ...


@runtime_checkable
class OutboxStore(Protocol):
    """Tenant-scoped metadata-only transactional outbox boundary."""

    def list_pending_outbox(
        self,
        *,
        tenant_id: str,
        limit: int,
    ) -> tuple[OutboxEvent, ...]: ...

    def get_outbox_event(
        self,
        *,
        tenant_id: str,
        event_id: str,
    ) -> OutboxEvent: ...

    def mark_outbox_dispatched(
        self,
        *,
        tenant_id: str,
        event_id: str,
        expected_version: int,
    ) -> OutboxEvent: ...


@runtime_checkable
class LeasedJobQueue(Protocol):
    """Visibility-lease, retry and DLQ behavior boundary."""

    def enqueue_once(
        self,
        *,
        tenant_id: str,
        job_id: str,
        max_attempts: int | None = None,
    ) -> bool: ...

    def claim(
        self,
        *,
        tenant_id: str,
        worker_id: str,
        limit: int,
    ) -> tuple[QueueDelivery, ...]: ...

    def acknowledge_delivery(
        self,
        *,
        tenant_id: str,
        delivery_id: str,
        worker_id: str,
        expected_version: int,
    ) -> QueueDelivery: ...

    def reject_delivery(
        self,
        *,
        tenant_id: str,
        delivery_id: str,
        worker_id: str,
        expected_version: int,
        error_code: str,
    ) -> QueueDelivery: ...

    def redrive(
        self,
        *,
        tenant_id: str,
        delivery_id: str,
        actor: str,
        reason_code: str,
    ) -> QueueDelivery: ...

    def get_delivery(
        self,
        *,
        tenant_id: str,
        delivery_id: str,
    ) -> QueueDelivery: ...

    def list_history(
        self,
        *,
        tenant_id: str,
        delivery_id: str,
    ) -> tuple[QueueDeliveryEvent, ...]: ...


@runtime_checkable
class ResultStore(Protocol):
    """Tenant-scoped immutable sanitized result and quality snapshots."""

    def put_results(
        self,
        *,
        tenant_id: str,
        job_id: str,
        results: tuple[LabelResult, ...],
    ) -> None: ...

    def put_quality(
        self,
        *,
        tenant_id: str,
        job_id: str,
        quality: QualityReport,
    ) -> None: ...

    def snapshot_results(
        self,
        *,
        tenant_id: str,
        job_id: str,
    ) -> tuple[LabelResult, ...] | None: ...

    def get_page(
        self,
        *,
        tenant_id: str,
        job_id: str,
        status: str,
        limit: int,
        cursor: str | None,
    ) -> tuple[tuple[LabelResult, ...], str | None]: ...

    def get_quality(
        self,
        *,
        tenant_id: str,
        job_id: str,
    ) -> QualityReport: ...


@runtime_checkable
class AuditSink(Protocol):
    """Append-only redacted audit boundary."""

    def record_audit_event(self, event: AuditEvent) -> RedactedAuditEvent: ...


@runtime_checkable
class AuditReader(Protocol):
    """Bounded tenant-scoped redacted audit read boundary."""

    def list_events(
        self,
        *,
        tenant_id: str,
        limit: int,
    ) -> tuple[RedactedAuditEvent, ...]: ...


@runtime_checkable
class BudgetLedger(Protocol):
    """Idempotent reservation and usage-settlement boundary."""

    def create_job_budget(
        self,
        *,
        tenant_id: str,
        job_id: str,
        hard_limit_usd: Decimal,
    ) -> BudgetAccount: ...

    def reserve_budget(
        self,
        *,
        tenant_id: str,
        job_id: str,
        estimate: BudgetEstimate,
    ) -> BudgetReservation: ...

    def settle_budget(
        self,
        *,
        tenant_id: str,
        job_id: str,
        actual_usage: ActualUsage,
    ) -> UsageRecord: ...

    def get_budget(self, *, tenant_id: str, job_id: str) -> BudgetAccount: ...

    def list_usage(
        self,
        *,
        tenant_id: str,
        job_id: str,
    ) -> tuple[UsageRecord, ...]: ...


@runtime_checkable
class CheckpointStore(Protocol):
    """Tenant-scoped optimistic worker checkpoint boundary."""

    def create(
        self,
        *,
        tenant_id: str,
        job_id: str,
        release_id: str,
        manifest_sha256: str,
        input_fingerprint: str,
        total_rows: int,
    ) -> WorkerCheckpoint: ...

    def load(self, *, tenant_id: str, job_id: str) -> WorkerCheckpoint: ...

    def save(
        self,
        checkpoint: WorkerCheckpoint,
        *,
        expected_version: int,
    ) -> WorkerCheckpoint: ...


@runtime_checkable
class JobConsumer(Protocol):
    """Queue-consumer application boundary."""

    def consume(self, *, tenant_id: str, job_id: str) -> None: ...


@runtime_checkable
class JobExecutionHandler(Protocol):
    """Replay-safe execution without claiming or settling queue delivery.

    Provider work must persist operation intent/receipt state so a repeated
    delivery never converts an unknown outcome into an automatic duplicate call.
    """

    def execute(self, *, tenant_id: str, job_id: str) -> None: ...
