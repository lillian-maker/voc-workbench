"""Fail-closed ingestion primitives for third-party VOC files."""

from .errors import InputLimitExceeded, InputParseError, InputRegistrationError

__all__ = [
    "InputLimitExceeded",
    "InputParseError",
    "InputRegistrationError",
]
