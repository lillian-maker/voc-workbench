"""Token budget manager for VOC prompt enrichment.

Ensures enriched prompts stay within model context limits
by dynamically pruning low-ROI fields when necessary.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from prompt_enhancer.field_selector import (
    FieldSpec,
    estimate_prompt_tokens,
    select_fields_for_tier,
)


# DeepSeek V4-Flash configuration
DEFAULT_MODEL_CONFIG = {
    "context_limit": 128_000,
    "max_prompt_tokens": 15_000,  # Conservative budget leaving room for response
    "token_reserve": 2_000,       # Reserve for response + overhead
}


@dataclass(frozen=True)
class BudgetResult:
    """Result of token budget allocation."""

    selected_fields: list[FieldSpec]
    estimated_tokens: int
    tier: int
    pruned_fields: list[FieldSpec]
    within_budget: bool


class TokenBudgetManager:
    """Manages token budget for prompt enrichment.

    Automatically downgrades tier or prunes fields to stay
    within the configured token budget.
    """

    def __init__(
        self,
        max_prompt_tokens: int = DEFAULT_MODEL_CONFIG["max_prompt_tokens"],
        token_reserve: int = DEFAULT_MODEL_CONFIG["token_reserve"],
    ) -> None:
        self.max_prompt_tokens = max_prompt_tokens
        self.token_reserve = token_reserve
        self.effective_limit = max_prompt_tokens - token_reserve

    def allocate(
        self,
        tag_count: int,
        preferred_tier: int = 1,
    ) -> BudgetResult:
        """Allocate token budget for given tag count.

        Strategy:
        1. Try preferred tier
        2. If over budget, downgrade tier progressively
        3. If Tier 4 still over budget, prune lowest-ROI fields
        """
        fields = select_fields_for_tier(preferred_tier)
        tokens = estimate_prompt_tokens(fields, tag_count)

        if tokens <= self.effective_limit:
            return BudgetResult(
                selected_fields=fields,
                estimated_tokens=tokens,
                tier=preferred_tier,
                pruned_fields=[],
                within_budget=True,
            )

        # Try downgrading tier
        for tier in range(preferred_tier + 1, 5):
            fields = select_fields_for_tier(tier)
            tokens = estimate_prompt_tokens(fields, tag_count)
            if tokens <= self.effective_limit:
                pruned = self._compute_pruned_fields(preferred_tier, tier)
                return BudgetResult(
                    selected_fields=fields,
                    estimated_tokens=tokens,
                    tier=tier,
                    pruned_fields=pruned,
                    within_budget=True,
                )

        # Even Tier 4 is over budget — must prune individual fields
        fields = select_fields_for_tier(4)
        pruned, kept = self._prune_fields_to_budget(fields, tag_count)
        tokens = estimate_prompt_tokens(kept, tag_count)

        return BudgetResult(
            selected_fields=kept,
            estimated_tokens=tokens,
            tier=4,
            pruned_fields=pruned,
            within_budget=tokens <= self.effective_limit,
        )

    def _compute_pruned_fields(
        self,
        from_tier: int,
        to_tier: int,
    ) -> list[FieldSpec]:
        """Compute which fields were lost by downgrading tiers."""
        from_fields = select_fields_for_tier(from_tier)
        to_fields = select_fields_for_tier(to_tier)
        to_names = {f.name for f in to_fields}
        return [f for f in from_fields if f.name not in to_names]

    def _prune_fields_to_budget(
        self,
        fields: list[FieldSpec],
        tag_count: int,
    ) -> tuple[list[FieldSpec], list[FieldSpec]]:
        """Prune lowest-ROI fields until within budget.

        Returns (pruned_fields, kept_fields).
        """
        # Sort by ROI ascending (prune lowest first)
        sorted_fields = sorted(fields, key=lambda f: f.roi_score)
        pruned: list[FieldSpec] = []
        kept = list(fields)

        for field in sorted_fields:
            if len(kept) <= 3:
                # Never go below 3 fields (bare minimum)
                break
            tokens = estimate_prompt_tokens(kept, tag_count)
            if tokens <= self.effective_limit:
                break
            kept.remove(field)
            pruned.append(field)

        return pruned, kept

    def get_budget_status(self, tag_count: int) -> dict[str, Any]:
        """Return budget status report for all tiers."""
        return {
            "effective_limit": self.effective_limit,
            "tag_count": tag_count,
            "tier_estimates": {
                tier: {
                    "fields": len(select_fields_for_tier(tier)),
                    "estimated_tokens": estimate_prompt_tokens(
                        select_fields_for_tier(tier), tag_count
                    ),
                    "fits": estimate_prompt_tokens(
                        select_fields_for_tier(tier), tag_count
                    ) <= self.effective_limit,
                }
                for tier in range(1, 5)
            },
        }
