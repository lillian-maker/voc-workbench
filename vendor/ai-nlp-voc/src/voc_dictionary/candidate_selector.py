"""Deterministic local candidate retrieval for VOC v6.5+ dictionaries."""
from __future__ import annotations

import json
import math
import re
import unicodedata
from dataclasses import dataclass
from typing import Iterable, Mapping


_WORD_RE = re.compile(r"[a-z0-9][a-z0-9+._/-]*|[\u3400-\u9fff]+")
_PRIORITY_BONUS = {"P0": 0.30, "P1": 0.20, "P2": 0.10}

# 全局兜底桶：仅由输出层在主题候选为空时按整体情感写入，不参与主题候选竞争。
FALLBACK_BUCKET_TAG_IDS = frozenset({"L0-GEN-235", "L0-GEN-236"})

# tag_nature values that are NOT attribution candidates.  Single source of truth
# for the "eligible nature" contract: the API2 selector, the API2 prompt tag list
# and the batch closed-set filter must all use it.  Expressing eligibility as an
# explicit exclusion set (instead of `== "problem"`) is what lets a dictionary
# revision re-label positive-polarity rows as ``positive_theme`` while keeping
# them eligible -- the basis of the v7.6 D1 decision.
#
# ``entity`` covers non-attribution brand entities (``L0-BRD-*``); those rows are
# already excluded by the ``L0-BRD-`` prefix rule, so listing the nature here is
# defence-in-depth rather than a behaviour change.
#
# NOTE: ``voc_dictionary.sentiment.NON_ATTRIBUTION_NATURES`` (the NPS skip set)
# is intentionally kept equal to this set, and equality is asserted by
# ``tests/test_voc_v75_1_nps_entity_exclusion.py``.  ``entity`` was added to both
# on 2026-09-24 with Owner authorisation; that is a deliberate NPS behaviour
# change for the 18 brand rows, not a side effect of the candidate refactor.
EXCLUDED_TAG_NATURES = frozenset({"positive_praise", "negative_praise", "entity"})


def _normalize(value: object) -> str:
    return " ".join(
        unicodedata.normalize("NFKC", str(value or "")).casefold().split()
    )


def _tokens(value: object) -> frozenset[str]:
    return frozenset(_WORD_RE.findall(_normalize(value)))


def _string_list(value: object) -> tuple[str, ...]:
    if isinstance(value, (list, tuple)):
        raw = value
    else:
        text = str(value or "").strip()
        if not text:
            return ()
        try:
            decoded = json.loads(text)
        except json.JSONDecodeError:
            raw = re.split(r"[;|\n]", text)
        else:
            raw = decoded if isinstance(decoded, list) else [decoded]
    seen: set[str] = set()
    result: list[str] = []
    for item in raw:
        normalized = _normalize(item).strip(" .,:;|/\t")
        if len(normalized) < 2 or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return tuple(result)


@dataclass(frozen=True, slots=True)
class _IndexedTag:
    tag_id: str
    name_cn: str
    name_en: str
    definition: str
    tag_scope: str
    category: str
    priority: str
    risk_level: str
    sentiment: str
    sentiment_intensity: str
    trigger_must_have: str
    trigger_must_not_have: str
    confidence_floor: float
    keywords: tuple[str, ...]
    consumer_phrases: tuple[str, ...]
    semantic_tokens: frozenset[str]
    raw: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class SelectedCandidate:
    tag_id: str
    name_cn: str
    name_en: str
    definition: str
    tag_scope: str
    category: str
    sentiment: str
    sentiment_intensity: str
    trigger_must_have: str
    trigger_must_not_have: str
    confidence_floor: float
    score: float
    matched_evidence: tuple[str, ...]

    def prompt_card(self) -> dict[str, object]:
        return {
            "tag_id": self.tag_id,
            "name_cn": self.name_cn,
            "name_en": self.name_en,
            "definition": self.definition,
            "scope": self.tag_scope,
            "category": self.category,
            "sentiment": self.sentiment,
            "sentiment_intensity": self.sentiment_intensity,
            "matched_evidence": list(self.matched_evidence),
            "trigger_must_have": self.trigger_must_have,
            "trigger_must_not_have": self.trigger_must_not_have,
            "confidence_floor": self.confidence_floor,
        }

    def compact_prompt_card(self) -> dict[str, object]:
        """Return the bounded provider card used by latency/token gates.

        The complete source row remains available locally through ``raw`` on the
        selector index. Provider prompts receive only the evidence required to
        decide this candidate, with deterministic field bounds so one verbose
        dictionary row cannot dominate the request.
        """

        def bounded(value: str, limit: int) -> str:
            normalized = " ".join(value.split())
            return normalized if len(normalized) <= limit else normalized[: limit - 1] + "…"

        return {
            "tag_id": self.tag_id,
            "cn": bounded(self.name_cn, 28),
            "en": bounded(self.name_en, 44),
            "definition": bounded(self.definition, 72),
            "evidence": [bounded(item, 32) for item in self.matched_evidence[:3]],
            "must": bounded(self.trigger_must_have, 56),
            "must_not": bounded(self.trigger_must_not_have, 56),
            "floor": self.confidence_floor,
        }

    def prompt_line(self) -> str:
        """Serialize a token-bounded rich card for the provider prompt."""

        def bounded(value: str, limit: int) -> str:
            normalized = " ".join(value.replace("|", "/").split())
            return normalized if len(normalized) <= limit else normalized[:limit] + "…"

        evidence = ",".join(bounded(item, 16) for item in self.matched_evidence[:2])
        return (
            f"{self.tag_id}|name={bounded(self.name_cn, 12)}"
            f"|definition={bounded(self.definition, 16)}"
            f"|evidence={evidence or '-'}"
            f"|must={bounded(self.trigger_must_have, 14)}"
            f"|must_not={bounded(self.trigger_must_not_have, 14)}"
            f"|floor={self.confidence_floor:.2f}"
        )


class CandidateSelector:
    """Rank an immutable eligible closed set without provider or network access."""

    def __init__(self, rows: Iterable[Mapping[str, str]]) -> None:
        indexed: list[_IndexedTag] = []
        seen: set[str] = set()
        for row in rows:
            tag_id = str(row.get("tag_id", "")).strip()
            if (
                not tag_id
                or tag_id in seen
                or tag_id in FALLBACK_BUCKET_TAG_IDS
                or str(row.get("tag_status", "")) not in {"active", "low_freq"}
                or tag_id.startswith("L0-BRD-")
                or str(row.get("tag_nature", "")) in EXCLUDED_TAG_NATURES
            ):
                continue
            seen.add(tag_id)
            keywords = _string_list(row.get("keywords_en"))
            consumer_phrases = _string_list(row.get("consumer_phrases"))
            definition = str(row.get("definition", "")).strip()
            name_cn = str(row.get("name_cn", "")).strip()
            name_en = str(row.get("name_en", "")).strip()
            try:
                floor = float(row.get("trigger_confidence_floor", "0.7") or 0.7)
            except (TypeError, ValueError):
                floor = 0.7
            if not math.isfinite(floor):
                floor = 0.7
            indexed.append(
                _IndexedTag(
                    tag_id=tag_id,
                    name_cn=name_cn,
                    name_en=name_en,
                    definition=definition,
                    tag_scope=str(row.get("tag_scope", "")).strip(),
                    category=str(row.get("voc_category", "")).strip(),
                    priority=str(row.get("default_priority", "P2")).strip(),
                    risk_level=str(row.get("risk_level", "")).strip(),
                    sentiment=str(row.get("sentiment", "中性")).strip(),
                    sentiment_intensity=str(
                        row.get("sentiment_intensity", "neutral") or "neutral"
                    ).strip(),
                    trigger_must_have=str(
                        row.get("trigger_must_have", "") or ""
                    ).strip(),
                    trigger_must_not_have=str(
                        row.get("trigger_must_not_have", "") or ""
                    ).strip(),
                    confidence_floor=min(1.0, max(0.0, floor)),
                    keywords=keywords,
                    consumer_phrases=consumer_phrases,
                    semantic_tokens=_tokens(
                        " ".join((name_cn, name_en, definition, *keywords))
                    ),
                    raw=dict(row),
                )
            )
        if not indexed:
            raise ValueError("candidate_selector_has_no_eligible_tags")
        self._tags = tuple(sorted(indexed, key=lambda tag: tag.tag_id))

    @property
    def eligible_tag_ids(self) -> tuple[str, ...]:
        return tuple(tag.tag_id for tag in self._tags)

    def select(self, text: str, *, k: int) -> tuple[SelectedCandidate, ...]:
        if k < 1:
            raise ValueError("candidate_k_must_be_positive")
        normalized = _normalize(text)
        if not normalized:
            raise ValueError("candidate_text_must_not_be_blank")
        text_tokens = _tokens(normalized)
        ranked: list[tuple[float, _IndexedTag, tuple[str, ...]]] = []
        for tag in self._tags:
            evidence: list[str] = []
            score = _PRIORITY_BONUS.get(tag.priority, 0.0)
            for phrase in tag.keywords:
                if phrase in normalized:
                    score += 4.0
                    if len(evidence) < 5:
                        evidence.append(phrase)
            for phrase in tag.consumer_phrases:
                if len(phrase) <= 160 and phrase in normalized:
                    score += 5.0
                    if len(evidence) < 5:
                        evidence.append(phrase)
            for name in (_normalize(tag.name_en), _normalize(tag.name_cn)):
                if len(name) >= 2 and name in normalized:
                    score += 6.0
                    if len(evidence) < 5:
                        evidence.append(name)
            overlap = len(text_tokens & tag.semantic_tokens)
            if overlap:
                score += min(3.0, overlap * 0.45)
            if tag.risk_level.casefold() == "high":
                score += 0.05
            ranked.append((score, tag, tuple(dict.fromkeys(evidence))))
        ranked.sort(key=lambda item: (-item[0], item[1].tag_id))
        selected: list[SelectedCandidate] = []
        for score, tag, evidence in ranked[: min(k, len(ranked))]:
            selected.append(
                SelectedCandidate(
                    tag_id=tag.tag_id,
                    name_cn=tag.name_cn,
                    name_en=tag.name_en,
                    definition=tag.definition,
                    tag_scope=tag.tag_scope,
                    category=tag.category,
                    sentiment=tag.sentiment,
                    sentiment_intensity=tag.sentiment_intensity,
                    trigger_must_have=tag.trigger_must_have,
                    trigger_must_not_have=tag.trigger_must_not_have,
                    confidence_floor=tag.confidence_floor,
                    score=round(score, 4),
                    matched_evidence=evidence,
                )
            )
        return tuple(selected)

    def render_prompt_cards(self, text: str, *, k: int) -> str:
        return "\n".join(
            candidate.prompt_line() for candidate in self.select(text, k=k)
        )

    def estimate_prompt_tokens(self, text: str, *, k: int) -> int:
        # Deterministic, dependency-free conservative approximation for local gates.
        rendered = self.render_prompt_cards(text, k=k)
        return max(1, math.ceil(len(rendered.encode("utf-8")) / 3.2))
