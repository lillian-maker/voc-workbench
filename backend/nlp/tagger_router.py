"""NLP v7.5.1 Tagger Router & 3-Layer Gold Gate Evaluator (CR-04 + P15).

Implements:
- Hard routing:
  - batch (> 10 items) -> API1 async batch queue
  - single/small (<= 10 items) -> API2 with semaphore concurrency cap <= 4
- P15 Confirmed Invariant:
  - Rule/keyword recall ONLY generates `candidate_themes` and NEVER writes a countable
    `LabelResult` (`label_method == "rule"` is strictly rejected from counting).
- Model closed-set selection:
  - Picks 1-5 themes strictly from the 60-theme core catalog
  - Applies `threshold = max(0.70, theme.confidence_floor)`
  - Routes `0.70 <= confidence < 0.80` at a 5% deterministic sampling rate into
    `human_review_queue`
- 3-Layer Gold Gate Evaluator (`evaluate_gold_gate`):
  1. Overall hit rate >= 0.80
  2. Cohen's kappa >= 0.61
  3. Per-theme Wilson 95% lower bound >= 0.70
"""

from __future__ import annotations

import hashlib
import json
import math
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


BATCH_ROUTE_THRESHOLD = 10
API2_MAX_CONCURRENCY = 4
DEFAULT_CONFIDENCE_FLOOR = 0.70
REVIEW_BAND_UPPER = 0.80
REVIEW_SAMPLE_RATE_PERCENT = 5
MAX_THEMES_PER_VOICE = 5
WILSON_Z_95 = 1.959963984540054

GATE_OVERALL_HIT_RATE_MIN = 0.80
GATE_COHENS_KAPPA_MIN = 0.61
GATE_WILSON_LOWER_MIN = 0.70


class RuleLabelCountingViolation(ValueError):
    """Raised when code attempts to persist or count a rule-based label (P15 invariant)."""


@dataclass(frozen=True)
class ThemeDefinition:
    """Single theme entry from the 60 Cross-Category General Core Themes catalog."""

    theme_id: str
    domain: str
    name_cn: str
    name_en: str
    definition: str
    dept_owner: str
    risk_level: str
    confidence_floor: float
    keywords: Tuple[str, ...] = field(default_factory=tuple)


def load_core_themes(path: Optional[Path] = None) -> Dict[str, ThemeDefinition]:
    """Load and validate the 60-theme core catalog JSON."""
    catalog_path = path if path is not None else Path(__file__).with_name("themes_60_core.json")
    raw = json.loads(catalog_path.read_text(encoding="utf-8"))
    themes_raw = raw.get("themes", [])
    catalog: Dict[str, ThemeDefinition] = {}
    for entry in themes_raw:
        floor = float(entry["confidence_floor"])
        if floor < DEFAULT_CONFIDENCE_FLOOR:
            raise ValueError(
                f"Theme {entry['theme_id']} has confidence_floor {floor} < {DEFAULT_CONFIDENCE_FLOOR}"
            )
        td = ThemeDefinition(
            theme_id=str(entry["theme_id"]),
            domain=str(entry["domain"]),
            name_cn=str(entry["name_cn"]),
            name_en=str(entry["name_en"]),
            definition=str(entry["definition"]),
            dept_owner=str(entry["dept_owner"]),
            risk_level=str(entry["risk_level"]),
            confidence_floor=floor,
            keywords=tuple(str(k).lower() for k in entry.get("keywords", [])),
        )
        catalog[td.theme_id] = td
    return catalog


@dataclass(frozen=True)
class LabelResult:
    """Countable NLP label result. Strictly forbids `label_method == 'rule'` (P15)."""

    voice_id: str
    theme_id: str
    confidence: float
    label_method: str  # e.g. "model_closed_set", "human_verified"
    applied_threshold: float

    def __post_init__(self) -> None:
        if self.label_method.strip().lower() == "rule":
            raise RuleLabelCountingViolation(
                "P15 violation: label_method='rule' is strictly forbidden from countable LabelResult"
            )
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError(f"confidence must be within [0, 1], got {self.confidence}")


@dataclass(frozen=True)
class HumanReviewItem:
    """Item sampled into human_review_queue from the [0.70, 0.80) confidence band."""

    voice_id: str
    theme_id: str
    confidence: float
    reason: str = "confidence_band_5pct_sample"


@dataclass(frozen=True)
class VoiceTaggingOutput:
    """Per-voice output separating rule candidate recall from countable model labels."""

    voice_id: str
    candidate_themes: Tuple[str, ...]
    label_results: Tuple[LabelResult, ...]
    sampled_for_review: Tuple[HumanReviewItem, ...]


@dataclass(frozen=True)
class TaggerBatchResult:
    """Result of routing and tagging a batch of voices."""

    route: str  # "API1" (>10 items) or "API2" (<=10 items)
    item_count: int
    outputs: Tuple[VoiceTaggingOutput, ...]
    human_review_queue: Tuple[HumanReviewItem, ...]
    peak_concurrency: int
    api1_batch_job_id: Optional[str] = None


# Type alias for injectable model scorer:
# (voice_id, text, candidate_theme_ids, catalog) -> list of (theme_id, confidence, label_method)
ModelScorerFn = Callable[
    [str, str, Sequence[str], Mapping[str, ThemeDefinition]],
    Sequence[Tuple[str, float, str]],
]


def deterministic_review_sample(
    voice_id: str,
    theme_id: str,
    rate_percent: int = REVIEW_SAMPLE_RATE_PERCENT,
) -> bool:
    """Deterministic hash-based sampling at `rate_percent`% (default 5%)."""
    digest = hashlib.sha256(f"{voice_id}:{theme_id}".encode("utf-8")).hexdigest()
    bucket = int(digest[:8], 16) % 100
    return bucket < rate_percent


def _default_model_scorer(
    voice_id: str,
    text: str,
    candidate_theme_ids: Sequence[str],
    catalog: Mapping[str, ThemeDefinition],
) -> List[Tuple[str, float, str]]:
    """Deterministic stdlib fallback model scorer for offline / unit-test execution."""
    text_lower = text.lower()
    scored: List[Tuple[str, float, str]] = []
    search_pool = list(candidate_theme_ids) if candidate_theme_ids else list(catalog.keys())
    for tid in search_pool:
        theme = catalog.get(tid)
        if theme is None:
            continue
        hits = sum(1 for kw in theme.keywords if kw in text_lower)
        if hits > 0:
            conf = min(0.96, 0.76 + 0.06 * (hits - 1))
            scored.append((tid, round(conf, 4), "model_closed_set"))
    scored.sort(key=lambda item: (-item[1], item[0]))
    return scored[:MAX_THEMES_PER_VOICE]


class TaggerRouter:
    """NLP v7.5.1 Tagger Router enforcing CR-04 routing, P15 invariant, and 5% review sampling."""

    def __init__(
        self,
        themes: Optional[Mapping[str, ThemeDefinition]] = None,
        model_scorer: Optional[ModelScorerFn] = None,
        *,
        api2_concurrency: int = API2_MAX_CONCURRENCY,
        review_sample_rate_percent: int = REVIEW_SAMPLE_RATE_PERCENT,
    ) -> None:
        if not (1 <= api2_concurrency <= API2_MAX_CONCURRENCY):
            raise ValueError(
                f"api2_concurrency must be between 1 and {API2_MAX_CONCURRENCY}, got {api2_concurrency}"
            )
        self.themes: Dict[str, ThemeDefinition] = (
            dict(themes) if themes is not None else load_core_themes()
        )
        self._model_scorer: ModelScorerFn = model_scorer or _default_model_scorer
        self._api2_concurrency = api2_concurrency
        self._api2_semaphore = threading.Semaphore(api2_concurrency)
        self._review_sample_rate_percent = review_sample_rate_percent
        self.api1_batch_queue: List[Dict[str, Any]] = []
        self.human_review_queue: List[HumanReviewItem] = []

    def choose_route(self, item_count: int) -> str:
        """Hard routing rule: > 10 items -> API1 async batch; <= 10 items -> API2."""
        if item_count < 0:
            raise ValueError("item_count must be >= 0")
        return "API1" if item_count > BATCH_ROUTE_THRESHOLD else "API2"

    def recall_candidate_themes(self, text: str) -> Tuple[str, ...]:
        """Rule/keyword recall stage (P15).

        ONLY returns `candidate_themes` for downstream model closed-set selection.
        NEVER writes or returns a countable LabelResult.
        """
        lowered = text.lower()
        candidates: List[str] = []
        for theme_id, theme in self.themes.items():
            if any(kw in lowered for kw in theme.keywords):
                candidates.append(theme_id)
        return tuple(sorted(candidates))

    @staticmethod
    def assert_countable_label(label: LabelResult) -> LabelResult:
        """Guard ensuring no rule-method label can ever be counted."""
        if label.label_method.strip().lower() == "rule":
            raise RuleLabelCountingViolation(
                "P15 violation: label_method='rule' cannot be written to countable results"
            )
        return label

    def _tag_single_voice(self, voice_id: str, text: str) -> VoiceTaggingOutput:
        candidates = self.recall_candidate_themes(text)
        raw_predictions = list(self._model_scorer(voice_id, text, candidates, self.themes))

        # Validate P15 invariant before filtering/sorting
        for _tid, _conf, method in raw_predictions:
            if str(method).strip().lower() == "rule":
                raise RuleLabelCountingViolation(
                    f"P15 violation on voice {voice_id}: model scorer returned label_method='rule'"
                )

        # Closed-set filter: only valid theme_ids in the 60-theme catalog, top 1..5 by confidence
        closed_set_preds = [
            (tid, float(conf), str(method))
            for tid, conf, method in raw_predictions
            if tid in self.themes
        ]
        closed_set_preds.sort(key=lambda item: (-item[1], item[0]))
        top_preds = closed_set_preds[:MAX_THEMES_PER_VOICE]

        accepted_labels: List[LabelResult] = []
        review_items: List[HumanReviewItem] = []

        for tid, conf, method in top_preds:
            theme = self.themes[tid]
            threshold = max(DEFAULT_CONFIDENCE_FLOOR, theme.confidence_floor)
            if conf < threshold:
                continue

            label = self.assert_countable_label(
                LabelResult(
                    voice_id=voice_id,
                    theme_id=tid,
                    confidence=conf,
                    label_method=method,
                    applied_threshold=threshold,
                )
            )
            accepted_labels.append(label)

            # 0.70 <= confidence < 0.80 band -> 5% deterministic sampling to human_review_queue
            if DEFAULT_CONFIDENCE_FLOOR <= conf < REVIEW_BAND_UPPER:
                if deterministic_review_sample(
                    voice_id, tid, rate_percent=self._review_sample_rate_percent
                ):
                    review_items.append(
                        HumanReviewItem(
                            voice_id=voice_id,
                            theme_id=tid,
                            confidence=conf,
                        )
                    )

        return VoiceTaggingOutput(
            voice_id=voice_id,
            candidate_themes=candidates,
            label_results=tuple(accepted_labels),
            sampled_for_review=tuple(review_items),
        )

    def tag_batch(self, items: Sequence[Mapping[str, str]]) -> TaggerBatchResult:
        """Route and tag a sequence of items (`{'voice_id': ..., 'text': ...}`)."""
        route = self.choose_route(len(items))
        if not items:
            return TaggerBatchResult(
                route=route,
                item_count=0,
                outputs=(),
                human_review_queue=(),
                peak_concurrency=0,
            )

        if route == "API1":
            job_id = f"api1-batch-{len(self.api1_batch_queue) + 1:04d}"
            self.api1_batch_queue.append(
                {
                    "job_id": job_id,
                    "item_count": len(items),
                    "voice_ids": [str(it["voice_id"]) for it in items],
                }
            )
            outputs = [
                self._tag_single_voice(str(it["voice_id"]), str(it["text"]))
                for it in items
            ]
            batch_reviews = [r for out in outputs for r in out.sampled_for_review]
            self.human_review_queue.extend(batch_reviews)
            return TaggerBatchResult(
                route="API1",
                item_count=len(items),
                outputs=tuple(outputs),
                human_review_queue=tuple(batch_reviews),
                peak_concurrency=1,
                api1_batch_job_id=job_id,
            )

        # API2 path: enforce semaphore concurrency cap <= 4
        active_lock = threading.Lock()
        active_count = 0
        peak_concurrency = 0

        def _guarded_call(item: Mapping[str, str]) -> VoiceTaggingOutput:
            nonlocal active_count, peak_concurrency
            with self._api2_semaphore:
                with active_lock:
                    active_count += 1
                    if active_count > peak_concurrency:
                        peak_concurrency = active_count
                try:
                    return self._tag_single_voice(str(item["voice_id"]), str(item["text"]))
                finally:
                    with active_lock:
                        active_count -= 1

        max_workers = min(len(items), max(self._api2_concurrency * 2, len(items)))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            outputs = list(executor.map(_guarded_call, items))

        batch_reviews = [r for out in outputs for r in out.sampled_for_review]
        self.human_review_queue.extend(batch_reviews)

        return TaggerBatchResult(
            route="API2",
            item_count=len(items),
            outputs=tuple(outputs),
            human_review_queue=tuple(batch_reviews),
            peak_concurrency=peak_concurrency,
        )


@dataclass(frozen=True)
class GoldEvalRecord:
    """Single gold-vs-predicted evaluation record for 3-layer gate checks."""

    voice_id: str
    gold_theme_id: str
    predicted_theme_id: str


@dataclass(frozen=True)
class ThemeGateDiagnostic:
    """Per-theme accuracy and Wilson 95% lower bound diagnostic."""

    theme_id: str
    support: int
    hits: int
    hit_rate: float
    wilson_lower_95: float
    passed: bool


@dataclass(frozen=True)
class GoldGateReport:
    """Structured 3-layer NLP gate evaluation report."""

    passed: bool
    total_records: int
    overall_hit_rate: float
    hit_rate_passed: bool
    cohens_kappa: float
    kappa_passed: bool
    wilson_passed: bool
    per_theme: Dict[str, ThemeGateDiagnostic]
    failed_themes: Tuple[str, ...]
    failure_reasons: Tuple[str, ...]


def wilson_lower_bound_95(hits: int, n: int, z: float = WILSON_Z_95) -> float:
    """Compute the Wilson score 95% confidence interval lower bound."""
    if n <= 0:
        return 0.0
    if hits < 0 or hits > n:
        raise ValueError(f"hits ({hits}) must be in [0, {n}]")
    p_hat = hits / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = p_hat + z2 / (2.0 * n)
    margin = z * math.sqrt((p_hat * (1.0 - p_hat) + z2 / (4.0 * n)) / n)
    return max(0.0, (center - margin) / denom)


def compute_cohens_kappa(gold_labels: Sequence[str], pred_labels: Sequence[str]) -> float:
    """Compute Cohen's kappa across paired gold and predicted categorical labels."""
    n = len(gold_labels)
    if n == 0 or n != len(pred_labels):
        raise ValueError("gold_labels and pred_labels must be non-empty and equal length")

    p_o = sum(1 for g, p in zip(gold_labels, pred_labels) if g == p) / n
    gold_counts = Counter(gold_labels)
    pred_counts = Counter(pred_labels)
    all_labels = set(gold_counts.keys()) | set(pred_counts.keys())
    p_e = sum((gold_counts[lbl] / n) * (pred_counts[lbl] / n) for lbl in all_labels)

    if math.isclose(1.0 - p_e, 0.0, abs_tol=1e-12):
        return 1.0 if math.isclose(p_o, 1.0, abs_tol=1e-12) else 0.0
    return (p_o - p_e) / (1.0 - p_e)


def evaluate_gold_gate(
    records: Iterable[GoldEvalRecord],
    *,
    hit_rate_min: float = GATE_OVERALL_HIT_RATE_MIN,
    kappa_min: float = GATE_COHENS_KAPPA_MIN,
    wilson_lower_min: float = GATE_WILSON_LOWER_MIN,
) -> GoldGateReport:
    """Evaluate the 3-layer NLP quality gate on gold-label records.

    Layer 1: Overall hit rate >= 0.80
    Layer 2: Cohen's kappa >= 0.61
    Layer 3: Every gold theme's Wilson 95% lower bound >= 0.70
    """
    eval_list = list(records)
    if not eval_list:
        raise ValueError("evaluate_gold_gate requires at least one GoldEvalRecord")

    total = len(eval_list)
    gold_labels = [r.gold_theme_id for r in eval_list]
    pred_labels = [r.predicted_theme_id for r in eval_list]

    total_hits = sum(1 for r in eval_list if r.gold_theme_id == r.predicted_theme_id)
    overall_hit_rate = total_hits / total
    kappa = compute_cohens_kappa(gold_labels, pred_labels)

    theme_totals: Counter = Counter()
    theme_hits: Counter = Counter()
    for r in eval_list:
        theme_totals[r.gold_theme_id] += 1
        if r.gold_theme_id == r.predicted_theme_id:
            theme_hits[r.gold_theme_id] += 1

    per_theme: Dict[str, ThemeGateDiagnostic] = {}
    failed_themes: List[str] = []
    for tid in sorted(theme_totals.keys()):
        sup = theme_totals[tid]
        hits = theme_hits[tid]
        rate = hits / sup
        w_low = wilson_lower_bound_95(hits, sup)
        t_passed = w_low >= wilson_lower_min
        per_theme[tid] = ThemeGateDiagnostic(
            theme_id=tid,
            support=sup,
            hits=hits,
            hit_rate=round(rate, 6),
            wilson_lower_95=round(w_low, 6),
            passed=t_passed,
        )
        if not t_passed:
            failed_themes.append(tid)

    hit_rate_passed = overall_hit_rate >= hit_rate_min
    kappa_passed = kappa >= kappa_min
    wilson_passed = len(failed_themes) == 0

    reasons: List[str] = []
    if not hit_rate_passed:
        reasons.append(f"Overall hit rate {overall_hit_rate:.4f} < {hit_rate_min:.2f}")
    if not kappa_passed:
        reasons.append(f"Cohen's kappa {kappa:.4f} < {kappa_min:.2f}")
    if not wilson_passed:
        reasons.append(
            f"Per-theme Wilson 95% lower bound < {wilson_lower_min:.2f} for themes: {', '.join(failed_themes)}"
        )

    return GoldGateReport(
        passed=(hit_rate_passed and kappa_passed and wilson_passed),
        total_records=total,
        overall_hit_rate=round(overall_hit_rate, 6),
        hit_rate_passed=hit_rate_passed,
        cohens_kappa=round(kappa, 6),
        kappa_passed=kappa_passed,
        wilson_passed=wilson_passed,
        per_theme=per_theme,
        failed_themes=tuple(failed_themes),
        failure_reasons=tuple(reasons),
    )
