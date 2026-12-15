"""Shared five-level NPS rules and fail-closed provenance resolution."""
from __future__ import annotations

from collections.abc import Mapping, Sequence


VALID_SENTIMENTS = ("强烈推荐", "喜欢", "一般", "不喜欢", "强烈不推荐")

INTENSITY_SCORE: dict[str, float] = {
    "strong_promoter": 2.0,
    "mild_promoter": 1.0,
    "neutral": 0.0,
    "mild_detractor": -1.0,
    "strong_detractor": -2.0,
}

# tag_nature values whose rows must NOT contribute to NPS aggregation.
#
# Rationale: NPS is derived from concrete problem tags.  Generic praise
# (``positive_praise`` / ``negative_praise``) carries no problem signal, and
# brand entities (``entity``, the ``L0-BRD-*`` rows) are a *dimension* rather
# than a consumer complaint -- their sentiment belongs to the dedicated brand
# fields, not to the NPS score.
#
# Behaviour change (Owner-authorised 2026-09-24): adding ``entity`` removes the
# 18 brand rows from NPS aggregation.  Until v7.5.1 those rows were
# ``tag_nature=problem``, so this deliberately changes NPS output for any
# document that selected a brand row.
#
# This set MUST stay equal to
# ``voc_dictionary.candidate_selector.EXCLUDED_TAG_NATURES`` (both express "not
# an attribution tag").  It is duplicated rather than imported to keep this
# low-level module free of a dependency on the selector; equality is enforced by
# ``tests/test_voc_v75_1_nps_entity_exclusion.py``.
NON_ATTRIBUTION_NATURES = frozenset(
    {"positive_praise", "negative_praise", "entity"}
)


class NpsResolutionError(RuntimeError):
    """Neither tag evidence nor a schema-valid provider value can resolve NPS."""


def compute_nps_from_tags(
    tag_ids: Sequence[str],
    tag_dict: Mapping[str, Mapping[str, object]],
) -> str:
    """Aggregate valid tag sentiment intensities into the stable five-level enum."""

    if not tag_ids:
        return "一般"

    scores: list[float] = []
    has_strong_negative = False
    has_strong_positive = False
    seen_tag_names: set[str] = set()

    for tag_id in tag_ids:
        tag = tag_dict.get(tag_id)
        if tag is None:
            continue
        if str(tag.get("tag_nature", "")) in NON_ATTRIBUTION_NATURES:
            # 业务反馈归集的纯泛化评价标签不参与问题标签的 NPS 聚合；
            # 整体情感由 provider overall_sentiment 承载。
            continue
        name_cn = str(tag.get("name_cn", "") or "")
        if name_cn and name_cn in seen_tag_names:
            continue
        if name_cn:
            seen_tag_names.add(name_cn)
        intensity = str(tag.get("sentiment_intensity", "neutral") or "neutral")
        score = INTENSITY_SCORE.get(intensity, 0.0)
        scores.append(score)
        has_strong_negative = has_strong_negative or score <= -2.0
        has_strong_positive = has_strong_positive or score >= 2.0

    if not scores:
        return "一般"

    average = sum(scores) / len(scores)
    if has_strong_negative:
        return "强烈不推荐" if average <= -1.0 else "不喜欢"
    if has_strong_positive:
        return "强烈推荐" if average >= 1.5 else "喜欢"
    if average >= 0.5:
        return "喜欢"
    if average > -0.5:
        return "一般"
    if average >= -1.5:
        return "不喜欢"
    return "强烈不推荐"


def resolve_nps_with_provenance(
    tag_ids: Sequence[str],
    tag_dict: Mapping[str, Mapping[str, object]],
    *,
    provider_value: str | None,
) -> tuple[str, str]:
    """Prefer complete local tag evidence; otherwise accept one valid provider enum."""

    intensities = {
        str(tag_dict[tag_id].get("sentiment_intensity", "") or "")
        for tag_id in tag_ids
        if tag_id in tag_dict
    }
    if intensities and intensities.issubset(INTENSITY_SCORE):
        return compute_nps_from_tags(tag_ids, tag_dict), "tag_rule_v1"
    if provider_value in VALID_SENTIMENTS:
        return str(provider_value), "provider_direct"
    raise NpsResolutionError("nps_source_missing")
