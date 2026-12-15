"""Tiered tag loader for VOC prompt enrichment.

Loads tags from dictionary with quality-based tiering:
- Tier 1: Full enrichment (audit_status=audited + 合理性评分≥0.8)
- Tier 2: Standard (audit_status=audited + 合理性评分≥0.6)
- Tier 3: Minimal (audit_status=audited OR 合理性评分≥0.5)
- Tier 4: Excluded (audit_status=pending + 合理性评分<0.5)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import Any

from prompt_enhancer.token_budget_manager import BudgetResult, TokenBudgetManager


class AuditStatus(Enum):
    """Tag audit status values."""

    AUDITED = "audited"
    APPROVED = "approved"    # v5 字典新增，与 audited 等价
    AUTO_FILLED = "auto_filled"
    PENDING = "pending"
    DEPRECATED = "deprecated"
    ARCHIVED = "archived"


@dataclass
class TieredTag:
    """Tag with computed tier assignment."""

    tag_id: str
    tier: int
    audit_status: str
    rationality_score: float
    record: dict[str, Any]


class TieredLoader:
    """Loads tags from dictionary and assigns quality tiers.

    Tier assignment rules:
    - Tier 1: audited AND score >= 0.8
    - Tier 2: audited AND score >= 0.6
    - Tier 3: audited OR score >= 0.5
    - Tier 4: pending AND score < 0.5 (excluded from prompt)
    """

    TIER_THRESHOLDS: list[tuple[int, float]] = [
        (1, 0.8),
        (2, 0.6),
        (3, 0.5),
    ]

    def __init__(
        self,
        budget_manager: TokenBudgetManager | None = None,
        protect_historical_tags: list[str] | None = None,
        safety_critical_tags: list[str] | None = None,
    ) -> None:
        self.budget_manager = budget_manager or TokenBudgetManager()
        self.protect_historical_tags = set(protect_historical_tags or [])
        self.safety_critical_tags = set(safety_critical_tags or [])

    def load_and_tier(
        self,
        tag_records: list[dict[str, Any]],
        preferred_tier: int = 1,
    ) -> tuple[list[TieredTag], BudgetResult]:
        """Load tags, assign tiers, and allocate token budget.

        Returns (tiered_tags, budget_result).
        """
        tiered = [self._assign_tier(r) for r in tag_records]

        # Exclude Tier 4 from prompt
        prompt_tags = [t for t in tiered if t.tier < 4]

        # Allocate budget
        budget = self.budget_manager.allocate(
            tag_count=len(prompt_tags),
            preferred_tier=preferred_tier,
        )

        return tiered, budget

    # Chinese audit status → normalized English value
    _AUDIT_STATUS_MAP: dict[str, str] = {
        "已通过": "approved",
        "已审核-自动填充": "auto_filled",
        "auto_audited": "auto_filled",
        "待审核": "pending",
        "nan": "pending",
    }

    def _assign_tier(self, record: dict[str, Any]) -> TieredTag:
        """Assign tier to a single tag record."""
        audit_raw = str(record.get("审核状态", record.get("audit_status", "pending"))).lower().strip()
        audit = self._AUDIT_STATUS_MAP.get(audit_raw, audit_raw)
        score = self._parse_score(record.get("合理性评分", record.get("rationality_score", 0)))

        tag_id = str(record.get("标签ID", record.get("tag_id", "")))

        # archived / deprecated → always tier 4
        if audit in (AuditStatus.DEPRECATED.value, AuditStatus.ARCHIVED.value):
            return TieredTag(tag_id=tag_id, tier=4, audit_status=audit,
                             rationality_score=score, record=record)

        # v5 "approved" / "auto_filled" 视同旧版 "audited"
        is_audited = audit in (
            AuditStatus.AUDITED.value,
            AuditStatus.APPROVED.value,
            AuditStatus.AUTO_FILLED.value,
        )

        # v5 字典没有 rationality_score；approved / auto_filled 标签默认 score=0.8
        if (score == 0.0 or math.isnan(score)) and is_audited:
            score = 0.8

        # Determine highest qualifying tier
        assigned_tier = 4
        for tier, threshold in self.TIER_THRESHOLDS:
            if is_audited and score >= threshold:
                assigned_tier = tier
                break
            elif score >= threshold and assigned_tier > tier:
                assigned_tier = tier

        # Override: if pending and score < 0.5, force tier 4
        if audit == AuditStatus.PENDING.value and score < 0.5:
            assigned_tier = 4

        # Recall protection: historical tags never drop below tier 3
        if tag_id in self.protect_historical_tags and assigned_tier == 4:
            assigned_tier = 3

        # Safety-critical tags never drop below tier 1 (full 15 fields)
        if tag_id in self.safety_critical_tags and assigned_tier >= 2:
            assigned_tier = 1

        return TieredTag(tag_id=tag_id, tier=assigned_tier, audit_status=audit,
                         rationality_score=score, record=record)

    def _parse_score(self, raw: Any) -> float:
        """Parse rationality score from various input types.

        Normalizes 0-100 scale to 0-1 scale if needed.
        """
        if raw is None or raw == "":
            return 0.0
        if isinstance(raw, (int, float)):
            score = float(raw)
        else:
            try:
                score = float(str(raw))
            except (ValueError, TypeError):
                return 0.0

        # Normalize 0-100 scale (v4.5 dictionary) to 0-1 scale
        if score > 1.0:
            score /= 100.0

        return score

    def get_tier_distribution(self, tiered_tags: list[TieredTag]) -> dict[str, int]:
        """Return count per tier."""
        dist: dict[str, int] = {"tier_1": 0, "tier_2": 0, "tier_3": 0, "tier_4": 0}
        for t in tiered_tags:
            dist[f"tier_{t.tier}"] += 1
        return dist

    def filter_by_budget_tier(
        self,
        tiered_tags: list[TieredTag],
        budget: BudgetResult,
    ) -> list[TieredTag]:
        """Filter tags to those matching the budget tier.

        Budget tier determines how many fields each tag receives,
        NOT which tags are included. All tags tier 1-3 are includable;
        only tier 4 (excluded) is filtered out.
        """
        return [t for t in tiered_tags if t.tier < 4]
