"""Unified Ingest Gate: PII Redaction + Text Normalization + Content Language Detection + 5-Rule Translation QC.

Reusable across live API ingestion, CSV uploads, and offline external SQLite imports so
every voice entering the workbench passes the exact same privacy and translation bar.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from backend.core.pii import assert_zero_pii, redact_pii
from backend.core.text_clean import (
    detect_language_code,
    has_chinese_chars,
    normalize_voice_text,
    validate_translation_zh,
)


def apply_ingest_gate_to_voice(
    *,
    content: str,
    translated_zh: Optional[str] = None,
    country_code: Optional[str] = None,
    fallback_lang: str = "en",
    check_bottle_washer_terms: bool = False,
) -> Dict[str, Any]:
    """Run the full 4-stage ingest gate on a single customer voice record."""
    # Stage 1: PII-First redaction (twice across normalization to catch newly exposed boundaries)
    redacted_1, pii_hits_1 = redact_pii(str(content or ""))
    cleaned = normalize_voice_text(redacted_1)
    redacted_2, pii_hits_2 = redact_pii(cleaned)
    final_content = normalize_voice_text(redacted_2)

    # Stage 2: Redact & clean translated_zh as well (convert literal \n to real newline)
    zh_raw = str(translated_zh or "").replace("\\n", "\n").strip()
    zh_redacted = ""
    if zh_raw:
        zh_r1, _ = redact_pii(zh_raw)
        zh_r2, _ = redact_pii(normalize_voice_text(zh_r1))
        zh_redacted = normalize_voice_text(zh_r2)

    # Stage 3: Content-driven language detection (placeholder-stripped)
    lang_code, locale = detect_language_code(
        final_content,
        fallback_country=country_code,
    )

    # Stage 4: 5-rule translation quality gate
    zh_valid, zh_issues = validate_translation_zh(
        final_content,
        zh_redacted,
        check_bottle_washer_terms=check_bottle_washer_terms,
    )
    translation_status = "passed" if zh_valid else "needs_translation"

    return {
        "content_redacted": final_content,
        "translated_zh": zh_redacted if zh_valid else zh_redacted,
        "source_lang": lang_code,
        "locale": locale,
        "pii_redactions": pii_hits_1 + pii_hits_2,
        "translation_status": translation_status,
        "translation_issues": zh_issues,
    }


def scan_and_clean_sqlite_db(
    db_path: str | Path,
    *,
    apply_changes: bool = False,
    check_bottle_washer_terms: bool = False,
    translation_overrides: Optional[Mapping[str, str]] = None,
) -> Dict[str, Any]:
    """Audit (and optionally update in-place) all `voices` in a SQLite DB through the ingest gate."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    overrides = dict(translation_overrides or {})

    tenant_ids = [
        str(r[0]) for r in conn.execute("SELECT tenant_id FROM tenants ORDER BY tenant_id").fetchall()
    ]
    rows: List[sqlite3.Row] = []
    for tid in tenant_ids:
        rows.extend(
            conn.execute(
                "SELECT voice_id, tenant_id, source_domain, source_lang, country_code, content_redacted, translated_zh "
                "FROM voices WHERE tenant_id = ?",
                (tid,),
            ).fetchall()
        )

    updated_content = 0
    updated_zh = 0
    updated_lang = 0
    pii_leaks_remaining: List[Tuple[str, str]] = []
    failing_translations: List[Dict[str, Any]] = []

    for r in rows:
        vid = r["voice_id"]
        tid = r["tenant_id"]
        orig_content = r["content_redacted"] or ""
        orig_zh = overrides.get(vid, r["translated_zh"] or "")
        gated = apply_ingest_gate_to_voice(
            content=orig_content,
            translated_zh=orig_zh,
            country_code=r["country_code"],
            fallback_lang=r["source_lang"] or "en",
            check_bottle_washer_terms=check_bottle_washer_terms,
        )

        # Verify zero PII after gating
        try:
            assert_zero_pii(gated["content_redacted"])
            if gated["translated_zh"]:
                assert_zero_pii(gated["translated_zh"])
        except Exception as exc:
            pii_leaks_remaining.append((vid, str(exc)))

        if gated["translation_status"] != "passed":
            failing_translations.append(
                {
                    "voice_id": vid,
                    "source_domain": r["source_domain"],
                    "source_lang": gated["source_lang"],
                    "issues": gated["translation_issues"],
                    "content_redacted": gated["content_redacted"],
                    "translated_zh": gated["translated_zh"],
                }
            )

        if apply_changes:
            changed = False
            if gated["content_redacted"] != orig_content:
                updated_content += 1
                changed = True
            if gated["translated_zh"] != (r["translated_zh"] or ""):
                updated_zh += 1
                changed = True
            if gated["source_lang"] != (r["source_lang"] or ""):
                updated_lang += 1
                changed = True
            if changed:
                conn.execute(
                    "UPDATE voices SET content_redacted = ?, translated_zh = ?, source_lang = ? "
                    "WHERE tenant_id = ? AND voice_id = ?",
                    (gated["content_redacted"], gated["translated_zh"], gated["source_lang"], tid, vid),
                )

    if apply_changes:
        conn.commit()
    conn.close()

    return {
        "total_voices": len(rows),
        "updated_content": updated_content,
        "updated_zh": updated_zh,
        "updated_lang": updated_lang,
        "pii_leaks_remaining_count": len(pii_leaks_remaining),
        "pii_leaks_remaining": pii_leaks_remaining[:20],
        "failing_translations_count": len(failing_translations),
        "failing_translations": failing_translations,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run unified VOC ingest gate on a SQLite workbench DB.")
    parser.add_argument("--db", required=True, help="Path to SQLite database")
    parser.add_argument("--apply", action="store_true", help="Apply cleaned/redacted values back to DB")
    parser.add_argument("--bottle-washer-terms", action="store_true", help="Check bottle washer mistranslations")
    parser.add_argument("--translations-json", default="", help="Optional JSON map {voice_id: zh} to apply")
    parser.add_argument("--export-failing", default="", help="Optional output JSON path for failing translations")
    args = parser.parse_args()

    overrides = {}
    if args.translations_json:
        overrides = json.loads(Path(args.translations_json).read_text(encoding="utf-8"))

    res = scan_and_clean_sqlite_db(
        args.db,
        apply_changes=args.apply,
        check_bottle_washer_terms=args.bottle_washer_terms,
        translation_overrides=overrides,
    )
    if args.export_failing:
        Path(args.export_failing).write_text(
            json.dumps(res["failing_translations"], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    summary = {k: v for k, v in res.items() if k != "failing_translations"}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
