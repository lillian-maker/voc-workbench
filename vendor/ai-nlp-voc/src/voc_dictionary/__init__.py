"""Shared v6.5+ dictionary release and candidate-selection contracts."""

from .candidate_selector import CandidateSelector, SelectedCandidate
from .release import (
    ReleaseContractError,
    UnifiedReleaseManifest,
    load_release_manifest,
)
from .sentiment import (
    INTENSITY_SCORE,
    NpsResolutionError,
    VALID_SENTIMENTS,
    compute_nps_from_tags,
    resolve_nps_with_provenance,
)

__all__ = [
    "CandidateSelector",
    "INTENSITY_SCORE",
    "NpsResolutionError",
    "ReleaseContractError",
    "SelectedCandidate",
    "UnifiedReleaseManifest",
    "VALID_SENTIMENTS",
    "compute_nps_from_tags",
    "load_release_manifest",
    "resolve_nps_with_provenance",
]
