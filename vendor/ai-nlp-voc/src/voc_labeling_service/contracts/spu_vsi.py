"""Frozen SPU-VSI dictionary and scoring-policy contracts."""

from __future__ import annotations

from enum import IntEnum, StrEnum
from typing import Literal

from pydantic import Field, model_validator

from .common import StrictFrozenModel


class VsiEligibility(StrEnum):
    """Whether a detected tag may contribute to SPU-VSI."""

    INCLUDE = "include"
    EXCLUDE = "exclude"
    CONDITIONAL = "conditional"


class SpuAttributionPolicy(StrEnum):
    """How directly the tag can be attributed to the product."""

    DIRECT = "direct"
    CONDITIONAL = "conditional"
    NON_PRODUCT = "non_product"


class PolarityPolicy(StrEnum):
    """Whether polarity is contextual or fixed by the concept."""

    CONTEXTUAL = "contextual"
    FIXED_POSITIVE = "fixed_positive"
    FIXED_NEGATIVE = "fixed_negative"


class ImpactLevel(IntEnum):
    """The only permitted SPU-VSI impact magnitudes."""

    MINOR = 1
    MATERIAL = 3
    SEVERE = 5


class CriticalGate(StrEnum):
    """Negative gates that prevent severe failures from being offset."""

    NONE = "none"
    SAFETY = "safety"
    CORE_UNUSABLE = "core_unusable"


class ExclusionRoute(StrEnum):
    """Where an excluded signal remains available for action."""

    PRODUCT = "product"
    SERVICE = "service"
    LOGISTICS = "logistics"
    CHANNEL = "channel"
    OTHER = "other"


class SpuVsiTagPolicy(StrictFrozenModel):
    """Stable, tag-level SPU-VSI policy attached to a dictionary tag."""

    schema_version: Literal["spu_vsi_tag_policy_v1"] = "spu_vsi_tag_policy_v1"
    vsi_eligibility: VsiEligibility
    spu_attribution_policy: SpuAttributionPolicy
    issue_family_id: str | None = Field(
        default=None,
        pattern=r"^F_[A-Z0-9]+(?:_[A-Z0-9]+)*$",
    )
    polarity_policy: PolarityPolicy | None = None
    impact_default: ImpactLevel | None = None
    impact_floor: ImpactLevel | None = None
    critical_gate: CriticalGate = CriticalGate.NONE
    evidence_rule_id: str | None = Field(
        default=None,
        pattern=r"^EVID_[A-Z0-9]+(?:_[A-Z0-9]+)*_V[1-9][0-9]*$",
    )
    exclusion_route: ExclusionRoute | None = None
    attribution_evidence_rule: str | None = Field(default=None, min_length=1)
    review_owner: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _validate_scoring_semantics(self) -> "SpuVsiTagPolicy":
        scored = self.vsi_eligibility in {
            VsiEligibility.INCLUDE,
            VsiEligibility.CONDITIONAL,
        }
        if scored:
            required = {
                "issue_family_id": self.issue_family_id,
                "polarity_policy": self.polarity_policy,
                "impact_default": self.impact_default,
                "evidence_rule_id": self.evidence_rule_id,
            }
            missing = sorted(name for name, value in required.items() if value is None)
            if missing:
                raise ValueError(
                    "scored SPU-VSI policy requires " + ", ".join(missing)
                )
            if self.exclusion_route is not None:
                raise ValueError("scored SPU-VSI policy cannot set exclusion_route")

        if self.vsi_eligibility is VsiEligibility.INCLUDE:
            if self.spu_attribution_policy is not SpuAttributionPolicy.DIRECT:
                raise ValueError("included SPU-VSI policy requires direct attribution")

        if self.vsi_eligibility is VsiEligibility.CONDITIONAL:
            if self.spu_attribution_policy is not SpuAttributionPolicy.CONDITIONAL:
                raise ValueError(
                    "conditional SPU-VSI policy requires conditional attribution"
                )
            if self.attribution_evidence_rule is None:
                raise ValueError(
                    "conditional SPU-VSI policy requires attribution_evidence_rule"
                )

        if self.spu_attribution_policy is SpuAttributionPolicy.CONDITIONAL:
            if self.vsi_eligibility is not VsiEligibility.CONDITIONAL:
                raise ValueError(
                    "conditional attribution requires conditional VSI eligibility"
                )

        if self.spu_attribution_policy is SpuAttributionPolicy.NON_PRODUCT:
            if self.vsi_eligibility is not VsiEligibility.EXCLUDE:
                raise ValueError("non-product attribution must be excluded from SPU-VSI")
            if self.exclusion_route is ExclusionRoute.PRODUCT:
                raise ValueError("non-product attribution cannot use the product route")

        if self.vsi_eligibility is VsiEligibility.EXCLUDE:
            if self.exclusion_route is None:
                raise ValueError("excluded SPU-VSI policy requires exclusion_route")
            if self.impact_default is not None or self.impact_floor is not None:
                raise ValueError("excluded SPU-VSI policy cannot define impact levels")
            if self.critical_gate is not CriticalGate.NONE:
                raise ValueError("excluded SPU-VSI policy cannot define a critical gate")

        if (
            self.impact_default is not None
            and self.impact_floor is not None
            and self.impact_default < self.impact_floor
        ):
            raise ValueError("impact_default cannot be lower than impact_floor")

        if self.critical_gate is not CriticalGate.NONE:
            if self.vsi_eligibility is not VsiEligibility.INCLUDE:
                raise ValueError("critical gate requires included VSI eligibility")
            if self.spu_attribution_policy is not SpuAttributionPolicy.DIRECT:
                raise ValueError("critical gate requires direct SPU attribution")
            if self.polarity_policy is not PolarityPolicy.FIXED_NEGATIVE:
                raise ValueError("critical gate requires fixed_negative polarity")
            if self.impact_default is not ImpactLevel.SEVERE:
                raise ValueError("critical gate requires impact_default=5")
            if self.impact_floor is not ImpactLevel.SEVERE:
                raise ValueError("critical gate requires impact_floor=5")

        return self


class SpuVsiScoringPolicy(StrictFrozenModel):
    """Frozen global policy for the simplified SPU-VSI v1 calculation."""

    schema_version: Literal["spu_vsi_scoring_policy_v1"] = (
        "spu_vsi_scoring_policy_v1"
    )
    min_assignment_confidence: Literal[0.8] = 0.8
    impact_levels: tuple[ImpactLevel, ImpactLevel, ImpactLevel] = (
        ImpactLevel.MINOR,
        ImpactLevel.MATERIAL,
        ImpactLevel.SEVERE,
    )
    family_dedup_strategy: Literal["max_abs"] = "max_abs"
    record_normalization: Literal["tanh"] = "tanh"
    saturation_scale: Literal[5.0] = 5.0
    score_min: Literal[-100.0] = -100.0
    score_max: Literal[100.0] = 100.0
    critical_record_ceiling: Literal[-60.0] = -60.0
    neutral_tag_score: Literal[0] = 0
    unattributed_tag_action: Literal["exclude"] = "exclude"

    @model_validator(mode="after")
    def _validate_impact_levels(self) -> "SpuVsiScoringPolicy":
        if self.impact_levels != (
            ImpactLevel.MINOR,
            ImpactLevel.MATERIAL,
            ImpactLevel.SEVERE,
        ):
            raise ValueError("impact_levels must be exactly (1, 3, 5)")
        return self
