"""Immutable public and internal service contracts."""

from .dictionary import DictionaryRelease, DictionaryReleaseSummary
from .input import CanonicalInputBatch, CanonicalInputRow
from .job import LabelJobRequest
from .output import LabelResult
from .spu_vsi import SpuVsiScoringPolicy, SpuVsiTagPolicy

__all__ = [
    "CanonicalInputBatch",
    "CanonicalInputRow",
    "DictionaryRelease",
    "DictionaryReleaseSummary",
    "LabelJobRequest",
    "LabelResult",
    "SpuVsiScoringPolicy",
    "SpuVsiTagPolicy",
]
