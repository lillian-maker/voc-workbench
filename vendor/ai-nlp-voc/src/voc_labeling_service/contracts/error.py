"""Stable public API error response contracts."""

from .common import StrictFrozenModel


class ErrorDetail(StrictFrozenModel):
    code: str
    message: str
    retryable: bool
    request_id: str


class ErrorResponse(StrictFrozenModel):
    error: ErrorDetail
