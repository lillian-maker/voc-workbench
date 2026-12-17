"""NLP v7.5.1 Tagger Router, 60-Theme Core Catalog, and 3-Layer Gate Evaluator (CR-04 + P15)."""

from .tagger_router import (
    API2_MAX_CONCURRENCY,
    BATCH_ROUTE_THRESHOLD,
    DEFAULT_CONFIDENCE_FLOOR,
    GoldEvalRecord,
    GoldGateReport,
    HumanReviewItem,
    LabelResult,
    ModelScorerNotConfiguredError,
    RuleLabelCountingViolation,
    TaggerBatchResult,
    TaggerRouter,
    ThemeDefinition,
    ThemeGateDiagnostic,
    evaluate_gold_gate,
    load_core_themes,
    wilson_lower_bound_95,
)

__all__ = [
    "API2_MAX_CONCURRENCY",
    "BATCH_ROUTE_THRESHOLD",
    "DEFAULT_CONFIDENCE_FLOOR",
    "GoldEvalRecord",
    "GoldGateReport",
    "HumanReviewItem",
    "LabelResult",
    "ModelScorerNotConfiguredError",
    "RuleLabelCountingViolation",
    "TaggerBatchResult",
    "TaggerRouter",
    "ThemeDefinition",
    "ThemeGateDiagnostic",
    "evaluate_gold_gate",
    "load_core_themes",
    "wilson_lower_bound_95",
]
