"""Field selector for VOC tag dictionary prompt enrichment.

Selects high-ROI fields from the tag dictionary to maximize prompt
information density while staying within token budgets.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class FieldPriority(Enum):
    """Priority classification for dictionary fields."""

    CRITICAL = "critical"      # Must include, core identity fields
    HIGH = "high"              # Strongly improve precision
    MEDIUM = "medium"          # Moderate precision improvement
    LOW = "low"                # Marginal improvement, trim first
    EXCLUDE = "exclude"        # Not consumed by LLM prompt


@dataclass(frozen=True)
class FieldSpec:
    """Specification for a single dictionary field."""

    name: str
    display_name: str
    priority: FieldPriority
    estimated_tokens: int
    roi_score: float  # 0.0-1.0, estimated precision improvement
    description: str


# Canonical 15-field selection (40.5% of 37 fields)
# Ordered by ROI descending
DEFAULT_FIELD_SPECS: list[FieldSpec] = [
    FieldSpec(
        name="tag_id",
        display_name="标签ID",
        priority=FieldPriority.CRITICAL,
        estimated_tokens=8,
        roi_score=1.0,
        description="Unique tag identifier, required for output mapping",
    ),
    FieldSpec(
        name="voc_label_en",
        display_name="VOC标签（英文）",
        priority=FieldPriority.CRITICAL,
        estimated_tokens=15,
        roi_score=1.0,
        description="English label name, primary semantic anchor",
    ),
    FieldSpec(
        name="sentiment_polarity",
        display_name="情感极性",
        priority=FieldPriority.CRITICAL,
        estimated_tokens=6,
        roi_score=0.95,
        description="positive/negative/neutral classification",
    ),
    FieldSpec(
        name="tag_definition",
        display_name="标签定义",
        priority=FieldPriority.HIGH,
        estimated_tokens=80,
        roi_score=0.92,
        description="Precise boundary definition, eliminates ambiguity",
    ),
    FieldSpec(
        name="theme",
        display_name="标签主题",
        priority=FieldPriority.HIGH,
        estimated_tokens=12,
        roi_score=0.88,
        description="High-level theme/category for context grouping",
    ),
    FieldSpec(
        name="seed_words_en",
        display_name="英文关键词/典型表达",
        priority=FieldPriority.HIGH,
        estimated_tokens=40,
        roi_score=0.85,
        description="English seed words and typical expressions",
    ),
    FieldSpec(
        name="consumer_phrases",
        display_name="消费者习惯关键词/原话短语",
        priority=FieldPriority.HIGH,
        estimated_tokens=50,
        roi_score=0.83,
        description="Actual consumer phrasing and habitual keywords",
    ),
    FieldSpec(
        name="aipl_node",
        display_name="AIPL节点",
        priority=FieldPriority.HIGH,
        estimated_tokens=8,
        roi_score=0.80,
        description="Awareness/Interest/Purchase/Loyalty funnel stage",
    ),
    FieldSpec(
        name="applicable_product_lines",
        display_name="适用产品品线",
        priority=FieldPriority.MEDIUM,
        estimated_tokens=25,
        roi_score=0.65,
        description="Product lines where tag applies",
    ),
    FieldSpec(
        name="applicable_voc_channels",
        display_name="适用VOC载体",
        priority=FieldPriority.MEDIUM,
        estimated_tokens=20,
        roi_score=0.60,
        description="VOC channels (review, Q&A, CS, social, etc.)",
    ),
    FieldSpec(
        name="tag_level",
        display_name="标签层级",
        priority=FieldPriority.MEDIUM,
        estimated_tokens=5,
        roi_score=0.55,
        description="L1/L2/L3 hierarchy level",
    ),
    FieldSpec(
        name="parent_tag_id",
        display_name="父标签ID",
        priority=FieldPriority.MEDIUM,
        estimated_tokens=8,
        roi_score=0.50,
        description="Parent tag for hierarchical context",
    ),
    FieldSpec(
        name="semantic_similar_tags",
        display_name="语义相似标签",
        priority=FieldPriority.MEDIUM,
        estimated_tokens=30,
        roi_score=0.45,
        description="Semantically similar tags for disambiguation",
    ),
    FieldSpec(
        name="example_sentences",
        display_name="例句",
        priority=FieldPriority.MEDIUM,
        estimated_tokens=60,
        roi_score=0.40,
        description="Annotated example sentences",
    ),
    FieldSpec(
        name="exclusion_criteria",
        display_name="排除标准",
        priority=FieldPriority.MEDIUM,
        estimated_tokens=40,
        roi_score=0.38,
        description="What does NOT qualify for this tag",
    ),
]

# Mapping from internal name to spec for O(1) lookup
_FIELD_SPEC_MAP: dict[str, FieldSpec] = {f.name: f for f in DEFAULT_FIELD_SPECS}


def get_field_spec(field_name: str) -> FieldSpec | None:
    """Return FieldSpec by internal name, or None if not found."""
    return _FIELD_SPEC_MAP.get(field_name)


def select_fields_for_tier(tier: int) -> list[FieldSpec]:
    """Return field specs appropriate for the given tier.

    Tier 1: Full enrichment (all 15 fields)
    Tier 2: Standard (12 fields, trim examples + exclusion)
    Tier 3: Minimal (8 fields, keep only critical + high)
    Tier 4: Compact (4 fields, backward-compatible basic set)
    """
    if tier == 1:
        return list(DEFAULT_FIELD_SPECS)
    if tier == 2:
        return [f for f in DEFAULT_FIELD_SPECS if f.priority in (
            FieldPriority.CRITICAL, FieldPriority.HIGH, FieldPriority.MEDIUM
        ) and f.name not in ("example_sentences", "exclusion_criteria")]
    if tier == 3:
        return [f for f in DEFAULT_FIELD_SPECS if f.priority in (
            FieldPriority.CRITICAL, FieldPriority.HIGH
        )]
    if tier == 4:
        return [f for f in DEFAULT_FIELD_SPECS if f.name in (
            "tag_id", "voc_label_en", "sentiment_polarity", "tag_level"
        )]
    raise ValueError(f"Invalid tier: {tier}. Expected 1-4.")


def estimate_prompt_tokens(fields: list[FieldSpec], tag_count: int) -> int:
    """Estimate total prompt tokens for given fields and tag count.

    Uses a simple heuristic: per-field overhead + tag_count * avg_tokens.
    """
    base_overhead = 200  # System prompt, instructions, formatting
    per_tag_overhead = 10  # Delimiters, newlines
    field_tokens = sum(f.estimated_tokens for f in fields)
    return base_overhead + tag_count * (per_tag_overhead + field_tokens)


def compute_coverage_ratio(selected_fields: list[FieldSpec], total_fields: int = 37) -> float:
    """Compute field coverage ratio against total dictionary fields."""
    return len(selected_fields) / total_fields
