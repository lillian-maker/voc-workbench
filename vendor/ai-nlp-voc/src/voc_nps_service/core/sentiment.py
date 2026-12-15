"""Compatibility re-export of the shared five-level NPS aggregation contract."""

from voc_dictionary.sentiment import (
    INTENSITY_SCORE,
    VALID_SENTIMENTS,
    compute_nps_from_tags,
)

__all__ = ["INTENSITY_SCORE", "VALID_SENTIMENTS", "compute_nps_from_tags"]
