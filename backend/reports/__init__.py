"""VOC Report Engine: 8 Paid Templates, Six-Section Renderer, N11 Budget Gate & Quota."""

from .engine import (
    BUDGET_TIERS,
    BudgetCircuitBreakerError,
    LIGHTWEIGHT_TEMPLATE,
    QuotaExceededError,
    REPORT_TEMPLATES,
    SIX_SECTION_KEYS,
    check_and_consume_daily_quota,
    evaluate_n11_budget_gate,
    generate_and_publish_report,
    get_price_catalog,
    render_lightweight_sentiment_brief,
    render_six_section_report,
)

__all__ = [
    "BUDGET_TIERS",
    "BudgetCircuitBreakerError",
    "LIGHTWEIGHT_TEMPLATE",
    "QuotaExceededError",
    "REPORT_TEMPLATES",
    "SIX_SECTION_KEYS",
    "check_and_consume_daily_quota",
    "evaluate_n11_budget_gate",
    "generate_and_publish_report",
    "get_price_catalog",
    "render_lightweight_sentiment_brief",
    "render_six_section_report",
]
