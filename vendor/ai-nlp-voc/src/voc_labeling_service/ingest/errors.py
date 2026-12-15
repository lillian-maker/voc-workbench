"""Shared ingestion errors without source-row payloads."""


class InputRegistrationError(ValueError):
    """Raised when registered and uploaded object metadata disagree."""


class InputRegistrationNotFound(LookupError):
    """Raised when no tenant-visible durable registration exists."""


class InputIdempotencyConflict(RuntimeError):
    """Raised when one idempotency key is reused for another request."""


class InputNotValidated(LookupError):
    """Raised when an input has no immutable validation snapshot yet."""


class InputHashMismatch(InputRegistrationError):
    """Raised when the observed object digest differs from registration."""


class InputMetadataMismatch(InputRegistrationError):
    """Raised when observed object length or MIME differs from registration."""


class UploadedObjectNotFound(InputRegistrationError):
    """Raised when a registered object has not reached storage."""


class ObjectStorageOperationFailed(RuntimeError):
    """Raised when an object-store operation fails without exposing details."""


class InputParseError(ValueError):
    """Raised when an input object cannot be parsed safely."""


class InputLimitExceeded(InputParseError):
    """Raised before processing input beyond configured service limits."""
