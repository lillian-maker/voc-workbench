"""Prompt Enhancer for VOC Auto-Tagging.

Enriches LLM prompts with high-ROI fields from the tag dictionary,
supports tiered loading based on tag quality, and manages token budgets.

Usage:
    from prompt_enhancer import PromptEnhancer, PromptVersion

    enhancer = PromptEnhancer(version=PromptVersion.V2_ENRICHED)
    system_prompt = enhancer.build_system_prompt(tag_records)
"""

from __future__ import annotations

from typing import Any

from prompt_enhancer.field_selector import (
    DEFAULT_FIELD_SPECS,
    FieldPriority,
    FieldSpec,
    compute_coverage_ratio,
    estimate_prompt_tokens,
    get_field_spec,
    select_fields_for_tier,
)
from prompt_enhancer.prompt_formatter import (
    PromptFormatter,
    PromptVersion,
    TagRecord,
)
from prompt_enhancer.tiered_loader import (
    AuditStatus,
    TieredLoader,
    TieredTag,
)
from prompt_enhancer.token_budget_manager import (
    BudgetResult,
    TokenBudgetManager,
)

PRODUCT_LINE_CHOICES: list[str] = [
    "通用",
    "吸奶器",
    "内衣服饰",
    "家居家纺",
    "母婴综合护理",
    "喂养电器",
    "智能母婴电器",
]

SENTIMENT_CHOICES: list[str] = ["positive", "negative", "neutral"]

# 58 historical hit tags that would be excluded by tier 4 rule after score normalization.
# These tags must be protected until audit_status + rationality_score are backfilled.
HISTORICAL_HIT_TAGS: list[str] = [
    "TAG_L2_001", "TAG_P1_020", "TAG_L1_213", "TAG_P2_035", "TAG_L1_214",
    "TAG_P2_030", "TAG_P2_034", "TAG_L1_065", "TAG_L1_110", "TAG_L1_109",
    "TAG_L1_066", "TAG_L1_166", "TAG_L1_165", "TAG_L1_031", "TAG_L1_039",
    "TAG_L1_218", "TAG_L1_035", "TAG_L1_179", "TAG_L1_154", "TAG_L1_156",
    "TAG_P2_028", "TAG_L1_219", "TAG_L1_049", "TAG_P1_006", "TAG_L1_163",
    "TAG_L1_164", "TAG_L1_101", "TAG_P1_004", "TAG_L1_056", "TAG_L1_112",
    "TAG_L1_014", "TAG_L1_211", "TAG_L1_222", "TAG_L1_223", "TAG_P2_050",
    "TAG_L1_071", "TAG_L1_010", "TAG_P1_003", "TAG_P1_005", "TAG_L1_050",
    "TAG_L1_051", "TAG_L1_053", "TAG_L1_059", "TAG_L1_064", "TAG_L1_150",
    "TAG_L1_176", "TAG_L1_115", "TAG_L1_116", "TAG_L1_117", "TAG_L1_145",
    "TAG_L1_113", "TAG_L1_114", "TAG_L1_119", "TAG_L1_120", "TAG_L1_121",
    "TAG_L1_124", "TAG_L1_125", "TAG_L1_158",
]

# Safety-critical tags: must never drop below tier 1 (15 fields).
# Covers burn, overheat, electric shock, allergy, leakage, breakage, etc.
# Source: @ComplianceRisk review + @EcomOps safety sample supplement.
SAFETY_CRITICAL_TAGS: list[str] = [
    "TAG_L1_035",   # 烧焦
    "TAG_L1_039",   # 烧焦-非安规问题
    "TAG_L1_049",   # 过热
    "TAG_L1_014",   # 充电口烧焦
    "TAG_L1_059",   # 烧焦-气味
    "TAG_L1_031",   # 配件破损/断裂
    "TAG_L1_219",   # 刺激过敏
    "TAG_L1_051",   # 皮肤刺激/过敏
    "TAG_L1_158",   # 皮肤刺激/过敏
    "TAG_L1_222",   # 漏水
    "TAG_L1_121",   # 故障-电子头
    "TAG_L1_120",   # 故障-泵头
    "TAG_L1_211",   # 清洗死角多
    "TAG_L1_228",   # 破损/碎裂/开裂
    "TAG_L1_031A",  # 电机不转/无法启动
]

__all__ = [
    "PromptEnhancer",
    "PromptVersion",
    "TagRecord",
    "TieredLoader",
    "TieredTag",
    "TokenBudgetManager",
    "BudgetResult",
    "FieldSpec",
    "FieldPriority",
    "PRODUCT_LINE_CHOICES",
    "SENTIMENT_CHOICES",
    "AuditStatus",
    "DEFAULT_FIELD_SPECS",
    "get_field_spec",
    "select_fields_for_tier",
    "estimate_prompt_tokens",
    "compute_coverage_ratio",
]


class PromptEnhancer:
    """Main entry point for prompt enrichment.

    Orchestrates tiered loading, field selection, token budgeting,
    and prompt formatting into a single call.
    """

    def __init__(
        self,
        version: PromptVersion = PromptVersion.V2_ENRICHED,
        max_prompt_tokens: int = 30_000,
        token_reserve: int = 2_000,
        preferred_tier: int = 1,
        protect_historical_tags: list[str] | None = None,
        safety_critical_tags: list[str] | None = None,
    ) -> None:
        self.version = version
        self.preferred_tier = preferred_tier
        self.safety_critical_tags = set(safety_critical_tags or [])
        self.budget_manager = TokenBudgetManager(
            max_prompt_tokens=max_prompt_tokens,
            token_reserve=token_reserve,
        )
        self.tiered_loader = TieredLoader(
            budget_manager=self.budget_manager,
            protect_historical_tags=protect_historical_tags,
            safety_critical_tags=safety_critical_tags,
        )
        self.formatter = PromptFormatter(version=version)

    def filter_tags_for_review(
        self,
        tag_records: list[dict[str, Any]],
        product_line: str | None = None,
        sentiment: str | None = None,
    ) -> list[dict[str, Any]]:
        """Pre-filter tags by product line and sentiment relevance.

        Reduces tag count per review so enriched prompts can use
        higher-tier field sets without exceeding token budget.

        Fallback: if product_line is a channel name (e.g. trustpilot,
        zendesk) that matches no tag's applicable_products, filter to
        universal tags only (适用产品品线 contains "通用" or empty)
        instead of returning all 604 tags, which crushes token budget.
        """
        if not product_line and not sentiment:
            return tag_records

        # Detect channel-name product_line that would filter out everything
        channel_fallback = False
        if product_line:
            all_applicable = ""
            for record in tag_records:
                all_applicable += str(
                    record.get("适用产品品线", record.get("applicable_product_lines", ""))
                )
            if product_line not in all_applicable:
                channel_fallback = True

        filtered: list[dict[str, Any]] = []
        for record in tag_records:
            # Product-line match: check 适用产品品线
            if product_line:
                applicable_products = str(
                    record.get("适用产品品线", record.get("applicable_product_lines", ""))
                )
                if channel_fallback:
                    # Channel fallback: only keep universal tags or tags with no restriction
                    if applicable_products.strip() and "通用" not in applicable_products:
                        continue
                else:
                    if product_line not in applicable_products:
                        continue

            # Sentiment match: check 情感极性
            if sentiment:
                record_sentiment = str(
                    record.get("情感极性", record.get("sentiment_polarity", ""))
                ).lower()
                # Normalize Chinese sentiment values
                sentiment_map = {
                    "positive": "positive", "正向": "positive",
                    "negative": "negative", "负向": "negative",
                    "neutral": "neutral", "中性": "neutral",
                }
                normalized_record = sentiment_map.get(record_sentiment, record_sentiment)
                normalized_target = sentiment_map.get(sentiment.lower(), sentiment.lower())
                if normalized_record != normalized_target:
                    continue

            filtered.append(record)

        return filtered

    def build_system_prompt(
        self,
        tag_records: list[dict[str, Any]],
        task_description: str = "",
        product_line: str | None = None,
        sentiment: str | None = None,
    ) -> str:
        """Build enriched system prompt from tag dictionary records.

        This is the primary API — handles pre-filtering, tiering, budgeting,
        and formatting in one call.

        Args:
            tag_records: Full tag dictionary records.
            task_description: Additional task-specific instructions.
            product_line: Filter tags to this product line (e.g. "Apparel").
            sentiment: Filter tags to this sentiment ("positive"/"negative"/"neutral").
        """
        # Step 1: Pre-filter by product line + sentiment
        filtered_records = self.filter_tags_for_review(
            tag_records, product_line=product_line, sentiment=sentiment
        )

        # Step 1b: Safety-critical tag forced injection
        # Regardless of pre-filtering, safety tags must always be
        # present in the prompt so the model can recall them.
        if self.safety_critical_tags:
            filtered_ids = {
                str(r.get("标签ID", r.get("tag_id", "")))
                for r in filtered_records
            }
            missing_safety = self.safety_critical_tags - filtered_ids
            if missing_safety:
                # Build lookup from original records
                record_by_id = {
                    str(r.get("标签ID", r.get("tag_id", ""))): r
                    for r in tag_records
                }
                for sid in missing_safety:
                    if sid in record_by_id:
                        filtered_records.append(record_by_id[sid])

        # Step 2: Tier assignment
        tiered_tags, _ = self.tiered_loader.load_and_tier(
            tag_records=filtered_records,
            preferred_tier=self.preferred_tier,
        )

        # Step 2b: Split safety tags before budget allocation
        # Safety tags are rendered in a separate zone with full tier-1 fields,
        # so budget must be calculated for non-safety tags only.
        safety_tiered: list[Any] = []
        non_safety_tiered: list[Any] = []
        if self.safety_critical_tags:
            for t in tiered_tags:
                tag_id = str(t.record.get("标签ID", t.record.get("tag_id", "")))
                if tag_id in self.safety_critical_tags:
                    safety_tiered.append(t)
                else:
                    non_safety_tiered.append(t)
        else:
            non_safety_tiered = tiered_tags

        # Step 3: Budget allocation for non-safety tags only
        budget = self.budget_manager.allocate(
            tag_count=len(non_safety_tiered),
            preferred_tier=self.preferred_tier,
        )

        # Step 4: Filter non-safety tags by budget tier
        non_safety_active = self.tiered_loader.filter_by_budget_tier(
            non_safety_tiered, budget
        )

        # Safety tags are always active (already tier 1 from loader)
        active_tags = non_safety_active + safety_tiered

        # Step 5: Normalize to TagRecords
        tag_records_norm = [TagRecord.from_dict(t.record) for t in active_tags]

        # Step 5b: Safety tag forced tier 1 — separate for dual-zone rendering
        # Compliance hard constraint: safety tags must always expose full
        # 15 fields regardless of global token budget tier.
        safety_tags_norm: list[TagRecord] = []
        other_tags_norm: list[TagRecord] = []
        if self.safety_critical_tags:
            for t in tag_records_norm:
                if t.tag_id in self.safety_critical_tags:
                    safety_tags_norm.append(t)
                else:
                    other_tags_norm.append(t)
        else:
            other_tags_norm = tag_records_norm

        # Step 6: Format system prompt with dual-zone rendering
        # Regular tags use budget-tier fields; safety tags always use tier 1
        fields_budget = select_fields_for_tier(budget.tier)
        fields_tier1 = select_fields_for_tier(1)
        return self.formatter.format_system_prompt(
            tags=other_tags_norm,
            fields=fields_budget,
            task_description=task_description,
            safety_tags=safety_tags_norm,
            safety_fields=fields_tier1,
        )

    def get_metadata(
        self,
        tag_records: list[dict[str, Any]],
        product_line: str | None = None,
        sentiment: str | None = None,
    ) -> dict[str, Any]:
        """Return enrichment metadata for logging and A/B testing."""
        filtered_records = self.filter_tags_for_review(
            tag_records, product_line=product_line, sentiment=sentiment
        )
        tiered_tags, budget = self.tiered_loader.load_and_tier(
            tag_records=filtered_records,
            preferred_tier=self.preferred_tier,
        )
        distribution = self.tiered_loader.get_tier_distribution(tiered_tags)
        coverage = compute_coverage_ratio(budget.selected_fields)

        return {
            "version": self.version.value,
            "tier": budget.tier,
            "total_tags": len(tag_records),
            "filtered_tags": len(filtered_records),
            "active_tags": len([t for t in tiered_tags if t.tier < 4]),
            "excluded_tags": distribution["tier_4"],
            "field_count": len(budget.selected_fields),
            "field_coverage_ratio": round(coverage, 3),
            "estimated_tokens": budget.estimated_tokens,
            "within_budget": budget.within_budget,
            "pruned_fields": [f.name for f in budget.pruned_fields],
            "tier_distribution": distribution,
            "filters": {
                "product_line": product_line,
                "sentiment": sentiment,
            },
        }


def build_compact_prompt(
    tag_records: list[dict[str, Any]],
    **kwargs: Any,
) -> str:
    """Backward-compatible wrapper matching original tag_dict_loader API.

    Accepts same signature as legacy build_compact_prompt()
    but routes through new PromptEnhancer internally.
    """
    enhancer = PromptEnhancer(
        version=PromptVersion.V1_COMPACT,
        **kwargs,
    )
    return enhancer.build_system_prompt(tag_records)
