"""Real first-use onboarding flow (D15): URL parsing, monitored product registration,
competitor suggestions, primary goal persistence, and real review-count progress.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlparse

from ..core.auth_rbac import write_audit_log
from ..core.db import Database
from ..core.pii import PIILeakError, assert_zero_pii, redact_pii

PRIMARY_GOALS: Tuple[Dict[str, str], ...] = (
    {
        "key": "safety_rating",
        "label": "优先守住安全底线与星级稳定（P0 风险预警）",
        "desc": "第一时间捕捉过热、漏液、过敏等高风险差评并置顶提醒。",
    },
    {
        "key": "returns_service",
        "label": "降低无故障退货与客服高频重复咨询",
        "desc": "识别安装困惑、配件兼容与预期落差，减少退货与客服进线。",
    },
    {
        "key": "competitor_selling_points",
        "label": "对比核心竞品，提炼本品差异化卖点",
        "desc": "找出本品最被认可的优势与竞品高频短板，沉淀主图与详情页素材。",
    },
    {
        "key": "effect_review",
        "label": "持续跟踪改良动作落地后的 21 天口碑变化",
        "desc": "把问题交给 Sage App 专家执行，并回看差评率与星级改善效果。",
    },
)
VALID_GOAL_KEYS = frozenset(g["key"] for g in PRIMARY_GOALS)
VALID_ROLES = frozenset({"老板", "产品", "品牌", "运营", "客服"})

_AMAZON_DOMAINS: Dict[str, Tuple[str, str]] = {
    "amazon.com": ("amazon.com", "US"),
    "amazon.de": ("amazon.de", "DE"),
    "amazon.co.jp": ("amazon.co.jp", "JP"),
    "amazon.co.uk": ("amazon.co.uk", "UK"),
    "amazon.fr": ("amazon.fr", "FR"),
    "amazon.es": ("amazon.es", "ES"),
    "amazon.it": ("amazon.it", "IT"),
    "amazon.ca": ("amazon.ca", "CA"),
}
_AMAZON_ASIN_PATH_RE = re.compile(r"/(?:dp|gp/product|gp/aw/d|product)/([A-Z0-9]{10})(?:[/?#]|$)", re.IGNORECASE)
_BARE_ASIN_RE = re.compile(r"^B0[A-Z0-9]{8}$", re.IGNORECASE)
_WALMART_ID_RE = re.compile(r"/ip/(?:[^/?#]+/)?(\d{6,14})(?:[/?#]|$)")
_SHOPIFY_HANDLE_RE = re.compile(r"/products/([A-Za-z0-9][A-Za-z0-9_-]{1,120})(?:[/?#]|$)")
_HOST_COUNTRY_HINTS = (
    (".co.jp", "JP"),
    (".jp", "JP"),
    (".de", "DE"),
    (".co.uk", "UK"),
    (".uk", "UK"),
    (".fr", "FR"),
    (".es", "ES"),
    (".it", "IT"),
    (".ca", "CA"),
)

COLLECTION_TRIGGER_NOTE = (
    "已登记监测商品并预留公开评论自动采集队列，通道就绪后将自动拉取最新真实评价。"
)


def _slug_to_title(slug: str) -> str:
    cleaned = re.sub(r"[-_]+", " ", slug).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:80] if cleaned else ""


def _guess_country(host: str) -> str:
    h = host.lower()
    for suffix, code in _HOST_COUNTRY_HINTS:
        if h.endswith(suffix):
            return code
    return "US"


def parse_product_link(raw_input: str) -> Tuple[Optional[Dict[str, str]], Optional[str]]:
    """Parse an Amazon ASIN/URL, Shopify /products/<handle> URL, or Walmart /ip/<id> URL.

    Returns (parsed_dict, None) on success or (None, clear_chinese_error) when invalid.
    """
    text = str(raw_input or "").strip()
    if not text:
        return None, "请输入商品链接或 Amazon ASIN（支持 Amazon、Shopify、Walmart）。"

    # 1) Bare Amazon ASIN (e.g. B0WS000001)
    if _BARE_ASIN_RE.match(text):
        asin = text.upper()
        return {
            "platform": "amazon",
            "site": "amazon.com",
            "country_code": "US",
            "sku": asin,
            "suggested_title": f"Amazon 商品 {asin}",
            "platform_label": "Amazon",
        }, None

    # Prepend scheme if user pasted domain without https://
    candidate = text if re.match(r"^https?://", text, re.IGNORECASE) else f"https://{text}"
    parsed = urlparse(candidate)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = parsed.path or ""

    if not host or "." not in host:
        return (
            None,
            "链接格式无效：请粘贴完整的 Amazon 商品链接（含 /dp/ASIN 或直接输入 B0 开头的 10 位 ASIN）、"
            "Shopify 商品页（含 /products/商品路径）或 Walmart 商品页（含 /ip/商品编号）。",
        )

    # 2) Amazon URL
    for dom, (site, country) in _AMAZON_DOMAINS.items():
        if host == dom or host.endswith("." + dom):
            m = _AMAZON_ASIN_PATH_RE.search(path)
            if not m:
                return (
                    None,
                    "未在 Amazon 链接中识别到 10 位 ASIN（通常位于 /dp/ 或 /gp/product/ 后），请检查后重新粘贴。",
                )
            asin = m.group(1).upper()
            # Optional slug before /dp/
            pre_dp = path.split("/dp/", 1)[0].strip("/") if "/dp/" in path else ""
            slug = pre_dp.rsplit("/", 1)[-1] if pre_dp and not pre_dp.startswith("gp") else ""
            title = _slug_to_title(slug) or f"Amazon 商品 {asin}"
            return {
                "platform": "amazon",
                "site": site,
                "country_code": country,
                "sku": asin,
                "suggested_title": title,
                "platform_label": "Amazon",
            }, None

    # 3) Walmart URL
    if host == "walmart.com" or host.endswith(".walmart.com"):
        m = _WALMART_ID_RE.search(path)
        if not m:
            return (
                None,
                "未在 Walmart 链接中识别到商品编号（通常位于 /ip/ 后，如 /ip/商品名/123456789），请检查后重新粘贴。",
            )
        item_id = m.group(1)
        parts = [p for p in path.split("/") if p]
        slug = parts[1] if len(parts) >= 3 and parts[0] == "ip" and parts[1] != item_id else ""
        title = _slug_to_title(slug) or f"Walmart 商品 {item_id}"
        return {
            "platform": "walmart",
            "site": "walmart.com",
            "country_code": "US",
            "sku": item_id,
            "suggested_title": title,
            "platform_label": "Walmart",
        }, None

    # 4) Shopify product URL (/products/<handle>)
    m = _SHOPIFY_HANDLE_RE.search(path)
    if m:
        handle = m.group(1)
        title = _slug_to_title(handle) or f"Shopify 商品 {handle}"
        return {
            "platform": "shopify",
            "site": host,
            "country_code": _guess_country(host),
            "sku": handle,
            "suggested_title": title,
            "platform_label": "Shopify",
        }, None

    return (
        None,
        "暂不支持该链接格式：当前仅识别 Amazon（/dp/ASIN 或 B0 开头 10 位 ASIN）、"
        "Shopify（包含 /products/ 的商品地址）与 Walmart（包含 /ip/商品编号）。",
    )


def trigger_public_collection(
    tenant_id: str,
    workspace_id: str,
    product_ids: Sequence[str],
    platform: str,
    *,
    db: Optional[Database] = None,
    source_system: str = "dih",
) -> Dict[str, Any]:
    """Create a tenant-scoped public-collection job record (pending DIH test integration, B6/T2).

    When `db` is supplied, persists a real `collection_jobs` row ready for DIH submission or
    controlled-test batch ingestion via `ingest_collection_batch`. Never fabricates review rows.
    """
    job_id = f"cjob_{uuid.uuid4().hex[:12]}"
    clean_ids = [str(pid) for pid in product_ids if str(pid).strip()]
    status = "queued_pending_dih"
    if db is not None:
        with db.transaction():
            db.execute(
                """
                INSERT INTO collection_jobs (
                    job_id, tenant_id, workspace_id, platform, source_system,
                    product_ids_json, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job_id,
                    tenant_id,
                    workspace_id,
                    platform,
                    source_system,
                    json.dumps(clean_ids, ensure_ascii=False),
                    status,
                ),
            )
    return {
        "job_id": job_id,
        "status": status,
        "source_system": source_system,
        "confirmed": False,
        "confirmation_tag": "等待自动采集对接",
        "platform": platform,
        "tenant_id": tenant_id,
        "workspace_id": workspace_id,
        "queued_product_ids": clean_ids,
        "note": COLLECTION_TRIGGER_NOTE,
    }


def list_collection_jobs(
    db: Database,
    tenant_id: str,
    workspace_id: str,
) -> Dict[str, Any]:
    """Return this workspace's public-collection jobs ordered by newest first."""
    rows = db.tenant_select(
        "collection_jobs",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        order_by="created_at DESC",
    )
    jobs = []
    for r in rows:
        try:
            pids = json.loads(r.get("product_ids_json") or "[]")
        except json.JSONDecodeError:
            pids = []
        jobs.append(
            {
                "job_id": r["job_id"],
                "platform": r["platform"],
                "source_system": r["source_system"],
                "product_ids": pids,
                "status": r["status"],
                "ingested_count": int(r.get("ingested_count") or 0),
                "duplicate_skipped_count": int(r.get("duplicate_skipped_count") or 0),
                "pii_rejected_count": int(r.get("pii_rejected_count") or 0),
                "error_message": r.get("error_message"),
                "created_at": r.get("created_at"),
                "updated_at": r.get("updated_at"),
            }
        )
    return {"jobs": jobs}


def ingest_collection_batch(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    actor_id: str,
    params: Mapping[str, Any],
) -> Tuple[int, Dict[str, Any]]:
    """Consume a redacted/raw public-collection batch (DIH or controlled test) into `voices`.

    Enforces:
    - Strict tenant/workspace ownership of `job_id` and every `product_id`.
    - Mandatory PII-first redaction + zero-PII assertion (rejects items that still trip PII checks).
    - Idempotent deduplication by tenant-scoped `dedup_hash`.
    - Marks no fake labels: ingested rows remain unlabelled until an approved model tags them.
    """
    raw_items = params.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        return 400, {"error": "bad_request", "message": "items must be a non-empty list of collected reviews"}

    job_id = str(params.get("job_id") or "").strip() or None
    if job_id is not None:
        job_rows = db.tenant_select(
            "collection_jobs",
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            where="job_id = ?",
            params=(job_id,),
        )
        if not job_rows:
            return 404, {"error": "not_found", "message": f"Collection job '{job_id}' not found"}

    products = db.tenant_select("monitored_products", tenant_id=tenant_id, workspace_id=workspace_id)
    prod_by_id = {str(p["product_id"]): p for p in products}
    prod_by_sku = {str(p.get("external_sku_or_asin") or "").upper(): p for p in products if p.get("external_sku_or_asin")}

    existing_voices = db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
    seen_hashes = {str(v.get("dedup_hash") or "") for v in existing_voices if v.get("dedup_hash")}

    ingested = 0
    dup_skipped = 0
    pii_rejected = 0
    invalid_product = 0
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    with db.transaction():
        for entry in raw_items:
            if not isinstance(entry, Mapping):
                continue
            pid = str(entry.get("product_id") or "").strip()
            sku = str(entry.get("sku") or entry.get("asin") or "").strip().upper()
            prod = prod_by_id.get(pid) if pid else prod_by_sku.get(sku)
            if prod is None:
                invalid_product += 1
                continue

            raw_text = str(entry.get("text") or entry.get("content") or "").strip()
            if not raw_text:
                continue
            redacted, findings_cnt = redact_pii(raw_text)
            try:
                assert_zero_pii(redacted)
            except PIILeakError:
                pii_rejected += 1
                continue

            zh_raw = str(entry.get("translated_zh") or "").strip()
            if zh_raw:
                zh_redacted, _ = redact_pii(zh_raw)
                try:
                    assert_zero_pii(zh_redacted)
                except PIILeakError:
                    zh_redacted = None
            else:
                zh_redacted = None

            platform = str(entry.get("platform") or prod.get("platform") or "amazon").strip().lower()
            ext_id = str(entry.get("external_review_id") or entry.get("review_id") or "").strip()
            dedup_seed = f"{tenant_id}|{prod['product_id']}|{platform}|{ext_id or redacted.lower()}"
            dedup_hash = hashlib.sha256(dedup_seed.encode("utf-8")).hexdigest()[:32]
            if dedup_hash in seen_hashes:
                dup_skipped += 1
                continue
            seen_hashes.add(dedup_hash)

            rating_val = entry.get("rating")
            rating: Optional[float] = None
            if rating_val is not None:
                try:
                    rv = float(rating_val)
                    if 1.0 <= rv <= 5.0:
                        rating = rv
                except (TypeError, ValueError):
                    rating = None

            source_domain = str(entry.get("source_domain") or "review").strip().lower()
            if source_domain not in ("review", "social", "qa", "order", "return", "buyer_message", "service_ticket"):
                source_domain = "review"
            lang = str(entry.get("language") or entry.get("source_lang") or "en").strip().lower()[:8]
            occurred_at = str(entry.get("occurred_at") or now_iso).strip()
            voice_id = f"v_col_{uuid.uuid4().hex[:12]}"

            db.execute(
                """
                INSERT INTO voices (
                    voice_id, tenant_id, workspace_id, product_id, source_domain,
                    platform, site, country_code, source_lang, locale,
                    occurred_at, rating, is_own_product, is_vine,
                    content_redacted, translated_zh, translated_en,
                    pii_redacted_at, pii_findings_count, dedup_hash
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    voice_id,
                    tenant_id,
                    workspace_id,
                    prod["product_id"],
                    source_domain,
                    platform,
                    str(entry.get("site") or prod.get("site") or "amazon.com"),
                    str(entry.get("country_code") or prod.get("country_code") or "US"),
                    lang,
                    f"{lang}-{str(entry.get('country_code') or prod.get('country_code') or 'US')}",
                    occurred_at,
                    rating,
                    int(prod.get("is_own_product") or 0),
                    1 if entry.get("is_vine") else 0,
                    redacted,
                    zh_redacted,
                    redacted if lang == "en" else zh_redacted,
                    now_iso,
                    findings_cnt,
                    dedup_hash,
                ),
            )
            ingested += 1

        if invalid_product == len(raw_items) and ingested == 0:
            return 403, {
                "error": "forbidden",
                "message": "None of the supplied product_id/sku values belong to this workspace",
            }

        if job_id is not None:
            new_status = "completed" if bool(params.get("mark_completed", True)) else "running"
            db.execute(
                """
                UPDATE collection_jobs
                SET status = ?,
                    ingested_count = ingested_count + ?,
                    duplicate_skipped_count = duplicate_skipped_count + ?,
                    pii_rejected_count = pii_rejected_count + ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE job_id = ? AND tenant_id = ? AND workspace_id = ?
                """,
                (new_status, ingested, dup_skipped, pii_rejected, job_id, tenant_id, workspace_id),
            )

    write_audit_log(
        db,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        actor_id=actor_id,
        actor_type="user",
        action="workbench_collection_ingest",
        resource_type="collection_jobs",
        resource_id=job_id or "ad_hoc",
        status="allowed",
        details={
            "ingested_count": ingested,
            "duplicate_skipped_count": dup_skipped,
            "pii_rejected_count": pii_rejected,
            "invalid_product_count": invalid_product,
        },
    )
    return 201, {
        "job_id": job_id,
        "ingested_count": ingested,
        "duplicate_skipped_count": dup_skipped,
        "pii_rejected_count": pii_rejected,
        "invalid_product_count": invalid_product,
    }


def recommend_competitors(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    *,
    platform: str,
    category: Optional[str] = None,
    exclude_skus: Sequence[str] = (),
    limit: int = 3,
) -> Dict[str, Any]:
    """Recommend up to 3 competitors strictly from this workspace's monitored catalog (B6 blocked)."""
    exclude = {s.upper() for s in exclude_skus if s}
    existing = db.tenant_select(
        "monitored_products",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        where="is_own_product = 0 AND status = 'active'",
        order_by="slot_index ASC, product_id ASC",
    )
    same_cat: List[Dict[str, Any]] = []
    other: List[Dict[str, Any]] = []
    cat_norm = str(category or "").strip().lower()
    for p in existing:
        sku = str(p.get("external_sku_or_asin") or "")
        if sku.upper() in exclude:
            continue
        item = {
            "product_id": p["product_id"],
            "platform": p["platform"],
            "site": p["site"],
            "country_code": p["country_code"],
            "sku": sku,
            "title": p["title"],
            "category": p.get("category") or "",
            "source": "monitored_same_category"
            if (cat_norm and str(p.get("category") or "").strip().lower() == cat_norm)
            else "monitored_workspace",
        }
        if item["source"] == "monitored_same_category":
            same_cat.append(item)
        else:
            other.append(item)

    candidates = (same_cat + other)[:limit]
    return {
        "recommended": candidates,
        "max_recommendations": limit,
        "remaining_slots": max(0, limit - len(candidates)),
        "public_collection_ready": False,
        "source_note": (
            "当前优先从本工作区同品类已监测商品推荐，其余可手动粘贴竞品链接或 ASIN。"
        ),
    }


def parse_and_recommend(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    params: Mapping[str, Any],
) -> Tuple[int, Dict[str, Any]]:
    raw_url = str(params.get("url") or "").strip()
    parsed, err = parse_product_link(raw_url)
    if err or parsed is None:
        return 400, {"error": "invalid_product_url", "message": err or "链接无效"}
    category = str(params.get("category") or "").strip() or None
    recs = recommend_competitors(
        db,
        tenant_id,
        workspace_id,
        platform=parsed["platform"],
        category=category,
        exclude_skus=[parsed["sku"]],
        limit=3,
    )
    return 200, {
        "parsed": parsed,
        "recommendations": recs,
    }


def get_onboarding_status(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    *,
    exclude_domains: Sequence[str] = (),
    exclude_codes: Sequence[str] = (),
) -> Dict[str, Any]:
    """Return real onboarding configuration and review-count collection progress for this workspace."""
    from ..core.text_clean import is_textless_order_log
    from ..core.voc_config import PLATFORM_LABELS_CN
    from .workspace_connections import list_effective_connected_platforms

    excluded_doms = {str(d).lower() for d in exclude_domains if d}
    products = db.tenant_select(
        "monitored_products",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        order_by="slot_index ASC, product_id ASC",
    )
    voices = [
        v
        for v in db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
        if not is_textless_order_log(v.get("content_redacted"), v.get("source_domain"))
        and str(v.get("source_domain") or "review").lower() not in excluded_doms
    ]
    latest_conns = list_effective_connected_platforms(
        db, tenant_id, workspace_id, exclude_codes=exclude_codes
    )
    connected_conns = [c for c in latest_conns.values() if str(c.get("status") or "") == "connected"]
    pref_rows = db.tenant_select(
        "workspace_onboarding", tenant_id=tenant_id, workspace_id=workspace_id, limit=1
    )
    pref = pref_rows[0] if pref_rows else None

    voice_counts: Dict[str, int] = {}
    for v in voices:
        pid = str(v["product_id"])
        voice_counts[pid] = voice_counts.get(pid, 0) + 1

    own_products = [p for p in products if int(p["is_own_product"]) == 1]
    comp_products = [p for p in products if int(p["is_own_product"]) == 0]
    ordered_all = own_products + comp_products

    all_items = []
    ready_products = 0
    for p in ordered_all:
        cnt = voice_counts.get(str(p["product_id"]), 0)
        is_ready = cnt > 0
        if is_ready:
            ready_products += 1
        plat = str(p["platform"] or "").lower()
        all_items.append(
            {
                "product_id": p["product_id"],
                "slot_index": int(p["slot_index"]),
                "is_own": int(p["is_own_product"]) == 1,
                "platform": plat,
                "platform_label": PLATFORM_LABELS_CN.get(plat, plat.title()),
                "site": p["site"],
                "country_code": p["country_code"],
                "sku": p["external_sku_or_asin"],
                "title": p["title"],
                "category": p.get("category") or "",
                "voice_count": cnt,
                "status": "ready" if is_ready else "collecting",
            }
        )
    batch_items = all_items[:4]

    total_voices = len(voices)
    if total_voices > 0:
        setup_stage = "ready"
    elif products or connected_conns:
        setup_stage = "collecting"
    else:
        setup_stage = "not_started"

    raw_note = str(pref["collection_note"]) if (pref and pref.get("collection_note")) else ""
    if not raw_note or "B6" in raw_note or "D01" in raw_note or "【待确认】" in raw_note:
        clean_note = COLLECTION_TRIGGER_NOTE
    else:
        clean_note = raw_note

    connected_platform_keys = [str(c["platform"]) for c in connected_conns]
    connected_platform_labels = [
        PLATFORM_LABELS_CN.get(k, k) for k in connected_platform_keys
    ]

    return {
        "setup_stage": setup_stage,
        "primary_goal": pref["primary_goal"] if pref else None,
        "default_role": pref["default_role"] if pref else "老板",
        "completed_at": pref["completed_at"] if pref else None,
        "monitored_products_count": len(products),
        "own_product": all_items[0] if own_products else None,
        "first_batch": batch_items,
        "all_monitored_items": all_items,
        "ready_products": ready_products,
        "total_products": len(ordered_all),
        "total_voices": total_voices,
        "connected_sources_count": len(connected_conns),
        "connected_platforms": connected_platform_keys,
        "connected_platforms_cn": connected_platform_labels,
        "goals": list(PRIMARY_GOALS),
        "collection_trigger": {
            "status": pref["collection_status"] if pref else "not_triggered",
            "confirmed": False,
            "note": clean_note,
        },
    }


def _resolve_product_entry(entry: Mapping[str, Any], label: str) -> Tuple[Optional[Dict[str, str]], Optional[str]]:
    url = str(entry.get("url") or "").strip()
    if url:
        parsed, err = parse_product_link(url)
        if err or parsed is None:
            return None, f"{label}：{err}"
        title = str(entry.get("title") or "").strip() or parsed["suggested_title"]
        category = str(entry.get("category") or "").strip()
        safe_title, _ = redact_pii(title)
        safe_cat, _ = redact_pii(category)
        return {
            "platform": parsed["platform"],
            "site": parsed["site"],
            "country_code": parsed["country_code"],
            "sku": parsed["sku"],
            "title": safe_title,
            "category": safe_cat,
        }, None

    sku = str(entry.get("sku") or "").strip()
    platform = str(entry.get("platform") or "").strip().lower()
    if sku and platform in {"amazon", "shopify", "walmart"}:
        site = str(entry.get("site") or (f"{platform}.com")).strip()
        country = str(entry.get("country_code") or "US").strip().upper()
        title = str(entry.get("title") or f"{platform.title()} 商品 {sku}").strip()
        category = str(entry.get("category") or "").strip()
        safe_title, _ = redact_pii(title)
        safe_cat, _ = redact_pii(category)
        return {
            "platform": platform,
            "site": site,
            "country_code": country,
            "sku": sku,
            "title": safe_title,
            "category": safe_cat,
        }, None

    return None, f"{label}链接无效：请填写有效的 Amazon、Shopify 或 Walmart 商品链接。"


def submit_onboarding(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    params: Mapping[str, Any],
) -> Tuple[int, Dict[str, Any]]:
    """Persist slot-0 own product, up to 3 (or 10) competitors, and primary goal; reserve collection hook."""
    own_raw = params.get("own_product")
    if not isinstance(own_raw, Mapping):
        if params.get("url"):
            own_raw = {
                "url": params.get("url"),
                "title": params.get("title"),
                "category": params.get("category"),
            }
        else:
            return 400, {"error": "bad_request", "message": "请先粘贴并识别 1 个本品商品链接。"}

    own_parsed, err = _resolve_product_entry(own_raw, "本品")
    if err or own_parsed is None:
        return 400, {"error": "invalid_product_url", "message": err or "本品链接无效"}

    primary_goal = str(params.get("primary_goal") or "").strip()
    if primary_goal not in VALID_GOAL_KEYS:
        return 400, {
            "error": "invalid_goal",
            "message": "请选择 4 项首要目标中的 1 项。",
        }

    default_role = str(params.get("default_role") or "老板").strip()
    if default_role not in VALID_ROLES:
        default_role = "老板"

    comp_inputs = params.get("competitors")
    if comp_inputs is None:
        comp_inputs = []
    if not isinstance(comp_inputs, list):
        return 400, {"error": "bad_request", "message": "competitors 必须为列表"}

    resolved_comps: List[Dict[str, str]] = []
    seen_skus = {own_parsed["sku"].upper()}
    for i, raw_c in enumerate(comp_inputs[:10], start=1):
        if not isinstance(raw_c, Mapping):
            continue
        if not str(raw_c.get("url") or "").strip() and not str(raw_c.get("sku") or "").strip():
            continue
        comp_parsed, cerr = _resolve_product_entry(raw_c, f"竞品 {i}")
        if cerr or comp_parsed is None:
            return 400, {"error": "invalid_competitor_url", "message": cerr or f"竞品 {i} 链接无效"}
        if comp_parsed["sku"].upper() in seen_skus:
            continue
        seen_skus.add(comp_parsed["sku"].upper())
        if not comp_parsed["category"] and own_parsed["category"]:
            comp_parsed["category"] = own_parsed["category"]
        resolved_comps.append(comp_parsed)

    existing_own_all = db.tenant_select(
        "monitored_products",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        where="is_own_product = 1 AND slot_index = 0",
    )
    add_as_additional_own = bool(params.get("add_as_additional_own"))
    existing_own_by_sku = {
        str(p["external_sku_or_asin"]).upper(): p for p in existing_own_all
    }
    existing_own = existing_own_all[:1]
    existing_comps = db.tenant_select(
        "monitored_products",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        where="is_own_product = 0",
        order_by="slot_index ASC",
    )
    comp_by_sku = {str(c["external_sku_or_asin"]).upper(): c for c in existing_comps}
    used_slots = {int(c["slot_index"]) for c in existing_comps}

    queued_ids: List[str] = []
    saved_comps: List[Dict[str, Any]] = []

    with db.transaction():
        # 1) Own product always occupies slot 0; supports updating slot 0 or adding an additional own SKU
        matched_own = existing_own_by_sku.get(own_parsed["sku"].upper()) if add_as_additional_own else (existing_own[0] if existing_own else None)
        if matched_own:
            own_product_id = str(matched_own["product_id"])
            db.execute(
                """
                UPDATE monitored_products
                SET platform = ?, site = ?, country_code = ?, external_sku_or_asin = ?,
                    title = ?, category = ?, status = 'active'
                WHERE product_id = ? AND tenant_id = ? AND workspace_id = ?
                """,
                (
                    own_parsed["platform"],
                    own_parsed["site"],
                    own_parsed["country_code"],
                    own_parsed["sku"],
                    own_parsed["title"],
                    own_parsed["category"] or None,
                    own_product_id,
                    tenant_id,
                    workspace_id,
                ),
            )
        else:
            own_product_id = f"prod_own_{uuid.uuid4().hex[:10]}"
            db.execute(
                """
                INSERT INTO monitored_products (
                    product_id, tenant_id, workspace_id, parent_own_product_id,
                    slot_index, is_own_product, platform, site, country_code,
                    external_sku_or_asin, title, category, status
                ) VALUES (?, ?, ?, NULL, 0, 1, ?, ?, ?, ?, ?, ?, 'active')
                """,
                (
                    own_product_id,
                    tenant_id,
                    workspace_id,
                    own_parsed["platform"],
                    own_parsed["site"],
                    own_parsed["country_code"],
                    own_parsed["sku"],
                    own_parsed["title"],
                    own_parsed["category"] or None,
                ),
            )
        queued_ids.append(own_product_id)

        # 2) Competitors occupy slots 1..10
        for comp in resolved_comps:
            key = comp["sku"].upper()
            if key in comp_by_sku:
                cid = str(comp_by_sku[key]["product_id"])
                slot = int(comp_by_sku[key]["slot_index"])
                db.execute(
                    """
                    UPDATE monitored_products
                    SET parent_own_product_id = ?, title = ?, category = ?, status = 'active'
                    WHERE product_id = ? AND tenant_id = ? AND workspace_id = ?
                    """,
                    (own_product_id, comp["title"], comp["category"] or None, cid, tenant_id, workspace_id),
                )
            else:
                free_slots = [s for s in range(1, 11) if s not in used_slots]
                if not free_slots:
                    break
                slot = free_slots[0]
                used_slots.add(slot)
                cid = f"prod_cmp_{uuid.uuid4().hex[:10]}"
                db.execute(
                    """
                    INSERT INTO monitored_products (
                        product_id, tenant_id, workspace_id, parent_own_product_id,
                        slot_index, is_own_product, platform, site, country_code,
                        external_sku_or_asin, title, category, status
                    ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, 'active')
                    """,
                    (
                        cid,
                        tenant_id,
                        workspace_id,
                        own_product_id,
                        slot,
                        comp["platform"],
                        comp["site"],
                        comp["country_code"],
                        comp["sku"],
                        comp["title"],
                        comp["category"] or None,
                    ),
                )
            queued_ids.append(cid)
            saved_comps.append({**comp, "product_id": cid, "slot_index": slot})

        trigger = trigger_public_collection(
            tenant_id, workspace_id, queued_ids, own_parsed["platform"], db=db
        )

        # 3) Save primary goal & default role for this workspace
        db.execute(
            """
            INSERT INTO workspace_onboarding (
                tenant_id, workspace_id, own_product_id, primary_goal, default_role,
                collection_status, collection_note, completed_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            ON CONFLICT(tenant_id, workspace_id) DO UPDATE SET
                own_product_id = excluded.own_product_id,
                primary_goal = excluded.primary_goal,
                default_role = excluded.default_role,
                collection_status = excluded.collection_status,
                collection_note = excluded.collection_note,
                completed_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                tenant_id,
                workspace_id,
                own_product_id,
                primary_goal,
                default_role,
                trigger["status"],
                trigger["note"],
            ),
        )

    write_audit_log(
        db,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        actor_id=user_id,
        actor_type="user",
        action="workbench_onboarding_submit",
        resource_type="workspace_onboarding",
        resource_id=own_product_id,
        status="allowed",
        details={
            "platform": own_parsed["platform"],
            "goal_type": primary_goal,
            "competitor_count": len(saved_comps),
        },
    )

    status_view = get_onboarding_status(db, tenant_id, workspace_id)
    return 201, {
        "own_product": {**own_parsed, "product_id": own_product_id, "slot_index": 0},
        "competitors": saved_comps,
        "primary_goal": primary_goal,
        "default_role": default_role,
        "setup_stage": status_view["setup_stage"],
        "collection_trigger": trigger,
        "progress": status_view,
    }
