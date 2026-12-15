"""Core backend modules: DB/tenant isolation, PII-first redaction, publish gates, and RBAC."""

from .auth_rbac import (
    ForbiddenError,
    UnauthorizedError,
    authenticate_request,
    serialize_for_expert,
    verify_expert_grant,
    write_audit_log,
)
from .db import Database, TenantIsolationError
from .pii import (
    BLACKLISTED_FIELDS,
    PIILeakError,
    assert_zero_pii,
    redact_pii,
    strip_blacklisted_fields,
)
from .publish_gates import (
    PublishGateError,
    assert_cross_page_consistency,
    atomic_publish_report,
    check_missing_build_alert,
    register_claims,
)

__all__ = [
    "BLACKLISTED_FIELDS",
    "Database",
    "ForbiddenError",
    "PIILeakError",
    "PublishGateError",
    "TenantIsolationError",
    "UnauthorizedError",
    "assert_cross_page_consistency",
    "assert_zero_pii",
    "atomic_publish_report",
    "authenticate_request",
    "check_missing_build_alert",
    "redact_pii",
    "register_claims",
    "serialize_for_expert",
    "strip_blacklisted_fields",
    "verify_expert_grant",
    "write_audit_log",
]
