"""Serving pipeline binding gold-set evaluation receipts to production TaggerRouter & DB writes (A7).

Invariants:
- Evaluation (`golden_eval.py`) and live serving (`TaggerRouter`) execute the EXACT same
  `OpenAICompatiblePredictor` model, prompt SHA, and 60-theme catalog version/SHA.
- Fail-closed by default: writing countable `label_results` requires BOTH an explicit approval flag
  (`VOC_REAL_TAGGER_ENABLED=true`) AND a passing PRD 8.1 three-layer gate receipt matching the live
  model/prompt/catalog fingerprint.
- Rule-based fallback labels are never written as countable labels (P15).
"""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ..core.auth_rbac import write_audit_log
from ..core.db import Database
from .golden_eval import GoldItem, Prediction
from .openai_predictor import OpenAICompatiblePredictor
from .tagger_router import (
    DEFAULT_CONFIDENCE_FLOOR,
    ModelScorerFn,
    TaggerRouter,
    ThemeDefinition,
)


class ServingGateError(RuntimeError):
    """Raised when real-model serving is invoked without explicit approval or a matching gate receipt."""


def _is_valid_sha256_hex(value: object) -> bool:
    s = str(value or "").strip().lower()
    if len(s) != 64:
        return False
    try:
        int(s, 16)
        return True
    except ValueError:
        return False


def verify_serving_gate_receipt(
    receipt_path: Optional[Path],
    expected_fingerprint: Mapping[str, str],
    *,
    approval_enabled: bool,
    min_gold_items: int = 246,
    min_tag_support_floor: int = 30,
    min_coverage_floor: float = 0.90,
    min_verified_themes: int = 4,
    require_strict_closed_set: bool = True,
    require_full_annotator_coverage: bool = True,
    require_gold_sha256: bool = True,
) -> Dict[str, Any]:
    """Verify explicit approval + production-strength passed PRD 8.1 gold-gate receipt before serving counts."""
    if not approval_enabled:
        raise ServingGateError(
            "Real tagger serving is disabled (set VOC_REAL_TAGGER_ENABLED=true only after gate approval)."
        )
    if receipt_path is None or not Path(receipt_path).exists():
        raise ServingGateError(
            "Gold-gate receipt file is missing (set VOC_TAGGER_GATE_RECEIPT to a passed golden_eval JSON)."
        )
    try:
        receipt = json.loads(Path(receipt_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ServingGateError(f"Unable to read gold-gate receipt: {exc}") from exc

    if not isinstance(receipt, Mapping):
        raise ServingGateError("Gold-gate receipt must be a JSON object.")
    if receipt.get("passed") is not True:
        raise ServingGateError("Gold-gate receipt top-level `passed` is not True.")
    prd_gate = receipt.get("prd_three_layer_gate")
    if (
        not isinstance(prd_gate, Mapping)
        or prd_gate.get("passed") is not True
        or prd_gate.get("status") != "passed"
    ):
        raise ServingGateError("Gold-gate receipt `prd_three_layer_gate.passed` is not True.")

    try:
        items_count = int(receipt.get("items") or 0)
    except (TypeError, ValueError):
        items_count = 0
    if items_count < min_gold_items:
        raise ServingGateError(
            f"Gold-gate receipt sample count {items_count} < required minimum {min_gold_items}."
        )

    try:
        coverage_val = float(receipt.get("coverage") or 0.0)
    except (TypeError, ValueError):
        coverage_val = 0.0
    if coverage_val < min_coverage_floor:
        raise ServingGateError(
            f"Gold-gate receipt coverage {coverage_val:.4f} < required floor {min_coverage_floor:.2f}."
        )

    if require_strict_closed_set and receipt.get("strict_closed_set") is not True:
        raise ServingGateError("Gold-gate receipt must be generated with strict_closed_set=True.")

    gold_sha256 = str(receipt.get("gold_sha256") or "").strip().lower()
    if require_gold_sha256 and not _is_valid_sha256_hex(gold_sha256):
        raise ServingGateError("Gold-gate receipt is missing a valid 64-hex `gold_sha256` provenance digest.")

    thresholds = receipt.get("thresholds")
    if not isinstance(thresholds, Mapping):
        raise ServingGateError("Gold-gate receipt is missing `thresholds` contract block.")
    try:
        thresh_support = int(thresholds.get("min_tag_support") or 0)
        thresh_cov = float(thresholds.get("min_coverage") or 0.0)
    except (TypeError, ValueError) as exc:
        raise ServingGateError(f"Invalid `thresholds` numeric values in receipt: {exc}") from exc
    if thresh_support < min_tag_support_floor:
        raise ServingGateError(
            f"Gold-gate receipt `thresholds.min_tag_support`={thresh_support} < required floor {min_tag_support_floor}."
        )
    if thresh_cov < min_coverage_floor:
        raise ServingGateError(
            f"Gold-gate receipt `thresholds.min_coverage`={thresh_cov:.4f} < required floor {min_coverage_floor:.2f}."
        )

    inter = receipt.get("inter_annotator")
    if not isinstance(inter, Mapping) or inter.get("passed") is not True:
        raise ServingGateError("Gold-gate receipt is missing a passing `inter_annotator` gate block.")
    if require_full_annotator_coverage:
        try:
            inter_n = int(inter.get("n") or 0)
            missing_ann = int(inter.get("missing_annotators") or 0)
        except (TypeError, ValueError):
            inter_n, missing_ann = 0, -1
        if inter_n < items_count or missing_ann != 0:
            raise ServingGateError(
                f"Gold-gate receipt lacks 100% dual-annotator coverage (paired={inter_n}/{items_count}, missing={missing_ann})."
            )

    tags_block = receipt.get("tags")
    if not isinstance(tags_block, Mapping) or tags_block.get("passed") is not True:
        raise ServingGateError("Gold-gate receipt is missing a passing `tags` gate block.")
    try:
        tags_support = int(tags_block.get("min_tag_support") or 0)
        verified_count = int(
            tags_block.get("tags_with_support")
            if tags_block.get("tags_with_support") is not None
            else (tags_block.get("tags_passing_wilson") or 0)
        )
        passing_wilson = int(
            tags_block.get("tags_passing_wilson")
            if tags_block.get("tags_passing_wilson") is not None
            else verified_count
        )
    except (TypeError, ValueError) as exc:
        raise ServingGateError(f"Invalid `tags` metrics in gold-gate receipt: {exc}") from exc
    if tags_support < min_tag_support_floor:
        raise ServingGateError(
            f"Gold-gate receipt `tags.min_tag_support`={tags_support} < required floor {min_tag_support_floor}."
        )
    if tags_block.get("failed_tags"):
        raise ServingGateError("Gold-gate receipt contains failing tags in `tags.failed_tags`.")
    if verified_count < min_verified_themes or passing_wilson < min_verified_themes:
        raise ServingGateError(
            f"Gold-gate receipt verified/passing theme count ({verified_count}/{passing_wilson}) < required minimum {min_verified_themes}."
        )

    stats = receipt.get("adapter_stats")
    if not isinstance(stats, Mapping):
        raise ServingGateError("Gold-gate receipt is missing `adapter_stats` version binding.")

    mismatches: List[str] = []
    for key in ("provider", "model", "prompt_sha256", "catalog_version", "catalog_sha256"):
        want = str(expected_fingerprint.get(key) or "")
        got = str(stats.get(key) or "")
        if not want or got != want:
            mismatches.append(f"{key}: receipt={got!r} != live={want!r}")
    if mismatches:
        raise ServingGateError("Serving version mismatch against gold-gate receipt: " + "; ".join(mismatches))

    return {
        "approved": True,
        "receipt_path": str(receipt_path),
        "fingerprint": dict(expected_fingerprint),
        "gold_sha256": gold_sha256,
        "items": items_count,
    }


def make_predictor_scorer(
    predictor: OpenAICompatiblePredictor,
    *,
    languages: Optional[Mapping[str, str]] = None,
) -> Tuple[ModelScorerFn, Dict[str, Prediction]]:
    """Adapt an OpenAICompatiblePredictor into TaggerRouter's ModelScorerFn using the same prompt/catalog."""
    cache: Dict[str, Prediction] = {}
    lang_map = languages or {}

    def scorer(
        voice_id: str,
        text: str,
        candidate_theme_ids: Sequence[str],
        catalog: Mapping[str, ThemeDefinition],
    ) -> List[Tuple[str, float, str]]:
        pred = predictor(
            GoldItem(
                item_id=voice_id,
                text=text,
                language=str(lang_map.get(voice_id) or "unknown"),
                sentiment=None,
                nps_class=None,
                tags=None,
            )
        )
        cache[voice_id] = pred
        if pred.is_missing or not pred.tags:
            return []
        ordered = list(pred.tags)
        if pred.first_theme and pred.first_theme in ordered:
            ordered.remove(pred.first_theme)
            ordered.insert(0, pred.first_theme)
        out: List[Tuple[str, float, str]] = []
        for tid in ordered:
            if tid not in catalog:
                continue
            # Never fabricate high confidence: if the model omitted a score, use the 0.70 base floor so
            # P0 high-floor themes (>=0.80/0.85) fail closed and base themes enter the 5% review band.
            conf = float(pred.confidences.get(tid, DEFAULT_CONFIDENCE_FLOOR))
            out.append((tid, conf, "model"))
        return out

    return scorer, cache


def tag_workspace_voices(
    db: Database,
    *,
    tenant_id: str,
    workspace_id: str,
    actor_id: str,
    predictor: Optional[OpenAICompatiblePredictor],
    voice_ids: Optional[Sequence[str]] = None,
    limit: int = 50,
    env: Optional[Mapping[str, str]] = None,
    approval_enabled: Optional[bool] = None,
    receipt_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run gate-verified real model tagging on unlabelled redacted workspace voices."""
    env_map = os.environ if env is None else env
    approved = (
        approval_enabled
        if approval_enabled is not None
        else str(env_map.get("VOC_REAL_TAGGER_ENABLED", "")).strip().lower() == "true"
    )
    resolved_receipt = receipt_path
    if resolved_receipt is None:
        raw_path = str(env_map.get("VOC_TAGGER_GATE_RECEIPT", "")).strip()
        resolved_receipt = Path(raw_path) if raw_path else None

    if predictor is None:
        write_audit_log(
            db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            actor_id=actor_id,
            actor_type="user",
            action="workbench_real_tagging_run",
            resource_type="label_results",
            status="denied",
            details={"reason": "predictor_not_configured"},
        )
        raise ServingGateError("No real tagging predictor configured (missing model API key / provider).")

    fingerprint = predictor.binding_fingerprint()
    try:
        verify_serving_gate_receipt(
            resolved_receipt,
            fingerprint,
            approval_enabled=approved,
        )
    except ServingGateError as exc:
        write_audit_log(
            db,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            actor_id=actor_id,
            actor_type="user",
            action="workbench_real_tagging_run",
            resource_type="label_results",
            status="denied",
            details={"reason": str(exc)},
        )
        raise

    all_voices = db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
    existing_labels = db.tenant_select("label_results", tenant_id=tenant_id, workspace_id=workspace_id)
    labelled_voice_ids = {str(lb["voice_id"]) for lb in existing_labels}

    wanted_set = set(str(v) for v in voice_ids) if voice_ids else None
    targets = [
        v
        for v in all_voices
        if (wanted_set is None or str(v["voice_id"]) in wanted_set)
        and str(v["voice_id"]) not in labelled_voice_ids
    ][: max(1, min(int(limit), 200))]

    if not targets:
        return {
            "status": "no_unlabelled_voices",
            "processed_voices": 0,
            "labels_written": 0,
            "review_sampled": 0,
            "route": "API2",
            "model_binding": fingerprint,
        }

    lang_map = {str(v["voice_id"]): str(v.get("source_lang") or "unknown") for v in targets}
    scorer, pred_cache = make_predictor_scorer(predictor, languages=lang_map)
    router = TaggerRouter(model_scorer=scorer)
    batch_items = [{"voice_id": str(v["voice_id"]), "text": str(v["content_redacted"])} for v in targets]
    batch_res = router.tag_batch(batch_items)

    model_version = f"{fingerprint['provider']}:{fingerprint['model']}@{fingerprint['prompt_sha256']}"
    labels_written = 0
    with db.transaction():
        for out in batch_res.outputs:
            pred = pred_cache.get(out.voice_id)
            overall_sent = (pred.sentiment if pred and pred.sentiment else "neutral")
            theme_sents = pred.theme_sentiments if pred else {}
            for lbl in out.label_results:
                sent = str(theme_sents.get(lbl.theme_id) or overall_sent)
                intent = "defect" if sent == "negative" else ("praise" if sent == "positive" else "general")
                theme_def = router.themes.get(lbl.theme_id)
                if theme_def is not None:
                    db.execute(
                        """
                        INSERT OR IGNORE INTO theme_trees (
                            theme_id, tenant_id, workspace_id, layer, parent_id,
                            name_cn, name_en, definition, dept_owner, risk_level,
                            gate_status, confidence_floor
                        ) VALUES (?, ?, ?, 'core', NULL, ?, ?, ?, ?, ?, 'passed', ?)
                        """,
                        (
                            theme_def.theme_id,
                            tenant_id,
                            workspace_id,
                            theme_def.name_cn,
                            theme_def.name_en,
                            theme_def.definition,
                            theme_def.dept_owner,
                            theme_def.risk_level,
                            float(theme_def.confidence_floor),
                        ),
                    )
                label_id = f"lbl_{uuid.uuid4().hex[:12]}"
                db.execute(
                    """
                    INSERT INTO label_results (
                        label_id, tenant_id, workspace_id, voice_id, theme_id,
                        sentiment, intensity, intent, persona, confidence,
                        label_method, is_countable, model_version, api_route
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'model', 1, ?, ?)
                    """,
                    (
                        label_id,
                        tenant_id,
                        workspace_id,
                        out.voice_id,
                        lbl.theme_id,
                        sent,
                        4 if sent == "negative" else 3,
                        intent,
                        "buyer",
                        round(float(lbl.confidence), 4),
                        model_version,
                        batch_res.route,
                    ),
                )
                labels_written += 1

    write_audit_log(
        db,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        actor_id=actor_id,
        actor_type="user",
        action="workbench_real_tagging_run",
        resource_type="label_results",
        status="allowed",
        details={
            "processed_voices": len(targets),
            "labels_written": labels_written,
            "review_sampled": len(batch_res.human_review_queue),
            "route": batch_res.route,
            "model_version": model_version,
        },
    )
    return {
        "status": "completed",
        "processed_voices": len(targets),
        "labels_written": labels_written,
        "review_sampled": len(batch_res.human_review_queue),
        "route": batch_res.route,
        "api1_batch_job_id": batch_res.api1_batch_job_id,
        "model_binding": fingerprint,
        "adapter_stats": predictor.stats_dict(),
    }
