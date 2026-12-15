"""Deterministic PII policy and spreadsheet formula neutralization."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Any

from voc_dictionary.pii import is_luhn_valid

from ..contracts.common import StrictFrozenModel
from ..contracts.input import CanonicalInputRow


_EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?![A-Za-z0-9._%+-])"
)
_PHONE_RE = re.compile(
    r"(?<!\d)(?:"
    r"\+[1-9]\d{7,14}|"
    r"(?:86)?1[3-9]\d{9}|"
    r"[2-9]\d{2}[2-9]\d{6}|"
    r"(?:\+?\d{1,3}[ .-]?)?(?:\(\d{2,4}\)|\d{2,4})"
    r"[ .-]?\d{3,4}[ .-]?\d{3,4}"
    r")(?!\d)"
)
_GOVERNMENT_ID_RE = re.compile(
    r"(?<!\d)(?!(?:000|666|9\d\d)-)(?:\d{3})-(?!00)(?:\d{2})-(?!0000)(?:\d{4})(?!\d)"
)
_PAYMENT_CARD_CANDIDATE_RE = re.compile(
    r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)"
)
_FORMULA_PREFIX_RE = re.compile(r"^[\t\r ]*[=+\-@]")


class PiiMode(StrEnum):
    MASK = "mask"
    REJECT = "reject"


class PiiPolicy(StrictFrozenModel):
    mode: PiiMode = PiiMode.REJECT


class PiiDetectedError(ValueError):
    """Raised without embedding the source text."""


def escape_csv_formula(value: Any) -> Any:
    """Neutralize spreadsheet formulas while leaving non-strings unchanged."""

    if isinstance(value, str) and _FORMULA_PREFIX_RE.match(value):
        return "'" + value
    return value


def detect_pii_categories(text: str) -> tuple[str, ...]:
    """Return category names only; never retain or echo matched source values."""
    detected: list[str] = []
    government_id_detected = _GOVERNMENT_ID_RE.search(text) is not None
    payment_card_detected = any(
        _is_luhn_valid(match.group(0))
        for match in _PAYMENT_CARD_CANDIDATE_RE.finditer(text)
    )
    phone_candidate_text = _GOVERNMENT_ID_RE.sub("", text)
    phone_candidate_text = _PAYMENT_CARD_CANDIDATE_RE.sub(
        _mask_payment_card,
        phone_candidate_text,
    )
    if _EMAIL_RE.search(text):
        detected.append("email")
    if _PHONE_RE.search(phone_candidate_text):
        detected.append("phone")
    if government_id_detected:
        detected.append("government_id")
    if payment_card_detected:
        detected.append("payment_card")
    return tuple(detected)


def mask_pii_text(text: str) -> str:
    """Mask common structured PII before text can enter a provider prompt."""
    sanitized = _PAYMENT_CARD_CANDIDATE_RE.sub(_mask_payment_card, text)
    sanitized = _GOVERNMENT_ID_RE.sub("[REDACTED_GOVERNMENT_ID]", sanitized)
    sanitized = _EMAIL_RE.sub("[REDACTED_EMAIL]", sanitized)
    return _PHONE_RE.sub("[REDACTED_PHONE]", sanitized)


def _is_luhn_valid(value: str) -> bool:
    """Compatibility wrapper around the shared checksum primitive."""

    return is_luhn_valid(value)


def _mask_payment_card(match: re.Match[str]) -> str:
    return "[REDACTED_PAYMENT_CARD]" if _is_luhn_valid(match.group(0)) else match.group(0)


def apply_pii_policy(
    row: CanonicalInputRow,
    policy: PiiPolicy,
) -> CanonicalInputRow:
    """Apply deterministic masking or reject a row before provider processing."""

    detected = detect_pii_categories(row.text)

    if not detected:
        return row
    if policy.mode is PiiMode.REJECT:
        raise PiiDetectedError("PII detected: " + ", ".join(detected))

    values = row.model_dump()
    values["text"] = mask_pii_text(row.text)
    return CanonicalInputRow.model_validate(values)
