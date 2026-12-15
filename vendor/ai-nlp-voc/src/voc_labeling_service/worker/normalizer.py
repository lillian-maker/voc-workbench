"""Closed-set provider payload normalization with evidence validation."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any

from ..contracts.dictionary import DictionaryRelease
from ..contracts.input import CanonicalInputRow
from ..contracts.output import (
    EvidenceMode,
    EvidenceReference,
    Label,
    LabelResult,
    LabelResultStatus,
)
from .models import CandidateLabel, WorkerPolicy


_TOP_LEVEL_FIELDS = frozenset(
    {"labels", "semantic_summary", "needs_manual_review"}
)
_LABEL_FIELDS = frozenset({"tag_id", "confidence", "evidence_span", "reason"})
_SEMANTIC_FIELDS = frozenset(
    {"language_code", "sentiment", "intent", "issue_summary"}
)


class ProviderPayloadInvalid(ValueError):
    """Raised without embedding provider payload content."""


def normalize_provider_payload(
    payload: dict[str, Any],
    row: CanonicalInputRow,
    release: DictionaryRelease,
    *,
    candidates: tuple[CandidateLabel, ...],
    policy: WorkerPolicy,
) -> LabelResult:
    """Return a sanitized result containing only release-owned label metadata."""

    if not isinstance(payload, dict):
        raise ProviderPayloadInvalid("provider payload must be a JSON object")
    missing = _TOP_LEVEL_FIELDS - set(payload)
    if missing:
        raise ProviderPayloadInvalid("provider payload is missing required fields")
    raw_labels = payload.get("labels")
    raw_summary = payload.get("semantic_summary")
    raw_manual_review = payload.get("needs_manual_review")
    if not isinstance(raw_labels, list):
        raise ProviderPayloadInvalid("provider labels must be an array")
    if not isinstance(raw_summary, dict):
        raise ProviderPayloadInvalid("provider semantic_summary must be an object")
    if not isinstance(raw_manual_review, bool):
        raise ProviderPayloadInvalid("provider needs_manual_review must be boolean")

    flags: list[str] = []
    if set(payload) - _TOP_LEVEL_FIELDS:
        _add_flag(flags, "provider_extra_fields")

    release_tags = {tag.tag_id: tag for tag in release.tags}
    candidate_map = {candidate.tag_id: candidate for candidate in candidates}
    accepted: list[Label] = []
    seen: set[str] = set()

    for raw_label in raw_labels:
        if not isinstance(raw_label, dict):
            _add_flag(flags, "label_not_object")
            continue
        if set(raw_label) - _LABEL_FIELDS:
            _add_flag(flags, "label_extra_fields")
        tag_id = _clean(raw_label.get("tag_id"))
        if tag_id in seen:
            _add_flag(flags, "duplicate_emitted_tag_id")
            continue
        seen.add(tag_id)
        candidate = candidate_map.get(tag_id)
        release_tag = release_tags.get(tag_id)
        if candidate is None or release_tag is None:
            _add_flag(flags, "tag_not_in_candidate_set")
            continue

        confidence = _confidence(raw_label.get("confidence"))
        if confidence is None or confidence < policy.confidence_floor:
            _add_flag(flags, "confidence_below_floor")
            continue

        evidence = _clean(raw_label.get("evidence_span"))
        if not _contains_evidence(row.text, evidence):
            _add_flag(flags, "evidence_span_not_found")
            continue

        accepted.append(
            Label(
                tag_id=tag_id,
                canonical_tag_id=candidate.canonical_tag_id,
                display_name=candidate.display_name,
                confidence=round(confidence, 4),
                evidence=EvidenceReference(
                    mode=EvidenceMode.HASH,
                    sha256=hashlib.sha256(evidence.encode("utf-8")).hexdigest(),
                    length=len(evidence),
                ),
                reason_code="candidate_evidence_match",
            )
        )

    accepted.sort(key=lambda label: (
        _is_deprioritized(label.tag_id, policy.deprioritize_tag_id_prefixes),
        -label.confidence,
        label.tag_id,
    ))
    if len(accepted) > policy.max_labels:
        accepted = accepted[: policy.max_labels]
        _add_flag(flags, "max_labels_capped")

    semantic_summary: dict[str, str] = {}
    if set(raw_summary) - _SEMANTIC_FIELDS:
        _add_flag(flags, "semantic_summary_extra_fields")
    for key in _SEMANTIC_FIELDS:
        value = raw_summary.get(key)
        if value is None:
            continue
        if not isinstance(value, str):
            _add_flag(flags, "semantic_summary_invalid_value")
            continue
        semantic_summary[key] = value.strip()[:500]

    needs_review = raw_manual_review or bool(flags)
    status = (
        LabelResultStatus.NEEDS_REVIEW
        if needs_review
        else LabelResultStatus.COMPLETED
    )
    return LabelResult(
        client_row_id=row.client_row_id,
        service_row_id=row.service_row_id,
        status=status,
        labels=tuple(accepted),
        semantic_summary=semantic_summary,
        needs_manual_review=needs_review,
        quality_flags=tuple(flags),
    )


def _is_deprioritized(tag_id: str, prefixes: tuple[str, ...]) -> int:
    return 1 if any(tag_id.startswith(p) for p in prefixes) else 0


def _contains_evidence(text: str, evidence: str) -> bool:
    if not evidence:
        return False
    normalized_text = re.sub(r"\s+", " ", text).casefold()
    normalized_evidence = re.sub(r"\s+", " ", evidence).casefold()
    if normalized_evidence in normalized_text:
        return True
    if len(normalized_text) <= 40:
        text_words = set(re.findall(r"\b\w{3,}\b", normalized_text))
        ev_words = set(re.findall(r"\b\w{3,}\b", normalized_evidence))
        return bool(text_words & ev_words)
    if len(normalized_evidence) >= 20 and normalized_evidence[:20] in normalized_text:
        return True
    return False


def _confidence(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed) or parsed < 0 or parsed > 1:
        return None
    return parsed


def _clean(value: object) -> str:
    return "" if value is None else str(value).strip()


def _add_flag(flags: list[str], value: str) -> None:
    if value not in flags:
        flags.append(value)
