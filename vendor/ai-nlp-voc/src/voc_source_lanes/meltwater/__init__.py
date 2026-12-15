"""Meltwater source intake, Silver, Gold, and evidence-review stages.

The package is intentionally independent from ``voc_labeling_service`` so
repository-local source processing cannot enter the Managed REST release
bundle implicitly.
"""

__all__ = (
    "source_gate",
    "silver",
    "gold",
    "evidence_review",
)
