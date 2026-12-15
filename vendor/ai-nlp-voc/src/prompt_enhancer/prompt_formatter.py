"""Prompt formatter for VOC tag dictionary enrichment.

Generates structured LLM prompts from tag dictionary entries
using multiple output formats (compact, enriched, experimental).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

from prompt_enhancer.field_selector import FieldSpec


class PromptVersion(Enum):
    """Supported prompt format versions."""

    V1_COMPACT = "v1"       # Original pipe-separated compact format
    V2_ENRICHED = "v2"      # Enriched format with 15 fields
    V3_EXPERIMENTAL = "v3"  # Experimental: RAG-augmented + chain-of-thought


@dataclass
class TagRecord:
    """Normalized tag record from dictionary."""

    tag_id: str
    voc_label_en: str = ""
    sentiment_polarity: str = ""
    tag_definition: str = ""
    theme: str = ""
    seed_words_en: str = ""
    consumer_phrases: str = ""
    aipl_node: str = ""
    applicable_product_lines: str = ""
    applicable_voc_channels: str = ""
    tag_level: str = ""
    parent_tag_id: str = ""
    semantic_similar_tags: str = ""
    example_sentences: str = ""
    exclusion_criteria: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TagRecord":
        """Create TagRecord from raw dictionary row."""
        return cls(
            tag_id=str(data.get("标签ID", data.get("tag_id", ""))),
            voc_label_en=str(data.get("VOC标签（英文）", data.get("voc_label_en", ""))),
            sentiment_polarity=str(data.get("情感极性", data.get("sentiment_polarity", ""))),
            tag_definition=str(data.get("标签定义", data.get("tag_definition", ""))),
            theme=str(data.get("标签主题", data.get("theme", ""))),
            seed_words_en=str(data.get("英文关键词/典型表达", data.get("seed_words_en", ""))),
            consumer_phrases=str(data.get("消费者习惯关键词/原话短语", data.get("consumer_phrases", ""))),
            aipl_node=str(data.get("AIPL节点", data.get("aipl_node", ""))),
            applicable_product_lines=str(data.get("适用产品品线", data.get("applicable_product_lines", ""))),
            applicable_voc_channels=str(data.get("适用VOC载体", data.get("applicable_voc_channels", ""))),
            tag_level=str(data.get("标签层级", data.get("tag_level", ""))),
            parent_tag_id=str(data.get("父标签ID", data.get("parent_tag_id", ""))),
            semantic_similar_tags=str(data.get("语义相似标签", data.get("semantic_similar_tags", ""))),
            example_sentences=str(data.get("例句", data.get("example_sentences", ""))),
            exclusion_criteria=str(data.get("排除标准", data.get("exclusion_criteria", ""))),
        )


class PromptFormatter:
    """Formats tag records into LLM-ready prompt strings."""

    # Field name mapping: internal -> display
    _FIELD_DISPLAY_NAMES: dict[str, str] = {
        "tag_id": "ID",
        "voc_label_en": "Label",
        "sentiment_polarity": "Sentiment",
        "tag_definition": "Definition",
        "theme": "Theme",
        "seed_words_en": "SeedWords",
        "consumer_phrases": "ConsumerPhrases",
        "aipl_node": "AIPL",
        "applicable_product_lines": "Products",
        "applicable_voc_channels": "Channels",
        "tag_level": "Level",
        "parent_tag_id": "Parent",
        "semantic_similar_tags": "SimilarTags",
        "example_sentences": "Examples",
        "exclusion_criteria": "Exclude",
    }

    def __init__(self, version: PromptVersion = PromptVersion.V2_ENRICHED) -> None:
        self.version = version

    def format_tag(
        self,
        record: TagRecord,
        fields: list[FieldSpec],
    ) -> str:
        """Format a single tag record according to version."""
        if self.version == PromptVersion.V1_COMPACT:
            return self._format_compact(record)
        if self.version == PromptVersion.V2_ENRICHED:
            return self._format_enriched(record, fields)
        if self.version == PromptVersion.V3_EXPERIMENTAL:
            return self._format_experimental(record, fields)
        raise ValueError(f"Unknown prompt version: {self.version}")

    def _format_compact(self, record: TagRecord) -> str:
        """V1: Compact pipe-separated format (backward compatible)."""
        return (
            f"{record.tag_id}|"
            f"{record.voc_label_en}|"
            f"{record.sentiment_polarity}|"
            f"{record.tag_level}"
        )

    def _format_enriched(
        self,
        record: TagRecord,
        fields: list[FieldSpec],
    ) -> str:
        """V2: Enriched multi-field format."""
        parts: list[str] = []
        for field in fields:
            value = getattr(record, field.name, "")
            display = self._FIELD_DISPLAY_NAMES.get(field.name, field.name)
            parts.append(f"{display}={value}")
        return "; ".join(parts)

    def _format_experimental(
        self,
        record: TagRecord,
        fields: list[FieldSpec],
    ) -> str:
        """V3: Experimental format with chain-of-thought hints."""
        base = self._format_enriched(record, fields)
        cot_hints = self._generate_cot_hints(record)
        return f"{base}\n[COT_HINTS]{cot_hints}[/COT_HINTS]"

    def _generate_cot_hints(self, record: TagRecord) -> str:
        """Generate chain-of-thought hints for v3."""
        hints: list[str] = []
        if record.exclusion_criteria:
            hints.append(f"NOT: {record.exclusion_criteria}")
        if record.semantic_similar_tags:
            hints.append(f"DISTINGUISH: {record.semantic_similar_tags}")
        if record.example_sentences:
            hints.append(f"EXAMPLES: {record.example_sentences}")
        return " | ".join(hints) if hints else ""

    def format_system_prompt(
        self,
        tags: list[TagRecord],
        fields: list[FieldSpec],
        task_description: str = "",
        safety_tags: list[TagRecord] | None = None,
        safety_fields: list[FieldSpec] | None = None,
    ) -> str:
        """Format complete system prompt with all tags.

        Supports dual-zone rendering: regular tags use budget-tier fields,
        safety-critical tags always use full tier-1 fields regardless of
        global budget constraints.
        """
        header = self._build_header(fields, task_description)
        body_parts: list[str] = []

        # Regular tags with budget-tier fields
        if tags:
            body_parts.append("\n".join(self.format_tag(t, fields) for t in tags))

        # Safety-critical tags with full tier-1 fields
        if safety_tags and safety_fields:
            safety_header = "=== SAFETY-CRITICAL TAGS (Full Definitions) ==="
            safety_body = "\n".join(
                self.format_tag(t, safety_fields) for t in safety_tags
            )
            body_parts.append(f"{safety_header}\n{safety_body}")

        body = "\n\n".join(body_parts)
        all_valid_ids = [t.tag_id for t in tags]
        if safety_tags:
            all_valid_ids.extend([t.tag_id for t in safety_tags])
        footer = self._build_footer(valid_tag_ids=all_valid_ids)
        return f"{header}\n\n{body}\n\n{footer}"

    def _build_header(
        self,
        fields: list[FieldSpec],
        task_description: str,
    ) -> str:
        """Build prompt header with instructions."""
        if self.version == PromptVersion.V1_COMPACT:
            return (
                "You are a VOC tag labeling assistant. "
                "Tags are formatted as ID|Label|Sentiment|Level. "
                f"{task_description}"
            )

        field_descriptions = ", ".join(
            f"{self._FIELD_DISPLAY_NAMES.get(f.name, f.name)}"
            for f in fields
        )
        return (
            "You are a VOC (Voice of Customer) tag labeling assistant. "
            "Classify customer feedback using the tag dictionary below. "
            f"Available fields: {field_descriptions}. "
            "Use Definition and SeedWords for boundary judgment. "
            "Use ConsumerPhrases to match actual customer language. "
            "The review text may be in any language (English, Spanish, Chinese, etc.); "
            "match its meaning against the English tag definitions. "
            f"{task_description}"
        )

    def _build_footer(self, valid_tag_ids: list[str] | None = None) -> str:
        """Build prompt footer with output instructions and closed-set constraint."""
        if self.version == PromptVersion.V1_COMPACT:
            return "Output: tag_id,confidence"

        closed_set = (
            "\nCLOSED-SET CONSTRAINT: You may ONLY select tag IDs from the dictionary above. "
            "Do NOT invent, abbreviate, or modify tag IDs. "
            "If uncertain, return an empty tags array. "
            "Valid tag ID prefixes: L0-, L1-, L2-."
        )
        if valid_tag_ids and len(valid_tag_ids) <= 200:
            # Include explicit whitelist for small sets (<200 tags)
            tag_list = ", ".join(valid_tag_ids)
            closed_set += f"\nValid tag IDs: {tag_list}"

        return (
            "Output format: tag_id,confidence(0.0-1.0),reasoning_brief\n"
            "Rules: One tag per line. Confidence ≥ 0.7 required. "
            "If no tag matches, output: NONE"
            + closed_set
        )
