"""Shared strict-model and digest helpers for service contracts."""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class StrictFrozenModel(BaseModel):
    """Base model for immutable boundary objects."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
    )


def normalize_sha256(value: str) -> str:
    """Return a lowercase 64-character SHA-256 digest."""

    if not isinstance(value, str):
        raise TypeError("sha256 must be a string")
    normalized = value.strip().lower()
    if normalized.startswith("sha256:"):
        normalized = normalized.removeprefix("sha256:")
    if not _SHA256_RE.fullmatch(normalized):
        raise ValueError("sha256 must contain exactly 64 hexadecimal characters")
    return normalized
