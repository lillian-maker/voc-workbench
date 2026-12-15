"""Public OAuth Connector Runtime (CR-08).

Provides:
- KmsCipher interface + LocalEnvelopeKmsCipher (HMAC-SHA256 + XOR-CTR envelope encryption
  with per-tenant derived keys; clearly marked for AWS KMS / HashiCorp Vault swap in prod).
- TokenRefreshLock: per-connection concurrency lock preventing thundering-herd refreshes.
- SpApiAsyncReportPoller: SUBMITTED -> IN_PROGRESS -> DONE / FATAL / CANCELLED state machine
  with exponential backoff.
- verify_webhook_hmac: constant-time HMAC-SHA256 verification for Shopify/Zendesk webhooks.
- DisconnectManager: ACTIVE -> DISCONNECTING -> REVOKED_RETAINED / REVOKED_DELETED state
  machine that cascades job stops, token revocation, and data purge/retention.
"""

from __future__ import annotations

import abc
import base64
import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Protocol, Sequence, Tuple, Union


class KmsDecryptionError(Exception):
    """Raised when envelope decryption or authentication tag verification fails."""


class KmsCipher(abc.ABC):
    """Abstract KMS envelope cipher interface.

    Production deployments should swap LocalEnvelopeKmsCipher for an AWS KMS
    or HashiCorp Vault Transit implementation conforming to this interface.
    """

    @abc.abstractmethod
    def encrypt(self, tenant_id: str, plaintext: Union[str, bytes]) -> str:
        """Encrypt plaintext bound to tenant_id and return a serialized envelope."""

    @abc.abstractmethod
    def decrypt(self, tenant_id: str, envelope: str) -> bytes:
        """Authenticate and decrypt a serialized envelope for tenant_id."""

    def decrypt_str(self, tenant_id: str, envelope: str) -> str:
        """Decrypt envelope and decode as UTF-8 string."""
        return self.decrypt(tenant_id, envelope).decode("utf-8")


class LocalEnvelopeKmsCipher(KmsCipher):
    """Local envelope cipher using HMAC-SHA256 key derivation + XOR-CTR + Encrypt-then-MAC.

    PRODUCTION NOTE:
    This local cipher is intended for local development, CI, and stdlib-only
    environments. Swap this implementation with an AWS KMS (GenerateDataKey + AES-GCM)
    or HashiCorp Vault Transit backend in production.
    """

    VERSION = "v1"
    NONCE_BYTES = 16

    def __init__(self, master_key: Union[str, bytes], key_id: str = "local-dev-kek-v1") -> None:
        raw_key = master_key.encode("utf-8") if isinstance(master_key, str) else master_key
        if len(raw_key) < 16:
            raise ValueError("master_key must be at least 16 bytes")
        self._master_key = raw_key
        self._key_id = key_id

    def _derive_tenant_keys(self, tenant_id: str, nonce: bytes) -> Tuple[bytes, bytes]:
        if not tenant_id:
            raise ValueError("tenant_id must be non-empty")
        tenant_bytes = tenant_id.encode("utf-8")
        enc_key = hmac.new(
            self._master_key,
            b"enc|" + self._key_id.encode("utf-8") + b"|" + tenant_bytes + b"|" + nonce,
            hashlib.sha256,
        ).digest()
        mac_key = hmac.new(
            self._master_key,
            b"mac|" + self._key_id.encode("utf-8") + b"|" + tenant_bytes + b"|" + nonce,
            hashlib.sha256,
        ).digest()
        return enc_key, mac_key

    @staticmethod
    def _xor_ctr_stream(enc_key: bytes, nonce: bytes, data: bytes) -> bytes:
        if not data:
            return b""
        out = bytearray(len(data))
        block_size = 32  # SHA-256 digest size
        counter = 0
        offset = 0
        while offset < len(data):
            keystream = hmac.new(
                enc_key,
                nonce + counter.to_bytes(4, "big"),
                hashlib.sha256,
            ).digest()
            chunk_len = min(block_size, len(data) - offset)
            for i in range(chunk_len):
                out[offset + i] = data[offset + i] ^ keystream[i]
            offset += chunk_len
            counter += 1
        return bytes(out)

    @staticmethod
    def _compute_tag(
        mac_key: bytes,
        version: str,
        key_id: str,
        tenant_id: str,
        nonce: bytes,
        ciphertext: bytes,
    ) -> bytes:
        aad = "|".join([version, key_id, tenant_id]).encode("utf-8")
        return hmac.new(
            mac_key,
            aad + b"|" + nonce + b"|" + ciphertext,
            hashlib.sha256,
        ).digest()

    def encrypt(self, tenant_id: str, plaintext: Union[str, bytes]) -> str:
        raw_plain = plaintext.encode("utf-8") if isinstance(plaintext, str) else plaintext
        nonce = secrets.token_bytes(self.NONCE_BYTES)
        enc_key, mac_key = self._derive_tenant_keys(tenant_id, nonce)
        ciphertext = self._xor_ctr_stream(enc_key, nonce, raw_plain)
        tag = self._compute_tag(mac_key, self.VERSION, self._key_id, tenant_id, nonce, ciphertext)

        parts = [
            self.VERSION,
            self._key_id,
            base64.urlsafe_b64encode(nonce).decode("ascii"),
            base64.urlsafe_b64encode(ciphertext).decode("ascii"),
            base64.urlsafe_b64encode(tag).decode("ascii"),
        ]
        return ":".join(parts)

    def decrypt(self, tenant_id: str, envelope: str) -> bytes:
        try:
            parts = envelope.split(":")
            if len(parts) != 5:
                raise KmsDecryptionError("Malformed envelope format")
            version, key_id, b64_nonce, b64_ct, b64_tag = parts
            if version != self.VERSION:
                raise KmsDecryptionError(f"Unsupported envelope version: {version}")
            if key_id != self._key_id:
                raise KmsDecryptionError(f"Key ID mismatch: {key_id}")
            nonce = base64.urlsafe_b64decode(b64_nonce.encode("ascii"))
            ciphertext = base64.urlsafe_b64decode(b64_ct.encode("ascii"))
            tag = base64.urlsafe_b64decode(b64_tag.encode("ascii"))
        except KmsDecryptionError:
            raise
        except Exception as exc:
            raise KmsDecryptionError(f"Failed to decode envelope: {exc}") from exc

        enc_key, mac_key = self._derive_tenant_keys(tenant_id, nonce)
        expected_tag = self._compute_tag(mac_key, version, key_id, tenant_id, nonce, ciphertext)
        if not hmac.compare_digest(expected_tag, tag):
            raise KmsDecryptionError("Envelope authentication failed (wrong tenant or tampered data)")

        return self._xor_ctr_stream(enc_key, nonce, ciphertext)


@dataclass(frozen=True)
class TokenRecord:
    """Represents an OAuth token persisted only in encrypted form."""

    connection_id: str
    tenant_id: str
    encrypted_access_token: str
    encrypted_refresh_token: Optional[str]
    expires_at: float
    scopes: Tuple[str, ...] = field(default_factory=tuple)

    def is_expired(self, now: Optional[float] = None, skew_seconds: float = 60.0) -> bool:
        current = time.time() if now is None else now
        return current >= (self.expires_at - skew_seconds)

    def __repr__(self) -> str:
        return (
            f"TokenRecord(connection_id={self.connection_id!r}, "
            f"tenant_id={self.tenant_id!r}, expires_at={self.expires_at!r}, "
            f"access_token='***REDACTED***')"
        )


class TokenRefreshLock:
    """Per-connection concurrency lock preventing thundering-herd OAuth token refreshes.

    Uses double-checked locking per connection_id: if N threads simultaneously
    observe an expired token, only the first thread acquires the per-connection
    lock and invokes `refresh_fn`; the remaining N-1 threads re-read the freshly
    updated token after acquiring the lock and return it without extra refreshes.
    """

    def __init__(self) -> None:
        self._registry_lock = threading.Lock()
        self._locks: Dict[str, threading.Lock] = {}

    def _get_lock(self, connection_id: str) -> threading.Lock:
        with self._registry_lock:
            lock = self._locks.get(connection_id)
            if lock is None:
                lock = threading.Lock()
                self._locks[connection_id] = lock
            return lock

    def get_or_refresh(
        self,
        connection_id: str,
        get_token: Callable[[str], Optional[TokenRecord]],
        refresh_fn: Callable[[str], TokenRecord],
        *,
        now_fn: Callable[[], float] = time.time,
        skew_seconds: float = 60.0,
    ) -> TokenRecord:
        """Return a valid TokenRecord, refreshing at most once across concurrent callers."""
        token = get_token(connection_id)
        if token is not None and not token.is_expired(now=now_fn(), skew_seconds=skew_seconds):
            return token

        conn_lock = self._get_lock(connection_id)
        with conn_lock:
            # Double-check inside per-connection lock to eliminate thundering herd
            token = get_token(connection_id)
            if token is not None and not token.is_expired(now=now_fn(), skew_seconds=skew_seconds):
                return token
            return refresh_fn(connection_id)


class ReportPollState(str, Enum):
    """Amazon SP-API async report lifecycle states."""

    SUBMITTED = "SUBMITTED"
    IN_PROGRESS = "IN_PROGRESS"
    DONE = "DONE"
    FATAL = "FATAL"
    CANCELLED = "CANCELLED"


_TERMINAL_REPORT_STATES = frozenset(
    {ReportPollState.DONE, ReportPollState.FATAL, ReportPollState.CANCELLED}
)

_ALLOWED_REPORT_TRANSITIONS: Dict[ReportPollState, frozenset] = {
    ReportPollState.SUBMITTED: frozenset(
        {
            ReportPollState.SUBMITTED,
            ReportPollState.IN_PROGRESS,
            ReportPollState.DONE,
            ReportPollState.FATAL,
            ReportPollState.CANCELLED,
        }
    ),
    ReportPollState.IN_PROGRESS: frozenset(
        {
            ReportPollState.IN_PROGRESS,
            ReportPollState.DONE,
            ReportPollState.FATAL,
            ReportPollState.CANCELLED,
        }
    ),
    ReportPollState.DONE: frozenset(),
    ReportPollState.FATAL: frozenset(),
    ReportPollState.CANCELLED: frozenset(),
}


@dataclass(frozen=True)
class ReportPollResult:
    """Outcome of polling an async SP-API report to completion or timeout."""

    report_id: str
    final_state: ReportPollState
    attempts: int
    document_id: Optional[str] = None
    error_message: Optional[str] = None
    transitions: Tuple[ReportPollState, ...] = field(default_factory=tuple)
    delays_sec: Tuple[float, ...] = field(default_factory=tuple)


class SpApiAsyncReportPoller:
    """State machine for Amazon SP-API async report polling with exponential backoff."""

    def __init__(
        self,
        *,
        base_delay_sec: float = 2.0,
        backoff_factor: float = 2.0,
        max_delay_sec: float = 60.0,
        max_attempts: int = 10,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if base_delay_sec <= 0:
            raise ValueError("base_delay_sec must be > 0")
        if backoff_factor < 1.0:
            raise ValueError("backoff_factor must be >= 1.0")
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        self.base_delay_sec = base_delay_sec
        self.backoff_factor = backoff_factor
        self.max_delay_sec = max_delay_sec
        self.max_attempts = max_attempts
        self._sleep_fn = sleep_fn

    def compute_delay(self, attempt_index: int) -> float:
        """Compute exponential backoff delay (0-based attempt index)."""
        raw = self.base_delay_sec * (self.backoff_factor ** attempt_index)
        return min(raw, self.max_delay_sec)

    def poll(
        self,
        report_id: str,
        status_fetcher: Callable[[str], Dict[str, Any]],
    ) -> ReportPollResult:
        """Poll `status_fetcher(report_id)` until DONE/FATAL/CANCELLED or max_attempts.

        `status_fetcher` must return a dict containing `"status"` (one of ReportPollState)
        and optionally `"reportDocumentId"` or `"errorMessage"`.
        """
        current_state = ReportPollState.SUBMITTED
        transitions: List[ReportPollState] = [current_state]
        delays: List[float] = []

        for attempt in range(1, self.max_attempts + 1):
            payload = status_fetcher(report_id)
            raw_status = str(payload.get("status", "")).upper()
            try:
                next_state = ReportPollState(raw_status)
            except ValueError as exc:
                raise ValueError(f"Unknown SP-API report status: {raw_status!r}") from exc

            if next_state not in _ALLOWED_REPORT_TRANSITIONS[current_state]:
                raise ValueError(
                    f"Illegal report state transition: {current_state.value} -> {next_state.value}"
                )

            if next_state != current_state:
                transitions.append(next_state)
            current_state = next_state

            if current_state in _TERMINAL_REPORT_STATES:
                return ReportPollResult(
                    report_id=report_id,
                    final_state=current_state,
                    attempts=attempt,
                    document_id=payload.get("reportDocumentId"),
                    error_message=payload.get("errorMessage"),
                    transitions=tuple(transitions),
                    delays_sec=tuple(delays),
                )

            if attempt < self.max_attempts:
                delay = self.compute_delay(attempt - 1)
                delays.append(delay)
                self._sleep_fn(delay)

        return ReportPollResult(
            report_id=report_id,
            final_state=current_state,
            attempts=self.max_attempts,
            error_message=f"Polling timed out after {self.max_attempts} attempts",
            transitions=tuple(transitions),
            delays_sec=tuple(delays),
        )


def verify_webhook_hmac(
    secret: Union[str, bytes],
    body_bytes: bytes,
    signature_header: Optional[str],
    *,
    encoding: str = "auto",
) -> bool:
    """Verify Shopify / Zendesk webhook HMAC-SHA256 signature in constant time.

    Supports base64 signatures (Shopify X-Shopify-Hmac-Sha256, Zendesk
    X-Zendesk-Webhook-Signature) and hex signatures (optional `sha256=` prefix).
    """
    if not signature_header or not secret:
        return False

    secret_bytes = secret.encode("utf-8") if isinstance(secret, str) else secret
    digest = hmac.new(secret_bytes, body_bytes, hashlib.sha256).digest()
    expected_b64 = base64.b64encode(digest).decode("ascii")
    expected_hex = digest.hex()

    sig = signature_header.strip()
    if encoding == "base64":
        return hmac.compare_digest(sig, expected_b64)
    if encoding == "hex":
        cleaned = sig[7:] if sig.lower().startswith("sha256=") else sig
        return hmac.compare_digest(cleaned.lower(), expected_hex)
    if encoding == "auto":
        cleaned = sig[7:] if sig.lower().startswith("sha256=") else sig
        match_b64 = hmac.compare_digest(sig, expected_b64)
        match_hex = hmac.compare_digest(cleaned.lower(), expected_hex)
        return match_b64 or match_hex
    raise ValueError(f"Unsupported encoding mode: {encoding!r}")


class ConnectionState(str, Enum):
    """OAuth connection lifecycle states for DisconnectManager."""

    ACTIVE = "ACTIVE"
    DISCONNECTING = "DISCONNECTING"
    REVOKED_RETAINED = "REVOKED_RETAINED"
    REVOKED_DELETED = "REVOKED_DELETED"


_ALLOWED_CONNECTION_TRANSITIONS: Dict[ConnectionState, frozenset] = {
    ConnectionState.ACTIVE: frozenset({ConnectionState.DISCONNECTING}),
    ConnectionState.DISCONNECTING: frozenset(
        {ConnectionState.REVOKED_RETAINED, ConnectionState.REVOKED_DELETED}
    ),
    ConnectionState.REVOKED_RETAINED: frozenset(),
    ConnectionState.REVOKED_DELETED: frozenset(),
}


class SyncJobController(Protocol):
    def stop_jobs(self, tenant_id: str, connection_id: str) -> Sequence[str]: ...


class TokenRevoker(Protocol):
    def revoke_tokens(self, tenant_id: str, connection_id: str) -> bool: ...


class TenantDataPurger(Protocol):
    def purge_connection_data(self, tenant_id: str, connection_id: str) -> int: ...


@dataclass(frozen=True)
class DisconnectResult:
    """Audit record produced when a connection completes disconnect cascade."""

    connection_id: str
    tenant_id: str
    final_state: ConnectionState
    stopped_job_ids: Tuple[str, ...]
    tokens_revoked: bool
    purged_record_count: int
    retained_data: bool
    state_history: Tuple[ConnectionState, ...]


class DisconnectManager:
    """State machine managing OAuth disconnect cascades.

    Lifecycle:
        ACTIVE -> DISCONNECTING -> REVOKED_RETAINED (delete_data=False)
                                -> REVOKED_DELETED  (delete_data=True)

    Cascade order:
        1. Transition ACTIVE -> DISCONNECTING
        2. Stop scheduled sync jobs
        3. Revoke OAuth tokens / clear encrypted credentials
        4. Purge or retain tenant data according to seller choice
        5. Transition to terminal state (REVOKED_DELETED or REVOKED_RETAINED)
    """

    def __init__(
        self,
        job_controller: SyncJobController,
        token_revoker: TokenRevoker,
        data_purger: TenantDataPurger,
    ) -> None:
        self._job_controller = job_controller
        self._token_revoker = token_revoker
        self._data_purger = data_purger
        self._states: Dict[str, ConnectionState] = {}
        self._lock = threading.Lock()

    def register_active(self, connection_id: str) -> None:
        with self._lock:
            self._states[connection_id] = ConnectionState.ACTIVE

    def get_state(self, connection_id: str) -> Optional[ConnectionState]:
        with self._lock:
            return self._states.get(connection_id)

    def _transition(self, connection_id: str, target: ConnectionState) -> None:
        current = self._states.get(connection_id)
        if current is None:
            raise KeyError(f"Unknown connection_id: {connection_id}")
        if target not in _ALLOWED_CONNECTION_TRANSITIONS[current]:
            raise ValueError(
                f"Illegal connection state transition for {connection_id}: "
                f"{current.value} -> {target.value}"
            )
        self._states[connection_id] = target

    def disconnect(
        self,
        connection_id: str,
        tenant_id: str,
        *,
        delete_data: bool,
    ) -> DisconnectResult:
        with self._lock:
            self._transition(connection_id, ConnectionState.DISCONNECTING)
            history: List[ConnectionState] = [
                ConnectionState.ACTIVE,
                ConnectionState.DISCONNECTING,
            ]

            stopped_jobs = tuple(self._job_controller.stop_jobs(tenant_id, connection_id))
            tokens_revoked = bool(self._token_revoker.revoke_tokens(tenant_id, connection_id))

            if delete_data:
                purged_count = int(self._data_purger.purge_connection_data(tenant_id, connection_id))
                final_state = ConnectionState.REVOKED_DELETED
                retained = False
            else:
                purged_count = 0
                final_state = ConnectionState.REVOKED_RETAINED
                retained = True

            self._transition(connection_id, final_state)
            history.append(final_state)

            return DisconnectResult(
                connection_id=connection_id,
                tenant_id=tenant_id,
                final_state=final_state,
                stopped_job_ids=stopped_jobs,
                tokens_revoked=tokens_revoked,
                purged_record_count=purged_count,
                retained_data=retained,
                state_history=tuple(history),
            )
