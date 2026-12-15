"""字典与维度数据加载器：一次性加载，进程内缓存。"""
from __future__ import annotations

import csv
import hashlib
import json
import logging
import os
import re
from contextlib import closing
from functools import lru_cache
from pathlib import Path

import psycopg2

from voc_dictionary.candidate_selector import (
    EXCLUDED_TAG_NATURES,
    FALLBACK_BUCKET_TAG_IDS,
    CandidateSelector,
)
from voc_dictionary.release import (
    ReleaseContractError,
    UnifiedReleaseManifest,
    load_release_manifest,
)

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[3]


def _resolve_asset(env_name: str, filename: str) -> Path:
    configured = os.getenv(env_name)
    if configured:
        return Path(configured).expanduser().resolve()

    candidates = (
        ROOT / "system_data/dim_registry/current" / filename,
        ROOT / "dictionaries" / filename,
        ROOT / "deploy/voc-nps-service/dictionaries" / filename,
        ROOT / "system_data/main_dim/output/dictionaries" / filename,
        ROOT / "system_data/dim_data/brand" / filename,
        ROOT / "system_data/dim_data/product" / filename,
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


DICT_CSV = _resolve_asset("NPS_TAG_DICTIONARY_PATH", "dim_tag_v7.4_theme_closed_set.csv")
PERSONA_CSV = _resolve_asset("NPS_PERSONA_DICTIONARY_PATH", "dim_persona_v1.csv")
SENTIMENT_CSV = _resolve_asset(
    "NPS_SENTIMENT_DICTIONARY_PATH", "dim_voc_sentiment_v1.csv"
)
BRAND_CSV = _resolve_asset("NPS_BRAND_DICTIONARY_PATH", "dim_brand.csv")
SPU_CSV = _resolve_asset("NPS_SPU_DICTIONARY_PATH", "dim_spu_enriched.csv")

_DEFAULT_HOLISTIC_EXCLUSIONS = ""
_EXCLUDED_HOLISTIC_TAG_IDS: frozenset[str] = frozenset(
    tid.strip()
    for tid in os.getenv("NPS_EXCLUDED_HOLISTIC_TAGS", _DEFAULT_HOLISTIC_EXCLUSIONS).split(",")
    if tid.strip()
)

_BUILTIN_BRANDS = (
    "Momcozy",
    "Spectra",
    "Elvie",
    "Willow",
    "Medela",
    "Haakaa",
    "Lansinoh",
    "BabyBjorn",
    "Ergobaby",
    "Nanit",
    "Owlet",
    "Tommee Tippee",
    "Philips Avent",
)
_BUILTIN_BRAND_DISPLAY = {brand.casefold(): brand for brand in _BUILTIN_BRANDS}

_DB_DSN: dict | None = None
_DEPENDENCY_STATUS = {
    "tag_dictionary": "not_loaded",
    "persona_dictionary": "not_loaded",
    "sentiment_dictionary": "not_loaded",
    "release_manifest": "not_loaded",
    "brand_db": "not_checked",
    "spu_db": "not_checked",
}


def _read_optional_secret(path_env: str) -> str | None:
    path_value = os.getenv(path_env)
    if not path_value:
        return None
    value = Path(path_value).read_text(encoding="utf-8").strip()
    return value or None


def _get_db_dsn() -> dict:
    global _DB_DSN
    if _DB_DSN is None:
        password = os.getenv("VOC_DB_PASSWORD") or _read_optional_secret(
            "VOC_DB_PASSWORD_FILE"
        )
        required = {
            "host": os.getenv("VOC_DB_HOST"),
            "port": os.getenv("VOC_DB_PORT", "5432"),
            "dbname": os.getenv("VOC_DB_NAME"),
            "user": os.getenv("VOC_DB_USER"),
            "password": password,
        }
        if any(not value for value in required.values()):
            raise RuntimeError("optional_voc_database_not_configured")
        _DB_DSN = {
            **required,
            "connect_timeout": int(os.getenv("VOC_DB_CONNECT_TIMEOUT", "3")),
        }
    return _DB_DSN


def get_dependency_status() -> dict[str, str]:
    return dict(_DEPENDENCY_STATUS)


def _canonical_json_sha256(payload: object) -> str:
    encoded = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


# ── 标签字典 ──────────────────────────────────────────────────────────────────

_VALID_INTENSITIES = frozenset({
    "strong_promoter", "mild_promoter", "neutral",
    "mild_detractor", "strong_detractor",
})


@lru_cache(maxsize=1)
def load_tag_dict() -> dict[str, dict]:
    with open(DICT_CSV, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    result = {}
    invalid_intensity_count = 0
    for r in rows:
        if r.get("tag_status", "") in ("inactive", "internal"):
            continue
        if r["tag_id"].startswith("L0-BRD-"):
            continue
        if r["tag_id"] in _EXCLUDED_HOLISTIC_TAG_IDS:
            continue
        result[r["tag_id"]] = r
        # 启动时校验 sentiment_intensity 合法性，非法值静默计 0.0 会造成计分错误
        intensity = r.get("sentiment_intensity", "neutral") or "neutral"
        if intensity not in _VALID_INTENSITIES:
            invalid_intensity_count += 1
            log.warning(
                "tag_dict_invalid_intensity tag_id=%s intensity=%r "
                "will score as 0.0 (neutral) — fix the dictionary",
                r["tag_id"], intensity,
            )
    if not result:
        raise RuntimeError("tag_dictionary_has_no_eligible_tags")
    _DEPENDENCY_STATUS["tag_dictionary"] = "ready"
    log.info(
        "标签字典加载: %d 个有效标签（已排除 L0-BRD-* / inactive / internal）"
        "，intensity 非法值: %d 个",
        len(result), invalid_intensity_count,
    )
    return result


@lru_cache(maxsize=1)
def load_release_contract() -> UnifiedReleaseManifest:
    """Verify the manifest, all three assets, and the exact eligible closed set."""

    manifest = load_release_manifest()
    manifest.verify_assets(
        tag_dictionary=DICT_CSV,
        persona_dictionary=PERSONA_CSV,
        sentiment_dictionary=SENTIMENT_CSV,
    )
    tag_ids = sorted(load_tag_dict())
    eligible_payload = {
        "schema_version": "voc.eligible-tag-ids.v1",
        "release_id": manifest.release_id,
        "statuses": list(manifest.eligible_statuses),
        "excluded_prefixes": list(manifest.excluded_prefixes),
        "tag_ids": tag_ids,
    }
    # `tag_ids` is every id in the loaded dictionary, so it must be checked against
    # the dictionary fields. It was previously compared to eligible_tag_count, which
    # made that field mean "ids in the file" here and "attribution-eligible" in the
    # release manifests.
    if len(tag_ids) != manifest.tag_dictionary_id_count:
        raise ReleaseContractError("release_tag_dictionary_id_count_mismatch")
    if _canonical_json_sha256(eligible_payload) != manifest.tag_dictionary_ids_sha256:
        raise ReleaseContractError("release_tag_dictionary_ids_mismatch")
    _DEPENDENCY_STATUS["release_manifest"] = "ready"
    return manifest


@lru_cache(maxsize=1)
def load_candidate_selector() -> CandidateSelector:
    load_release_contract()
    return CandidateSelector(load_tag_dict().values())


@lru_cache(maxsize=1)
def build_prompt_tag_list(max_tags: int = 800) -> str:
    tag_dict = load_tag_dict()
    scope_order = {
        "L0-通用": 0,
        "L1-品线专属": 1,
        "L2-品类专属": 2,
        "L2-SPU专属": 3,
    }
    all_tags = sorted(
        (
            (tid, row)
            for tid, row in tag_dict.items()
            if str(row.get("tag_nature", "")) not in EXCLUDED_TAG_NATURES
            and tid not in FALLBACK_BUCKET_TAG_IDS
        ),
        key=lambda item: (scope_order.get(item[1].get("tag_scope", ""), 99), item[0]),
    )
    if len(all_tags) > max_tags:
        raise RuntimeError(
            f"eligible_tag_count_exceeds_prompt_limit:{len(all_tags)}>{max_tags}"
        )
    return "\n".join(f"{tid}({row['name_cn']})" for tid, row in all_tags)


# ── Persona 字典 ──────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def load_persona_dict() -> list[dict]:
    with open(PERSONA_CSV, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise RuntimeError("persona_dictionary_is_empty")
    _DEPENDENCY_STATUS["persona_dictionary"] = "ready"
    log.info("画像字典加载: %d 个 persona", len(rows))
    return rows


@lru_cache(maxsize=1)
def load_sentiment_dict() -> dict[str, dict]:
    with open(SENTIMENT_CSV, encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    result = {row.get("name_cn", "").strip(): row for row in rows}
    expected = {"强烈推荐", "喜欢", "一般", "不喜欢", "强烈不推荐"}
    if set(result) != expected:
        raise RuntimeError("sentiment_dictionary_levels_invalid")
    _DEPENDENCY_STATUS["sentiment_dictionary"] = "ready"
    log.info("情感字典加载: %d 个档位", len(result))
    return result


@lru_cache(maxsize=1)
def build_persona_list() -> str:
    personas = load_persona_dict()
    lines = []
    for p in personas:
        pid   = p.get("persona_id", "")
        pname = p.get("persona_name", "")
        dim   = p.get("dimension", "")
        lines.append(f"{pid}({pname}/{dim})")
    return "\n".join(lines)


def _persona_keywords(row: dict) -> tuple[str, ...]:
    value = row.get("keywords", "")
    try:
        decoded = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        decoded = re.split(r"[;|\n]", str(value or ""))
    if not isinstance(decoded, list):
        decoded = [decoded]
    return tuple(
        " ".join(str(item).casefold().split())
        for item in decoded
        if len(str(item).strip()) >= 2
    )


def select_persona_candidates(text: str, *, limit: int = 20) -> tuple[dict, ...]:
    """Rule-first persona shortlist; no evidence means the provider must return null."""

    normalized = " ".join(text.casefold().split())
    ranked: list[tuple[int, str, dict]] = []
    for row in load_persona_dict():
        matched = tuple(
            keyword for keyword in _persona_keywords(row) if keyword in normalized
        )
        if not matched:
            continue
        ranked.append((len(matched), row.get("persona_id", ""), {**row, "matched": matched}))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return tuple(item[2] for item in ranked[: max(0, limit)])


def render_persona_candidates(candidates: tuple[dict, ...]) -> str:
    lines = []
    for row in candidates:
        payload = {
            "persona_id": row.get("persona_id", ""),
            "name": row.get("persona_name", ""),
            "dimension": row.get("dimension", ""),
            "definition": " ".join(row.get("definition", "").split())[:96],
            "evidence": list(row.get("matched", ()))[:3],
        }
        lines.append(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    return "\n".join(lines)


# ── 品牌识别 ─────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def load_brand_patterns() -> tuple[dict[str, tuple[int, str]], re.Pattern[str]]:
    brands: list[str] = []

    if BRAND_CSV.is_file():
        with open(BRAND_CSV, encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                name = (row.get("brand_name") or "").strip()
                if name and 4 <= len(name) <= 50:
                    if name.isupper():
                        name = _BUILTIN_BRAND_DISPLAY.get(name.casefold(), name)
                    brands.append(name)
        if brands:
            _DEPENDENCY_STATUS["brand_db"] = "csv_loaded"
            log.info("品牌字典从CSV加载: %d 个品牌", len(brands))

    if not brands:
        try:
            with closing(psycopg2.connect(**_get_db_dsn())) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT brand_name FROM dim_brand WHERE status='active'")
                    brands = [r[0] for r in cur.fetchall() if r[0]]
            if not brands:
                raise RuntimeError("dim_brand_has_no_active_rows")
            _DEPENDENCY_STATUS["brand_db"] = "ready"
        except Exception as exc:
            _DEPENDENCY_STATUS["brand_db"] = "fallback"
            log.warning(
                "dim_brand CSV and DB both unavailable; using built-in patterns error_type=%s",
                type(exc).__name__,
            )
            brands = list(_BUILTIN_BRANDS)

    brands.sort(key=len, reverse=True)
    ranked_by_casefold: dict[str, tuple[int, str]] = {}
    for brand in brands:
        casefolded = brand.casefold()
        if casefolded not in ranked_by_casefold:
            ranked_by_casefold[casefolded] = (len(ranked_by_casefold), brand)
    combined_pattern = re.compile(
        r"\b(?:"
        + "|".join(
            re.escape(brand) for _, brand in ranked_by_casefold.values()
        )
        + r")\b",
        re.IGNORECASE,
    )
    return ranked_by_casefold, combined_pattern


def detect_brand(text: str) -> str | None:
    if not text:
        return None
    ranked_by_casefold, pattern = load_brand_patterns()
    best_match: tuple[int, str] | None = None
    search_start = 0
    while search_start < len(text):
        match = pattern.search(text, search_start)
        if match is None:
            break
        ranked = ranked_by_casefold.get(match.group(0).casefold())
        if ranked is not None and (
            best_match is None or ranked[0] < best_match[0]
        ):
            best_match = ranked
            if ranked[0] == 0:
                break
        search_start = match.start() + 1
    return best_match[1] if best_match is not None else None


# ── SPU 识别 ──────────────────────────────────────────────────────────────────

_SPU_ACCESSORY_MARKERS = (
    "主机",
    "鸭嘴阀",
    "法兰",
    "硅胶塞",
    "配件",
    "奶碗",
    "贴纸",
    "展示台",
    "收纳包",
)


def _is_spu_accessory_name(spu_name: str) -> bool:
    return any(marker in spu_name for marker in _SPU_ACCESSORY_MARKERS)

@lru_cache(maxsize=1)
def load_spu_patterns() -> list[tuple[str, str, str]]:
    spu_rows: list[tuple[str, str, str]] = []

    if SPU_CSV.is_file():
        with open(SPU_CSV, encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                code = (row.get("spu_code") or "").strip()
                name = (row.get("spu_name") or "").strip()
                if code and name:
                    spu_rows.append((code, name, (row.get("brand_name") or "").strip()))
        if spu_rows:
            _DEPENDENCY_STATUS["spu_db"] = "csv_loaded"
            log.info("SPU字典从CSV加载: %d 行", len(spu_rows))

    if not spu_rows:
        try:
            with closing(psycopg2.connect(**_get_db_dsn())) as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT spu_code, spu_name, brand
                        FROM dim_asin_spu
                        WHERE spu_code IS NOT NULL AND spu_name IS NOT NULL
                        GROUP BY spu_code, spu_name, brand
                    """)
                    spu_rows = cur.fetchall()
            _DEPENDENCY_STATUS["spu_db"] = "ready" if spu_rows else "empty"
        except Exception as exc:
            _DEPENDENCY_STATUS["spu_db"] = "unavailable"
            log.warning("dim_asin_spu unavailable error_type=%s", type(exc).__name__)
            spu_rows = []

    kw_to_candidates: dict[str, set[tuple[str, str]]] = {}
    for spu_code, spu_name, brand in spu_rows:
        tokens = re.findall(r'\b([A-Z][0-9]+(?:\s*Pro)?|Air\s*[0-9]+|S[0-9]+\s*Pro)\b', str(spu_name))
        for token in tokens:
            kw = token.strip()
            if len(kw) < 2:
                continue
            kw_to_candidates.setdefault(kw, set()).add(
                (str(spu_code), str(spu_name)[:60])
            )

    kw_to_entry: dict[str, tuple[str, str]] = {}
    skipped_count = 0
    for kw, candidates in kw_to_candidates.items():
        product_candidates = sorted(
            candidate
            for candidate in candidates
            if not _is_spu_accessory_name(candidate[1])
        )
        if len(product_candidates) == 1:
            kw_to_entry[kw] = product_candidates[0]
        else:
            skipped_count += 1

    patterns = [(kw, code, name) for kw, (code, name) in kw_to_entry.items()]
    patterns.sort(key=lambda x: len(x[0]), reverse=True)
    log.info(
        "SPU 关键词: %d 个，配件或歧义关键词跳过: %d 个",
        len(patterns),
        skipped_count,
    )
    return patterns


def detect_spu(text: str) -> str | None:
    if not text:
        return None
    for keyword, spu_id, spu_name in load_spu_patterns():
        if re.search(rf"\b{re.escape(keyword)}\b", text, re.IGNORECASE):
            return spu_name
    return None


# ── tag_quality 计算 ──────────────────────────────────────────────────────────

_PRIORITY_SCORE = {"P0": 1.0, "P1": 0.85, "P2": 0.70}
_INTENSITY_SCORE = {
    "strong_promoter": 1.0, "strong_detractor": 1.0,
    "mild_promoter": 0.7,  "mild_detractor": 0.7,
    "neutral": 0.5,
}


def compute_tag_quality(tag_row: dict, confidence: float) -> str:
    pri_score = _PRIORITY_SCORE.get(tag_row.get("default_priority", "P2"), 0.70)
    int_score = _INTENSITY_SCORE.get(tag_row.get("sentiment_intensity", "neutral"), 0.5)
    score = 0.4 * pri_score + 0.4 * confidence + 0.2 * int_score
    if score >= 0.80:
        return "high"
    if score >= 0.60:
        return "medium"
    return "low"
