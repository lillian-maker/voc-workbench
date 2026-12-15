"""Cross-window quality and stability diagnostics for SPU-VSI results.

This layer consumes aggregate SPU results only.  It never reads record-level
VOC, changes scoring parameters, assigns product actions, or performs external
access.  Structural comparability is evaluated before trend direction.
"""

from __future__ import annotations

import itertools
import math
import statistics
from collections import Counter, defaultdict
from enum import StrEnum
from typing import Literal, Sequence

from pydantic import Field, model_validator

from ..contracts.common import StrictFrozenModel
from .aggregation import CategoryRankingStatus, SpuAggregateStatus
from .offline_replay import OfflineReplaySpuResult
from .replay import ReplayDataScope, ReplayPreflightIssue, ReplayPreflightStatus


class QualityDiagnosticStatus(StrEnum):
    COMPLETED_SYNTHETIC = "completed_synthetic_quality_diagnostic_requires_real_replay"
    COMPLETED_REAL = "completed_real_export_quality_diagnostic"
    COMPLETED_REAL_REQUIRES_EVIDENCE = (
        "completed_real_export_quality_diagnostic_requires_source_evidence"
    )
    BLOCKED = "blocked"


class ComparisonQualityStatus(StrEnum):
    COMPARABLE = "comparable"
    STRUCTURAL_DRIFT = "blocked_structural_drift"
    INSUFFICIENT_EVIDENCE = "blocked_insufficient_evidence"


class CategoryTrendStatus(StrEnum):
    STABLE = "stable"
    MATERIAL_CHANGE = "material_change_detected"
    EVIDENCE_INSUFFICIENT = "evidence_insufficient"


class SpuTrendStatus(StrEnum):
    IMPROVED = "improved"
    WORSENED = "worsened"
    STABLE = "stable"
    EVIDENCE_INSUFFICIENT = "evidence_insufficient"


class ReviewPriority(StrEnum):
    REVIEW_NOW = "review_now"
    REVIEW_NEXT = "review_next"
    MONITOR = "monitor"
    NONE = "none"


class SpuVsiDiagnosticEvidenceInput(StrictFrozenModel):
    evidence_grade: Literal["LO-S-synthetic", "L2-reviewed-local-export"]
    authorization_present: bool = False
    connection_reachable: bool | None = None
    replay_preflight_status: ReplayPreflightStatus = ReplayPreflightStatus.BLOCKED
    readonly_query_executed: bool = False
    real_rows_observed: bool = False


class SpuVsiQualityDiagnosticRequest(StrictFrozenModel):
    schema_version: Literal["spu_vsi_quality_diagnostic_request_v1"] = (
        "spu_vsi_quality_diagnostic_request_v1"
    )
    dataset_id: str = Field(min_length=1)
    data_scope: ReplayDataScope
    baseline_window_id: str = Field(min_length=1)
    current_window_id: str = Field(min_length=1)
    results: tuple[OfflineReplaySpuResult, ...] = Field(min_length=1)
    evidence: SpuVsiDiagnosticEvidenceInput

    @model_validator(mode="after")
    def _validate_request(self) -> "SpuVsiQualityDiagnosticRequest":
        if self.baseline_window_id == self.current_window_id:
            raise ValueError("baseline and current windows must differ")
        allowed_windows = {self.baseline_window_id, self.current_window_id}
        if any(result.measurement_window_id not in allowed_windows for result in self.results):
            raise ValueError("results may contain only the two requested windows")
        keys = [
            (result.category_id, result.measurement_window_id, result.spu_token)
            for result in self.results
        ]
        if len(keys) != len(set(keys)):
            raise ValueError("result category/window/SPU keys must be unique")
        if self.data_scope is ReplayDataScope.SYNTHETIC_FIXTURE:
            if self.evidence.evidence_grade != "LO-S-synthetic":
                raise ValueError("synthetic diagnostics require LO-S-synthetic evidence")
            if any(
                (
                    self.evidence.authorization_present,
                    self.evidence.connection_reachable is not None,
                    self.evidence.readonly_query_executed,
                    self.evidence.real_rows_observed,
                )
            ):
                raise ValueError("synthetic diagnostics cannot claim real evidence")
        elif self.evidence.evidence_grade != "L2-reviewed-local-export":
            raise ValueError("real export diagnostics require L2-reviewed-local-export")
        return self


class SpuVsiQualityDiagnosticPolicy(StrictFrozenModel):
    policy_id: str = "SPU-VSI-QUALITY-DIAGNOSTIC-v1"
    top_k: int = Field(default=3, ge=1, le=100)
    neutral_band: float = Field(default=5.0, ge=0, le=25)
    min_matched_spus_per_category: int = Field(default=5, ge=2)
    min_rankable_rate: float = Field(default=0.80, ge=0.50, le=1)
    min_eligible_record_rate: float = Field(default=0.80, ge=0.50, le=1)
    min_reference_channel_coverage: float = Field(default=1.0, ge=0.50, le=1)
    max_channel_mix_total_variation: float = Field(default=0.10, ge=0, le=0.25)
    max_spu_population_change_rate: float = Field(default=0.20, ge=0, le=0.50)
    max_rankable_population_loss_rate: float = Field(default=0.10, ge=0, le=0.25)
    min_pairwise_order_agreement: float = Field(default=0.90, ge=0.75, le=1)
    min_top_k_retention: float = Field(default=0.80, ge=0.50, le=1)
    min_directional_score_shift: float = Field(default=3.0, ge=0, le=25)
    large_rank_shift: int = Field(default=5, ge=1, le=100)
    require_ci_separation_for_direction: Literal[True] = True
    product_action_priority_included: Literal[False] = False
    parameter_change_allowed: Literal[False] = False
    database_connection_allowed: Literal[False] = False
    sql_execution_allowed: Literal[False] = False
    network_access_allowed: Literal[False] = False
    provider_call_allowed: Literal[False] = False


class ScoreDistribution(StrictFrozenModel):
    count: int = Field(ge=0)
    minimum: float | None = Field(default=None, ge=-100, le=100)
    p10: float | None = Field(default=None, ge=-100, le=100)
    median: float | None = Field(default=None, ge=-100, le=100)
    p90: float | None = Field(default=None, ge=-100, le=100)
    maximum: float | None = Field(default=None, ge=-100, le=100)
    mean: float | None = Field(default=None, ge=-100, le=100)
    negative_count: int = Field(ge=0)
    neutral_count: int = Field(ge=0)
    positive_count: int = Field(ge=0)


class CategoryWindowQuality(StrictFrozenModel):
    category_id: str
    measurement_window_id: str
    spu_count: int = Field(ge=0)
    ranked_spu_count: int = Field(ge=0)
    rankable_rate: float = Field(ge=0, le=1)
    input_record_count: int = Field(ge=0)
    eligible_record_count: int = Field(ge=0)
    eligible_record_rate: float = Field(ge=0, le=1)
    mean_reference_channel_coverage: float = Field(ge=0, le=1)
    channel_record_counts: dict[str, int]
    channel_record_proportions: dict[str, float]
    score_distribution: ScoreDistribution


class CategoryWindowComparison(StrictFrozenModel):
    category_id: str
    baseline: CategoryWindowQuality
    current: CategoryWindowQuality
    comparison_quality_status: ComparisonQualityStatus
    trend_status: CategoryTrendStatus
    quality_blockers: tuple[str, ...]
    matched_spu_count: int = Field(ge=0)
    baseline_only_spu_count: int = Field(ge=0)
    current_only_spu_count: int = Field(ge=0)
    spu_population_change_rate: float = Field(ge=0)
    rankable_population_loss_rate: float = Field(ge=0, le=1)
    channel_mix_total_variation: float = Field(ge=0, le=1)
    common_ranked_spu_count: int = Field(ge=0)
    pairwise_order_agreement: float | None = Field(default=None, ge=0, le=1)
    spearman_rank_correlation: float | None = Field(default=None, ge=-1, le=1)
    top_k: int = Field(ge=1)
    top_k_retention: float | None = Field(default=None, ge=0, le=1)
    mean_absolute_score_shift: float | None = Field(default=None, ge=0)
    maximum_absolute_score_shift: float | None = Field(default=None, ge=0)


class SpuTrendDiagnostic(StrictFrozenModel):
    spu_token: str
    category_id: str
    baseline_window_id: str
    current_window_id: str
    comparison_quality_status: ComparisonQualityStatus
    trend_status: SpuTrendStatus
    review_priority: ReviewPriority
    review_reasons: tuple[str, ...]
    baseline_score: float | None = Field(default=None, ge=-100, le=100)
    current_score: float | None = Field(default=None, ge=-100, le=100)
    score_delta: float | None = Field(default=None, ge=-200, le=200)
    baseline_rank: int | None = Field(default=None, ge=1)
    current_rank: int | None = Field(default=None, ge=1)
    rank_improvement: int | None = None
    confidence_intervals_separated: bool = False
    product_action_priority_included: Literal[False] = False


class QualityDiagnosticEvidence(StrictFrozenModel):
    evidence_grade: Literal["LO-S-synthetic", "L2-reviewed-local-export"]
    input_result_count: int = Field(ge=0)
    category_count: int = Field(ge=0)
    comparable_category_count: int = Field(ge=0)
    blocked_category_count: int = Field(ge=0)
    authorization_present: bool = False
    connection_reachable: bool | None = None
    readonly_query_executed: bool = False
    real_rows_observed: bool = False
    real_source_evidence_complete: bool = False
    database_connection_attempted: Literal[False] = False
    sql_executed: Literal[False] = False
    network_access_attempted: Literal[False] = False
    provider_call_attempted: Literal[False] = False
    raw_voc_text_read: Literal[False] = False


class SpuVsiQualityDiagnosticReport(StrictFrozenModel):
    schema_version: Literal["spu_vsi_quality_diagnostic_report_v1"] = (
        "spu_vsi_quality_diagnostic_report_v1"
    )
    dataset_id: str
    data_scope: ReplayDataScope
    baseline_window_id: str
    current_window_id: str
    policy_id: str
    status: QualityDiagnosticStatus
    blockers: tuple[ReplayPreflightIssue, ...]
    evidence_blockers: tuple[ReplayPreflightIssue, ...]
    category_comparisons: tuple[CategoryWindowComparison, ...]
    spu_trends: tuple[SpuTrendDiagnostic, ...]
    evidence: QualityDiagnosticEvidence
    business_review_eligible: bool = False
    score_quality_only: Literal[True] = True
    product_action_priority_included: Literal[False] = False
    parameter_candidate_eligible: Literal[False] = False
    production_approved: Literal[False] = False


def _round(value: float) -> float:
    return round(value, 6)


def _percentile(values: Sequence[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = fraction * (len(ordered) - 1)
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _distribution(
    results: Sequence[OfflineReplaySpuResult], neutral_band: float
) -> ScoreDistribution:
    values = [
        result.adjusted_spu_vsi
        for result in results
        if result.adjusted_spu_vsi is not None
    ]
    return ScoreDistribution(
        count=len(values),
        minimum=_round(min(values)) if values else None,
        p10=_round(_percentile(values, 0.1)) if values else None,
        median=_round(_percentile(values, 0.5)) if values else None,
        p90=_round(_percentile(values, 0.9)) if values else None,
        maximum=_round(max(values)) if values else None,
        mean=_round(statistics.fmean(values)) if values else None,
        negative_count=sum(value < -neutral_band for value in values),
        neutral_count=sum(-neutral_band <= value <= neutral_band for value in values),
        positive_count=sum(value > neutral_band for value in values),
    )


def _window_quality(
    category_id: str,
    window_id: str,
    results: Sequence[OfflineReplaySpuResult],
    policy: SpuVsiQualityDiagnosticPolicy,
) -> CategoryWindowQuality:
    input_count = sum(result.input_record_count for result in results)
    eligible_count = sum(result.eligible_record_count for result in results)
    ranked_count = sum(
        result.ranking_status is CategoryRankingStatus.RANKED for result in results
    )
    channel_counts: Counter[str] = Counter()
    for result in results:
        for channel in result.channel_results:
            channel_counts[channel.channel_id] += channel.eligible_record_count
    total_channel_records = sum(channel_counts.values())
    return CategoryWindowQuality(
        category_id=category_id,
        measurement_window_id=window_id,
        spu_count=len(results),
        ranked_spu_count=ranked_count,
        rankable_rate=_round(ranked_count / len(results)) if results else 0,
        input_record_count=input_count,
        eligible_record_count=eligible_count,
        eligible_record_rate=(
            _round(eligible_count / input_count) if input_count else 0
        ),
        mean_reference_channel_coverage=(
            _round(statistics.fmean(result.reference_channel_coverage for result in results))
            if results
            else 0
        ),
        channel_record_counts=dict(sorted(channel_counts.items())),
        channel_record_proportions={
            channel: _round(count / total_channel_records)
            for channel, count in sorted(channel_counts.items())
        }
        if total_channel_records
        else {},
        score_distribution=_distribution(results, policy.neutral_band),
    )


def _pearson(values_a: Sequence[float], values_b: Sequence[float]) -> float | None:
    if len(values_a) < 2 or len(values_a) != len(values_b):
        return None
    mean_a = statistics.fmean(values_a)
    mean_b = statistics.fmean(values_b)
    numerator = sum(
        (left - mean_a) * (right - mean_b)
        for left, right in zip(values_a, values_b, strict=True)
    )
    denominator = math.sqrt(
        sum((value - mean_a) ** 2 for value in values_a)
        * sum((value - mean_b) ** 2 for value in values_b)
    )
    if denominator == 0:
        return 1.0 if list(values_a) == list(values_b) else None
    return numerator / denominator


def _pairwise_agreement(
    common_ids: Sequence[str],
    baseline_scores: dict[str, float],
    current_scores: dict[str, float],
) -> float | None:
    pairs = itertools.combinations(common_ids, 2)
    total = 0
    agreed = 0
    for left, right in pairs:
        total += 1
        baseline_delta = baseline_scores[left] - baseline_scores[right]
        current_delta = current_scores[left] - current_scores[right]
        baseline_direction = (baseline_delta > 0) - (baseline_delta < 0)
        current_direction = (current_delta > 0) - (current_delta < 0)
        agreed += baseline_direction == current_direction
    return agreed / total if total else None


def _channel_mix_tv(
    baseline: CategoryWindowQuality, current: CategoryWindowQuality
) -> float:
    channels = set(baseline.channel_record_proportions) | set(
        current.channel_record_proportions
    )
    return 0.5 * sum(
        abs(
            baseline.channel_record_proportions.get(channel, 0)
            - current.channel_record_proportions.get(channel, 0)
        )
        for channel in channels
    )


def _category_comparison(
    category_id: str,
    baseline_results: Sequence[OfflineReplaySpuResult],
    current_results: Sequence[OfflineReplaySpuResult],
    policy: SpuVsiQualityDiagnosticPolicy,
    baseline_window_id: str,
    current_window_id: str,
) -> CategoryWindowComparison:
    baseline = _window_quality(
        category_id, baseline_window_id, baseline_results, policy
    )
    current = _window_quality(category_id, current_window_id, current_results, policy)
    baseline_by_spu = {result.spu_token: result for result in baseline_results}
    current_by_spu = {result.spu_token: result for result in current_results}
    matched_ids = sorted(set(baseline_by_spu) & set(current_by_spu))
    baseline_only = set(baseline_by_spu) - set(current_by_spu)
    current_only = set(current_by_spu) - set(baseline_by_spu)
    population_change_rate = (
        (len(baseline_only) + len(current_only)) / len(baseline_by_spu)
        if baseline_by_spu
        else 1.0
    )
    baseline_rankable = {
        result.spu_token
        for result in baseline_results
        if result.aggregate_status is SpuAggregateStatus.RANKABLE
    }
    current_rankable = {
        result.spu_token
        for result in current_results
        if result.aggregate_status is SpuAggregateStatus.RANKABLE
    }
    rankable_loss = (
        len(baseline_rankable - current_rankable) / len(baseline_rankable)
        if baseline_rankable
        else 1.0
    )
    channel_tv = _channel_mix_tv(baseline, current)

    blockers: list[str] = []
    structural = []
    if not baseline_results or not current_results:
        blockers.append("comparison_window_missing")
    if len(matched_ids) < policy.min_matched_spus_per_category:
        blockers.append("matched_spu_count_below_minimum")
    for name, metrics in (("baseline", baseline), ("current", current)):
        if metrics.rankable_rate < policy.min_rankable_rate:
            blockers.append(f"{name}_rankable_rate_below_minimum")
        if metrics.eligible_record_rate < policy.min_eligible_record_rate:
            blockers.append(f"{name}_eligible_record_rate_below_minimum")
        if (
            metrics.mean_reference_channel_coverage
            < policy.min_reference_channel_coverage
        ):
            blockers.append(f"{name}_reference_channel_coverage_below_minimum")
    if population_change_rate > policy.max_spu_population_change_rate:
        structural.append("spu_population_change_too_high")
    if rankable_loss > policy.max_rankable_population_loss_rate:
        structural.append("rankable_population_loss_too_high")
    if channel_tv > policy.max_channel_mix_total_variation:
        structural.append("channel_mix_drift_too_high")
    blockers.extend(structural)

    baseline_scores = {
        result.spu_token: result.adjusted_spu_vsi
        for result in baseline_results
        if result.adjusted_spu_vsi is not None
    }
    current_scores = {
        result.spu_token: result.adjusted_spu_vsi
        for result in current_results
        if result.adjusted_spu_vsi is not None
    }
    common_score_ids = sorted(set(baseline_scores) & set(current_scores))
    score_shifts = [
        abs(current_scores[spu_id] - baseline_scores[spu_id])
        for spu_id in common_score_ids
    ]
    baseline_ranks = {
        result.spu_token: result.category_rank
        for result in baseline_results
        if result.ranking_status is CategoryRankingStatus.RANKED
        and result.category_rank is not None
    }
    current_ranks = {
        result.spu_token: result.category_rank
        for result in current_results
        if result.ranking_status is CategoryRankingStatus.RANKED
        and result.category_rank is not None
    }
    common_ranked = sorted(set(baseline_ranks) & set(current_ranks))
    pairwise = _pairwise_agreement(
        common_ranked, baseline_scores, current_scores
    ) if set(common_ranked) <= set(common_score_ids) else None
    spearman = _pearson(
        [baseline_ranks[spu_id] for spu_id in common_ranked],
        [current_ranks[spu_id] for spu_id in common_ranked],
    )
    baseline_top = {
        spu_id for spu_id, rank in baseline_ranks.items() if rank <= policy.top_k
    }
    current_top = {
        spu_id for spu_id, rank in current_ranks.items() if rank <= policy.top_k
    }
    top_retention = (
        len(baseline_top & current_top) / len(baseline_top)
        if baseline_top
        else None
    )

    if any(code in structural for code in blockers):
        quality_status = ComparisonQualityStatus.STRUCTURAL_DRIFT
    elif blockers:
        quality_status = ComparisonQualityStatus.INSUFFICIENT_EVIDENCE
    else:
        quality_status = ComparisonQualityStatus.COMPARABLE
    instability = (
        quality_status is ComparisonQualityStatus.COMPARABLE
        and (
            (pairwise is not None and pairwise < policy.min_pairwise_order_agreement)
            or (top_retention is not None and top_retention < policy.min_top_k_retention)
            or any(shift >= policy.min_directional_score_shift for shift in score_shifts)
        )
    )
    trend_status = (
        CategoryTrendStatus.EVIDENCE_INSUFFICIENT
        if quality_status is not ComparisonQualityStatus.COMPARABLE
        else CategoryTrendStatus.MATERIAL_CHANGE
        if instability
        else CategoryTrendStatus.STABLE
    )
    return CategoryWindowComparison(
        category_id=category_id,
        baseline=baseline,
        current=current,
        comparison_quality_status=quality_status,
        trend_status=trend_status,
        quality_blockers=tuple(blockers),
        matched_spu_count=len(matched_ids),
        baseline_only_spu_count=len(baseline_only),
        current_only_spu_count=len(current_only),
        spu_population_change_rate=_round(population_change_rate),
        rankable_population_loss_rate=_round(rankable_loss),
        channel_mix_total_variation=_round(channel_tv),
        common_ranked_spu_count=len(common_ranked),
        pairwise_order_agreement=_round(pairwise) if pairwise is not None else None,
        spearman_rank_correlation=_round(spearman) if spearman is not None else None,
        top_k=policy.top_k,
        top_k_retention=_round(top_retention) if top_retention is not None else None,
        mean_absolute_score_shift=(
            _round(statistics.fmean(score_shifts)) if score_shifts else None
        ),
        maximum_absolute_score_shift=_round(max(score_shifts)) if score_shifts else None,
    )


def _intervals_separated(
    baseline: OfflineReplaySpuResult, current: OfflineReplaySpuResult
) -> bool:
    bounds = (
        baseline.adjusted_ci95_low,
        baseline.adjusted_ci95_high,
        current.adjusted_ci95_low,
        current.adjusted_ci95_high,
    )
    if any(value is None for value in bounds):
        return False
    baseline_low, baseline_high, current_low, current_high = bounds
    return bool(current_low > baseline_high or current_high < baseline_low)


def _spu_trends(
    comparison: CategoryWindowComparison,
    baseline_results: Sequence[OfflineReplaySpuResult],
    current_results: Sequence[OfflineReplaySpuResult],
    policy: SpuVsiQualityDiagnosticPolicy,
) -> list[SpuTrendDiagnostic]:
    baseline_by_spu = {result.spu_token: result for result in baseline_results}
    current_by_spu = {result.spu_token: result for result in current_results}
    diagnostics = []
    for spu_token in sorted(set(baseline_by_spu) | set(current_by_spu)):
        baseline = baseline_by_spu.get(spu_token)
        current = current_by_spu.get(spu_token)
        reasons: list[str] = []
        eligible = (
            comparison.comparison_quality_status
            is ComparisonQualityStatus.COMPARABLE
            and baseline is not None
            and current is not None
            and baseline.ranking_status is CategoryRankingStatus.RANKED
            and current.ranking_status is CategoryRankingStatus.RANKED
            and baseline.adjusted_spu_vsi is not None
            and current.adjusted_spu_vsi is not None
        )
        separated = (
            _intervals_separated(baseline, current)
            if baseline is not None and current is not None
            else False
        )
        if not eligible:
            trend = SpuTrendStatus.EVIDENCE_INSUFFICIENT
            priority = ReviewPriority.REVIEW_NOW
            reasons.append("comparison_evidence_insufficient")
            score_delta = None
            rank_improvement = None
        else:
            score_delta = current.adjusted_spu_vsi - baseline.adjusted_spu_vsi
            rank_improvement = baseline.category_rank - current.category_rank
            direction_allowed = separated
            if (
                score_delta >= policy.min_directional_score_shift
                and direction_allowed
            ):
                trend = SpuTrendStatus.IMPROVED
                priority = ReviewPriority.REVIEW_NEXT
                reasons.append("material_score_improvement")
            elif (
                score_delta <= -policy.min_directional_score_shift
                and direction_allowed
            ):
                trend = SpuTrendStatus.WORSENED
                priority = ReviewPriority.REVIEW_NOW
                reasons.append("material_score_deterioration")
            else:
                trend = SpuTrendStatus.STABLE
                priority = ReviewPriority.MONITOR
                if abs(score_delta) >= policy.min_directional_score_shift:
                    reasons.append("score_shift_without_ci_separation")
                else:
                    reasons.append("score_shift_below_direction_threshold")
            if abs(rank_improvement) >= policy.large_rank_shift:
                reasons.append("large_rank_shift")
                if priority is ReviewPriority.MONITOR:
                    priority = ReviewPriority.REVIEW_NEXT
        diagnostics.append(
            SpuTrendDiagnostic(
                spu_token=spu_token,
                category_id=comparison.category_id,
                baseline_window_id=comparison.baseline.measurement_window_id,
                current_window_id=comparison.current.measurement_window_id,
                comparison_quality_status=comparison.comparison_quality_status,
                trend_status=trend,
                review_priority=priority,
                review_reasons=tuple(reasons),
                baseline_score=baseline.adjusted_spu_vsi if baseline else None,
                current_score=current.adjusted_spu_vsi if current else None,
                score_delta=_round(score_delta) if score_delta is not None else None,
                baseline_rank=baseline.category_rank if baseline else None,
                current_rank=current.category_rank if current else None,
                rank_improvement=rank_improvement,
                confidence_intervals_separated=separated,
            )
        )
    return diagnostics


def diagnose_spu_vsi_quality(
    request: SpuVsiQualityDiagnosticRequest,
    policy: SpuVsiQualityDiagnosticPolicy,
) -> SpuVsiQualityDiagnosticReport:
    """Diagnose aggregate quality and cross-window comparability."""

    blockers: list[ReplayPreflightIssue] = []
    evidence_blockers: list[ReplayPreflightIssue] = []
    grouped: dict[tuple[str, str], list[OfflineReplaySpuResult]] = defaultdict(list)
    spu_categories: dict[str, str] = {}
    for result in request.results:
        grouped[(result.category_id, result.measurement_window_id)].append(result)
        existing = spu_categories.setdefault(result.spu_token, result.category_id)
        if existing != result.category_id:
            blockers.append(
                ReplayPreflightIssue(
                    code="SPU_CATEGORY_NOT_UNIQUE",
                    message="one SPU maps to multiple categories",
                )
            )
    categories = sorted({result.category_id for result in request.results})
    comparisons = []
    trends = []
    if not categories:
        blockers.append(ReplayPreflightIssue(code="NO_CATEGORIES", message="no categories"))
    for category_id in categories:
        baseline_results = grouped.get((category_id, request.baseline_window_id), [])
        current_results = grouped.get((category_id, request.current_window_id), [])
        comparison = _category_comparison(
            category_id,
            baseline_results,
            current_results,
            policy,
            request.baseline_window_id,
            request.current_window_id,
        )
        comparisons.append(comparison)
        trends.extend(_spu_trends(comparison, baseline_results, current_results, policy))

    source_evidence_complete = (
        request.data_scope is ReplayDataScope.DEIDENTIFIED_REAL_READONLY
        and request.evidence.authorization_present
        and request.evidence.connection_reachable is True
        and request.evidence.replay_preflight_status
        is ReplayPreflightStatus.READY_FOR_AUTHORIZED_READONLY_REPLAY
        and request.evidence.readonly_query_executed
        and request.evidence.real_rows_observed
    )
    if request.data_scope is ReplayDataScope.DEIDENTIFIED_REAL_READONLY:
        for condition, code in (
            (not request.evidence.authorization_present, "REAL_AUTHORIZATION_EVIDENCE_MISSING"),
            (request.evidence.connection_reachable is not True, "CONNECTION_REACHABILITY_EVIDENCE_MISSING"),
            (
                request.evidence.replay_preflight_status
                is not ReplayPreflightStatus.READY_FOR_AUTHORIZED_READONLY_REPLAY,
                "REAL_REPLAY_PREFLIGHT_NOT_READY",
            ),
            (not request.evidence.readonly_query_executed, "READONLY_QUERY_EVIDENCE_MISSING"),
            (not request.evidence.real_rows_observed, "REAL_ROW_EVIDENCE_MISSING"),
        ):
            if condition:
                evidence_blockers.append(ReplayPreflightIssue(code=code, message=code.lower()))

    comparable_count = sum(
        comparison.comparison_quality_status is ComparisonQualityStatus.COMPARABLE
        for comparison in comparisons
    )
    blocked_count = len(comparisons) - comparable_count
    business_review_eligible = (
        not blockers
        and bool(comparisons)
        and blocked_count == 0
        and source_evidence_complete
    )
    if blockers:
        status = QualityDiagnosticStatus.BLOCKED
        comparisons = []
        trends = []
    elif request.data_scope is ReplayDataScope.SYNTHETIC_FIXTURE:
        status = QualityDiagnosticStatus.COMPLETED_SYNTHETIC
    elif source_evidence_complete:
        status = QualityDiagnosticStatus.COMPLETED_REAL
    else:
        status = QualityDiagnosticStatus.COMPLETED_REAL_REQUIRES_EVIDENCE
    return SpuVsiQualityDiagnosticReport(
        dataset_id=request.dataset_id,
        data_scope=request.data_scope,
        baseline_window_id=request.baseline_window_id,
        current_window_id=request.current_window_id,
        policy_id=policy.policy_id,
        status=status,
        blockers=tuple(blockers),
        evidence_blockers=tuple(evidence_blockers),
        category_comparisons=tuple(comparisons),
        spu_trends=tuple(
            sorted(
                trends,
                key=lambda item: (
                    list(ReviewPriority).index(item.review_priority),
                    item.category_id,
                    item.spu_token,
                ),
            )
        ),
        evidence=QualityDiagnosticEvidence(
            evidence_grade=request.evidence.evidence_grade,
            input_result_count=len(request.results),
            category_count=len(categories),
            comparable_category_count=comparable_count if not blockers else 0,
            blocked_category_count=blocked_count if not blockers else len(categories),
            authorization_present=request.evidence.authorization_present,
            connection_reachable=request.evidence.connection_reachable,
            readonly_query_executed=request.evidence.readonly_query_executed,
            real_rows_observed=request.evidence.real_rows_observed,
            real_source_evidence_complete=source_evidence_complete,
        ),
        business_review_eligible=business_review_eligible,
    )
