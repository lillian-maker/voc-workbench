"""Data quality repair rules for AIPL staging and sentiment normalization.

This module provides pure functions for cleaning quality_tier data. To apply a
database repair, review and run the SQL snippets below explicitly:
    UPDATE voc_label SET aipl_node = TRIM(aipl_node) WHERE aipl_node LIKE '% ';
"""

# AIPL canonical values (after trimming)
VALID_AIPL_VALUES = {"A", "I", "P1", "P2", "L1", "L2", "L3", "L4"}

# Sentiment normalization map — non-standard to canonical
SENTIMENT_NORMALIZE_MAP = {
    "正向": "正向",
    "负向": "负向",
    "中性": "中性",
    # Non-standard values found in production
    "混合": "中性",    # Mixed → neutral (conservative choice)
    "严重": "负向",    # Severe → negative
    "depends": "中性", # Depends → neutral
    "": None,          # Empty → null
}

# AIPL trim map — strips trailing spaces from known bad values
AIPL_TRIM_MAP = {
    "I ": "I",
    "A ": "A",
    "P1 ": "P1",
    "P2 ": "P2",
    "L1 ": "L1",
    "L2 ": "L2",
    "L3 ": "L3",
    "L4 ": "L4",
}


def normalize_aipl(raw: str | None) -> str | None:
    """Normalize AIPL value — trim and validate."""
    if raw is None:
        return None
    trimmed = raw.strip()
    if trimmed in VALID_AIPL_VALUES:
        return trimmed
    if raw in AIPL_TRIM_MAP:
        return AIPL_TRIM_MAP[raw]
    return None  # Unknown value → exclude from canonical analysis


def normalize_sentiment(raw: str | None) -> str | None:
    """Normalize sentiment to canonical 正向/负向/中性."""
    if raw is None:
        return None
    trimmed = raw.strip()
    if trimmed in SENTIMENT_NORMALIZE_MAP:
        return SENTIMENT_NORMALIZE_MAP[trimmed]
    # If unknown but seems meaningful, keep as-is
    return trimmed if trimmed else None


# SQL snippets for direct application in PostgreSQL
AIPL_REPAIR_SQL = """
-- AIPL: trim trailing spaces (non-destructive)
UPDATE voc_label
SET aipl_node = TRIM(aipl_node)
WHERE aipl_node IS NOT NULL AND aipl_node != TRIM(aipl_node);

-- Verify after repair:
-- SELECT aipl_node, COUNT(*) FROM voc_label
-- WHERE aipl_node IS NOT NULL
-- GROUP BY aipl_node ORDER BY aipl_node;
"""

SENTIMENT_REPAIR_SQL = """
-- Sentiment: map non-standard values (review BEFORE running)
-- SELECT sentiment_calibration, COUNT(*) FROM voc_label
-- GROUP BY sentiment_calibration ORDER BY COUNT(*) DESC;

-- Apply mapping (conservative pass — only map known non-standard values)
UPDATE voc_label
SET sentiment_calibration = CASE
    WHEN sentiment_calibration = '混合' THEN '中性'
    WHEN sentiment_calibration = '严重' THEN '负向'
    WHEN sentiment_calibration = '' THEN NULL
    ELSE sentiment_calibration
END
WHERE sentiment_calibration IN ('混合', '严重', '');

-- Verify after repair:
-- SELECT sentiment_calibration, COUNT(*) FROM voc_label
-- GROUP BY sentiment_calibration ORDER BY COUNT(*) DESC;
"""
