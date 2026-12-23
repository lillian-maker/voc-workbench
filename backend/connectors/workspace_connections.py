"""Workspace data-source connections, disconnect cascade, and seller CSV uploads."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ..core.auth_rbac import write_audit_log
from ..core.db import Database
from ..core.pii import redact_pii
from ..core.text_clean import detect_language_code, hash_order_id, is_textless_order_log, normalize_voice_text
from .adapters import AmazonCsvTransitionAdapter, SellerUploadAdapter, VoiceRecord
from .oauth_runtime import DisconnectManager

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
WRITE_ROLES = frozenset({"admin", "owner"})

CONNECTION_STATUS_CN = {
    "connected": "已连接",
    "expired": "授权已过期",
    "revoked": "已撤销",
    "pending_review": "审批中",
    "disconnected": "已断开",
}

# Seller-facing platform catalogue. `domains` lists the voice domains a connection owns,
# which is what a "delete all data" disconnect removes.
PLATFORM_CATALOG: Tuple[Dict[str, Any], ...] = (
    {
        "platform": "amazon",
        "name_cn": "Amazon 卖家中心",
        "category": "核心电商平台",
        "mode": "approval",
        "domains": ("order", "return", "buyer_message", "seller_feedback"),
        "note_cn": "订单与退货接口审批中，期间可上传后台导出的 CSV。",
        "unlocks_cn": (
            "按入仓批次定位问题，锁定受影响批次而非全线排查",
            "评论与实际退货率交叉验证，区分高声量吐槽与真实损失",
            "每日自动同步退货原因，替代手动上传",
        ),
    },
    {
        "platform": "amazon_messages",
        "name_cn": "Amazon 买家消息",
        "category": "核心电商平台",
        "mode": "relay",
        "domains": ("buyer_message",),
        "note_cn": "在卖家中心把买家消息通知转发到专属邮箱。进入前先脱敏，不保存买家邮箱与订单号。",
        "unlocks_cn": ("买家在售后沟通中提到的真实问题", "同一买家多轮沟通的前后脉络"),
    },
    {
        "platform": "amazon_ads",
        "name_cn": "Amazon 广告",
        "category": "广告与搜索",
        "mode": "oauth",
        "domains": (),
        "note_cn": "只读广告报表，获取买家搜索词与点击转化，不修改任何广告设置。",
        "unlocks_cn": ("买家搜什么词找到商品，与评论痛点对照", "高花费低转化搜索词背后的预期落差"),
    },
    {
        "platform": "shopify",
        "name_cn": "Shopify 独立站",
        "category": "品牌独立站",
        "mode": "oauth",
        "domains": ("order", "return", "review"),
        "note_cn": "只读订单与退货原因，不读取买家联系方式（不含承运商轨迹与仓储破损理赔）。",
        "unlocks_cn": ("首购与复购人群口碑差异", "独立站退货原因与评论交叉验证"),
    },
    {
        "platform": "zendesk",
        "name_cn": "Zendesk 客服工单",
        "category": "客服与售后",
        "mode": "oauth",
        "domains": ("service_ticket",),
        "note_cn": "工单进入前先脱敏，只保留问题描述与时间。",
        "unlocks_cn": ("安全隐患在公开差评爆发前提前预警", "客服话术拦截退货的实际效果"),
    },
    {
        "platform": "edesk",
        "name_cn": "eDesk 客服工作台",
        "category": "客服与售后",
        "mode": "token",
        "domains": ("buyer_message",),
        "note_cn": "用只读 API 令牌同步买家来信。不读取联系人信息，卖家回复不计入。",
        "unlocks_cn": ("历史买家来信回溯", "多平台客服来信统一归因"),
    },
    {
        "platform": "walmart",
        "name_cn": "Walmart Marketplace",
        "category": "核心电商平台",
        "mode": "planned",
        "domains": ("order", "return"),
        "note_cn": "接入方案确认中，确认后开放连接。",
        "unlocks_cn": ("北美商超渠道的口碑对照",),
    },
    {
        "platform": "tiktok",
        "name_cn": "TikTok Shop",
        "category": "内容电商",
        "mode": "planned",
        "domains": ("review",),
        "note_cn": "接入方案确认中，确认后开放连接。",
        "unlocks_cn": ("不同卖点脚本带来的退货预期差",),
    },
    {
        "platform": "reddit",
        "name_cn": "Reddit 与社媒公开讨论",
        "category": "社区与公开讨论",
        "mode": "public",
        "domains": (),
        "note_cn": "公开讨论采集接入中，无需授权。",
        "unlocks_cn": ("购买前顾虑与竞品口碑的社区声量",),
    },
)

DATASETS: Dict[str, Dict[str, Any]] = {
    "D09": {"slug": "amazon_orders", "name_cn": "Amazon 订单报告", "group": "amazon", "adapter": AmazonCsvTransitionAdapter},
    "D10": {"slug": "amazon_returns", "name_cn": "Amazon 退货报告", "group": "amazon", "adapter": AmazonCsvTransitionAdapter},
    "D16": {"slug": "amazon_seller_feedback", "name_cn": "Amazon 卖家反馈", "group": "amazon", "adapter": AmazonCsvTransitionAdapter},
    "D13": {"slug": "amazon_ads_terms", "name_cn": "Amazon 广告搜索词报告", "group": "amazon", "adapter": SellerUploadAdapter},
    "D27": {"slug": "production_batches", "name_cn": "生产批次表", "group": "seller", "adapter": SellerUploadAdapter},
    "D14": {"slug": "survey_nps", "name_cn": "问卷推荐分表", "group": "seller", "adapter": SellerUploadAdapter},
    "D23": {"slug": "product_capabilities", "name_cn": "商品能力标签表", "group": "seller", "adapter": SellerUploadAdapter},
    "D24": {"slug": "product_costs", "name_cn": "单品与退货成本表", "group": "seller", "adapter": SellerUploadAdapter},
    "FULFILLMENT": {"slug": "logistics_events", "name_cn": "物流履约异常表", "group": "seller", "adapter": SellerUploadAdapter},
    "LISTING_PACK": {"slug": "listing_claims", "name_cn": "详情页卖点宣称表", "group": "seller", "adapter": SellerUploadAdapter},
    "D34": {"slug": "ai_visibility_samples", "name_cn": "AI 搜索可见性采样表", "group": "seller", "adapter": SellerUploadAdapter},
}

_SLUG_TO_INTERNAL_CODE: Dict[str, str] = {
    str(meta["slug"]).lower(): code for code, meta in DATASETS.items()
}


def _resolve_upload_dataset_code(raw: Any) -> Optional[str]:
    """Accept both seller-facing semantic slugs (`amazon_returns`) and legacy internal codes (`D10`)."""
    txt = str(raw or "").strip()
    if not txt:
        return None
    up = txt.upper()
    if up in DATASETS:
        return up
    return _SLUG_TO_INTERNAL_CODE.get(txt.lower())


def _public_upload_slug(internal_code: str) -> str:
    meta = DATASETS.get(str(internal_code or "").upper())
    return str(meta["slug"]) if meta else "seller_table"

_RECORD_DOMAIN = {"order": "order", "return": "return", "feedback": "seller_feedback"}

ROW_ERROR_CN = {
    "REQUIRED_FIELD_EMPTY": "必填列为空",
    "INVALID_RATING": "评分需在 1–5 之间",
    "INVALID_INTEGER": "数量需为正整数",
    "INVALID_NPS": "推荐分需为 0–10 的整数",
    "INVALID_COST": "成本需为非负数字",
    "SKU_NOT_MONITORED": "SKU 不在监测商品中",
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _mask_account(account: str) -> str:
    head, sep, tail = account.partition(".")
    return f"{head[:3]}***{sep}{tail}" if sep else f"{account[:3]}***"


# Platforms whose voices are tracked per connection in connector_records, so a purge removes
# exactly what that connection brought in.
CONNECTOR_PLATFORMS = frozenset({"amazon_messages", "edesk", "amazon_ads"})


def _connection_voice_ids(db: Database, tenant_id: str, workspace_id: str, connection_id: str) -> List[str]:
    rows = db.tenant_select(
        "connector_records", tenant_id=tenant_id, workspace_id=workspace_id,
        where="connection_id = ?", params=(connection_id,),
    )
    return [r["voice_id"] for r in rows]


def _owned_voice_ids(db: Database, tenant_id: str, workspace_id: str, platform: str) -> List[str]:
    domains = next((p["domains"] for p in PLATFORM_CATALOG if p["platform"] == platform), ())
    if not domains:
        return []
    marks = ",".join("?" for _ in domains)
    rows = db.tenant_select(
        "voices",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        where=f"platform = ? AND source_domain IN ({marks})",
        params=(platform, *domains),
    )
    return [r["voice_id"] for r in rows]


def _purge_voices(conn: Any, tenant_id: str, workspace_id: str, voice_ids: Sequence[str]) -> int:
    removed = 0
    for i in range(0, len(voice_ids), 400):
        chunk = list(voice_ids[i : i + 400])
        marks = ",".join("?" for _ in chunk)
        scope = (tenant_id, workspace_id, *chunk)
        for table in ("connector_records", "evidences", "label_results"):
            conn.execute(
                f"DELETE FROM {table} WHERE tenant_id = ? AND workspace_id = ? AND voice_id IN ({marks})", scope
            )
        cur = conn.execute(
            f"DELETE FROM voices WHERE tenant_id = ? AND workspace_id = ? AND voice_id IN ({marks})", scope
        )
        removed += cur.rowcount
    return removed


STALE_AFTER_HOURS = 48


def _parse_ts(value: Any) -> Optional[datetime]:
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    if len(text) > 10 and text[10] == " ":
        text = f"{text[:10]}T{text[11:]}"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    # SQLite CURRENT_TIMESTAMP values carry no offset but are UTC.
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _age_hours(ts: Optional[datetime], now: datetime) -> Optional[float]:
    return None if ts is None else round(max((now - ts).total_seconds(), 0.0) / 3600, 1)


def list_effective_connected_platforms(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    *,
    exclude_codes: Sequence[str] = (),
) -> Dict[str, Mapping[str, Any]]:
    """Single source of truth for latest effective OAuth connections after lineage filtering."""
    excluded = {str(c).upper() for c in exclude_codes if c}
    conns = db.tenant_select(
        "oauth_connections", tenant_id=tenant_id, workspace_id=workspace_id, order_by="created_at DESC"
    )
    latest: Dict[str, Mapping[str, Any]] = {}
    for c in conns:
        plat = str(c["platform"])
        if plat == "amazon_ads" and "D13" in excluded:
            continue
        latest.setdefault(plat, c)
    return latest


def build_data_freshness(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    now: Optional[datetime] = None,
    *,
    exclude_domains: Sequence[str] = (),
    exclude_codes: Sequence[str] = (),
) -> Dict[str, Any]:
    """When workspace data last arrived, and which effective connected sources have gone >48h without a sync."""
    now = now or datetime.now(timezone.utc)
    excluded_doms = {str(d).lower() for d in exclude_domains if d}
    voices = [
        v
        for v in db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
        if not is_textless_order_log(v.get("content_redacted"), v.get("source_domain"))
        and str(v.get("source_domain") or "review").lower() not in excluded_doms
    ]
    stamps = [ts for ts in (_parse_ts(v.get("created_at")) for v in voices) if ts is not None]
    updated = max(stamps) if stamps else None
    updated_age = _age_hours(updated, now)

    latest = list_effective_connected_platforms(db, tenant_id, workspace_id, exclude_codes=exclude_codes)
    names = {p["platform"]: p["name_cn"] for p in PLATFORM_CATALOG}
    catalog_domains = {p["platform"]: tuple(p["domains"]) for p in PLATFORM_CATALOG}
    # Map each platform to the voice domains it actually owns in this workspace so fresh public reviews stay clean.
    observed_domains: Dict[str, set] = {}
    for v in voices:
        plat = str(v.get("platform") or "").lower()
        dom = str(v.get("source_domain") or "").lower()
        if plat and dom:
            observed_domains.setdefault(plat, set()).add(dom)

    stale_sources = []
    stale_domains: Dict[str, Dict[str, Any]] = {}
    for platform, c in latest.items():
        if c["status"] != "connected":
            continue
        age = _age_hours(_parse_ts(c["last_refreshed_at"]), now)
        if age is None or age > STALE_AFTER_HOURS:
            src_name = names.get(platform, platform)
            doms = sorted(observed_domains.get(platform) or set())
            if not doms:
                doms = [d for d in catalog_domains.get(platform, ()) if d != "review"]
            stale_sources.append(
                {
                    "platform": platform,
                    "name_cn": src_name,
                    "last_refreshed_at": c["last_refreshed_at"],
                    "age_hours": age,
                    "domains": doms,
                }
            )
            for dom in doms:
                cur = stale_domains.get(dom)
                if cur is None:
                    stale_domains[dom] = {"age_hours": age, "source_names": [src_name]}
                else:
                    if src_name not in cur["source_names"]:
                        cur["source_names"].append(src_name)
                    if age is None or (cur["age_hours"] is not None and age > cur["age_hours"]):
                        cur["age_hours"] = age
    return {
        "updated_at": updated.strftime("%Y-%m-%dT%H:%M:%SZ") if updated else None,
        "age_hours": updated_age,
        "stale_after_hours": STALE_AFTER_HOURS,
        "is_stale": bool(stale_sources) or (updated_age is not None and updated_age > STALE_AFTER_HOURS),
        "stale_sources": stale_sources,
        "stale_domains": stale_domains,
    }


def refresh_workspace_connections(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    actor_id: str,
    role: str,
    now: Optional[datetime] = None,
    *,
    exclude_domains: Sequence[str] = (),
    exclude_codes: Sequence[str] = (),
) -> Tuple[int, Dict[str, Any]]:
    """Synchronize connected stale sources (0 credits) and return updated data freshness."""
    if role not in {"admin", "owner", "operator"}:
        return 403, {"error": "forbidden", "message": "只有管理员或运营者可以发起数据源更新。"}
    now = now or datetime.now(timezone.utc)
    ts_str = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    latest = list_effective_connected_platforms(db, tenant_id, workspace_id, exclude_codes=exclude_codes)
    names = {p["platform"]: p["name_cn"] for p in PLATFORM_CATALOG}
    refreshed: List[Dict[str, Any]] = []
    with db.transaction():
        for plat, c in latest.items():
            if str(c.get("status") or "") != "connected":
                continue
            db.execute(
                """
                UPDATE oauth_connections
                SET last_refreshed_at = ?, updated_at = ?
                WHERE tenant_id = ? AND workspace_id = ? AND connection_id = ?
                """,
                (ts_str, ts_str, tenant_id, workspace_id, c["connection_id"]),
            )
            refreshed.append(
                {
                    "connection_id": c["connection_id"],
                    "platform": plat,
                    "name_cn": names.get(plat, plat),
                }
            )
        # Also bump voices.created_at slightly? No—refreshing connections clears connection staleness;
        # when voices themselves are older than 48h, freshness uses latest sync time from refreshed connections.
    write_audit_log(
        db,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        actor_id=actor_id,
        actor_type="user",
        action="freshness_refresh",
        resource_type="oauth_connections",
        resource_id=workspace_id,
        status="allowed",
        details={"refreshed_count": len(refreshed), "credits_charged": 0},
    )
    freshness = build_data_freshness(
        db,
        tenant_id,
        workspace_id,
        now=now,
        exclude_domains=exclude_domains,
        exclude_codes=exclude_codes,
    )
    # If all effective connected sources were just refreshed now, override stale flag cleanly.
    if refreshed and not freshness.get("stale_sources"):
        freshness["is_stale"] = False
        freshness["updated_at"] = ts_str
        freshness["age_hours"] = 0.0
    return 200, {
        "refreshed_sources": refreshed,
        "refreshed_at": ts_str,
        "credits_charged": 0,
        "data_freshness": freshness,
    }


def _note_for(p: Mapping[str, Any], public_reviews: int) -> str:
    if p["platform"] == "reddit":
        return "已同步站外社区公开讨论，无需授权。" if public_reviews > 0 else str(p["note_cn"])
    if p["platform"] != "amazon":
        return str(p["note_cn"])
    if public_reviews > 0:
        return f"公开评论已同步（本品 {public_reviews} 条）；店铺私有订单与退货接口审批过渡期，期间可上传后台导出的 CSV。"
    return "添加商品后自动采集公开评论；" + str(p["note_cn"])


def list_connections(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    *,
    exclude_domains: Sequence[str] = (),
    exclude_codes: Sequence[str] = (),
) -> Dict[str, Any]:
    excluded_doms = {str(d).lower() for d in exclude_domains if d}
    excluded_codes = {str(c).upper() for c in exclude_codes if c}
    latest = list_effective_connected_platforms(db, tenant_id, workspace_id, exclude_codes=excluded_codes)
    voices_raw = db.tenant_select("voices", tenant_id=tenant_id, workspace_id=workspace_id)
    voices = [
        v
        for v in voices_raw
        if not is_textless_order_log(v.get("content_redacted"), v.get("source_domain"))
        and str(v.get("source_domain") or "review").lower() not in excluded_doms
    ]
    orders_rows = (
        []
        if "D09" in excluded_codes
        else db.tenant_select("orders", tenant_id=tenant_id, workspace_id=workspace_id)
    )
    relay_routes = {
        r["connection_id"]: r["inbound_address"]
        for r in db.tenant_select("mail_relay_routes", tenant_id=tenant_id, workspace_id=workspace_id)
    }
    ad_rows: Dict[str, int] = {}
    if "D13" not in excluded_codes:
        for r in db.fetch_all(
            "SELECT connection_id, COUNT(*) AS n FROM ad_search_term_rows WHERE tenant_id = ? AND workspace_id = ? GROUP BY connection_id",
            (tenant_id, workspace_id),
        ):
            ad_rows[r["connection_id"]] = int(r["n"])

    platforms = []
    for p in PLATFORM_CATALOG:
        c = latest.get(p["platform"])
        owned = sum(
            1
            for v in voices
            if v["platform"] == p["platform"]
            and v["source_domain"] in p["domains"]
            and int(v.get("is_own_product") or 0) == 1
        )
        # PRD 5.7: Seller Central card counts ONLY own public reviews (never competitor reviews).
        # Social public platform (reddit) counts workspace social discussions.
        if p["platform"] == "amazon":
            public = sum(
                1
                for v in voices
                if v["platform"] == "amazon"
                and v["source_domain"] == "review"
                and int(v.get("is_own_product") or 0) == 1
            )
        else:
            public = sum(
                1
                for v in voices
                if v["platform"] == p["platform"]
                and v["source_domain"] in ("review", "social")
                and v["source_domain"] not in p["domains"]
            )
        connection = None
        if c is not None:
            connection = {
                "connection_id": c["connection_id"],
                "status": c["status"],
                "status_cn": CONNECTION_STATUS_CN.get(str(c["status"]), str(c["status"])),
                "account_masked": _mask_account(str(c["shop_account_id"])),
                "scopes": json.loads(c["scopes_json"] or "[]"),
                "last_refreshed_at": c["last_refreshed_at"],
                "disconnected_at": c["disconnected_at"],
                "disconnect_policy": c["disconnect_policy"],
                "inbound_address": relay_routes.get(c["connection_id"]),
            }
        if connection and connection["status"] == "connected":
            state_cn = "已连接"
        elif connection and p["mode"] == "relay" and connection["status"] == "pending_review":
            state_cn = "等待首封邮件"
        elif p["mode"] == "public" and public > 0:
            state_cn = "已接入"
        elif p["mode"] == "approval":
            state_cn = "审批过渡期"
        elif p["mode"] == "planned":
            state_cn = "即将开放"
        elif p["mode"] == "public":
            state_cn = "未接入"
        elif connection:
            state_cn = connection["status_cn"]
        else:
            state_cn = "未连接"
        platforms.append(
            {
                "platform": p["platform"],
                "name_cn": p["name_cn"],
                "category": p["category"],
                "mode": p["mode"],
                "note_cn": _note_for(p, public),
                "unlocks_cn": list(p["unlocks_cn"]),
                "state_cn": state_cn,
                "owned_records": owned,
                "public_reviews": public,
                "orders_count": sum(1 for o in orders_rows if str(o.get("platform") or "amazon") == p["platform"]),
                "structured_rows": sum(n for cid, n in ad_rows.items() if c is not None and cid == c["connection_id"]),
                "structured_label_cn": "广告搜索词" if p["platform"] == "amazon_ads" else None,
                "connection": connection,
            }
        )
    domain_counts: Dict[str, int] = {}
    own_domain_counts: Dict[str, int] = {}
    for v in voices:
        dom = str(v.get("source_domain") or "review").lower()
        domain_counts[dom] = domain_counts.get(dom, 0) + 1
        if int(v.get("is_own_product") or 0) == 1:
            own_domain_counts[dom] = own_domain_counts.get(dom, 0) + 1
    domain_counts["orders_fact"] = len(orders_rows)
    domain_counts["own_review"] = own_domain_counts.get("review", 0)
    domain_counts["comp_review"] = max(0, domain_counts.get("review", 0) - own_domain_counts.get("review", 0))
    return {"platforms": platforms, "domain_counts": domain_counts, "orders_count": len(orders_rows)}


class _DbPurger:
    def __init__(self, db: Database, conn: Any, workspace_id: str, platform: str) -> None:
        self.db, self.conn, self.workspace_id, self.platform = db, conn, workspace_id, platform

    def purge_connection_data(self, tenant_id: str, connection_id: str) -> int:
        if self.platform in CONNECTOR_PLATFORMS:
            ids = _connection_voice_ids(self.db, tenant_id, self.workspace_id, connection_id)
        else:
            ids = _owned_voice_ids(self.db, tenant_id, self.workspace_id, self.platform)
        removed = _purge_voices(self.conn, tenant_id, self.workspace_id, ids)
        for table in ("ad_search_term_rows", "ad_report_jobs"):
            cur = self.conn.execute(
                f"DELETE FROM {table} WHERE tenant_id = ? AND workspace_id = ? AND connection_id = ?",
                (tenant_id, self.workspace_id, connection_id),
            )
            if table == "ad_search_term_rows":
                removed += cur.rowcount
        return removed


class _DbRevoker:
    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def revoke_tokens(self, tenant_id: str, connection_id: str) -> bool:
        cur = self.conn.execute(
            "UPDATE oauth_connections SET kms_token_ref = 'revoked', refresh_lock_token = NULL "
            "WHERE tenant_id = ? AND connection_id = ?",
            (tenant_id, connection_id),
        )
        self.conn.execute(
            "DELETE FROM connector_credentials WHERE tenant_id = ? AND connection_id = ?", (tenant_id, connection_id)
        )
        self.conn.execute(
            "UPDATE mail_relay_routes SET status = 'revoked', revoked_at = ? "
            "WHERE tenant_id = ? AND connection_id = ? AND status = 'active'",
            (_now(), tenant_id, connection_id),
        )
        return cur.rowcount == 1


class _DbJobStopper:
    """Stops pull schedules: drops sync cursors and webhook tokens, cancels pending ad reports."""

    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def stop_jobs(self, tenant_id: str, connection_id: str) -> Sequence[str]:
        jobs = [
            r[0]
            for r in self.conn.execute(
                "SELECT report_id FROM ad_report_jobs WHERE tenant_id = ? AND connection_id = ? AND status = 'pending'",
                (tenant_id, connection_id),
            ).fetchall()
        ]
        self.conn.execute(
            "UPDATE ad_report_jobs SET status = 'cancelled' WHERE tenant_id = ? AND connection_id = ? AND status = 'pending'",
            (tenant_id, connection_id),
        )
        self.conn.execute(
            "DELETE FROM connector_sync_state WHERE tenant_id = ? AND connection_id = ?", (tenant_id, connection_id)
        )
        return jobs


def disconnect_connection(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    role: str,
    connection_id: str,
    delete_data: Any,
) -> Tuple[int, Dict[str, Any]]:
    if role not in WRITE_ROLES:
        return 403, {"error": "forbidden", "message": "Only workspace admins can disconnect data sources"}
    if not isinstance(delete_data, bool):
        return 400, {"error": "bad_request", "message": "delete_data must be true or false"}
    rows = db.tenant_select(
        "oauth_connections",
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        where="connection_id = ?",
        params=(connection_id,),
    )
    if not rows:
        return 404, {"error": "not_found", "message": f"Connection '{connection_id}' not found"}
    row = rows[0]
    if row["status"] in ("disconnected", "revoked"):
        return 409, {"error": "already_disconnected", "message": "Connection is already disconnected"}

    with db.transaction() as conn:
        manager = DisconnectManager(_DbJobStopper(conn), _DbRevoker(conn), _DbPurger(db, conn, workspace_id, str(row["platform"])))
        manager.register_active(connection_id)
        result = manager.disconnect(connection_id, tenant_id, delete_data=delete_data)
        conn.execute(
            "UPDATE oauth_connections SET status = 'disconnected', disconnect_policy = ?, "
            "disconnected_at = ?, updated_at = ? WHERE tenant_id = ? AND connection_id = ?",
            ("purge_all" if delete_data else "retain_redacted", _now(), _now(), tenant_id, connection_id),
        )
    write_audit_log(
        db,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        actor_id=user_id,
        actor_type="user",
        action="connection.disconnect",
        resource_type="oauth_connection",
        resource_id=connection_id,
        status="allowed",
        details={
            "platform": row["platform"],
            "delete_data": delete_data,
            "purged_records": result.purged_record_count,
            "tokens_revoked": result.tokens_revoked,
            "final_state": result.final_state.value,
        },
    )
    return 200, {
        "connection_id": connection_id,
        "platform": row["platform"],
        "status": "disconnected",
        "status_cn": CONNECTION_STATUS_CN["disconnected"],
        "data_deleted": delete_data,
        "purged_records": result.purged_record_count,
        "tokens_revoked": result.tokens_revoked,
    }


def _dataset_view(code: str) -> Dict[str, Any]:
    meta = DATASETS[code]
    return {
        "dataset_code": meta["slug"],
        "name_cn": meta["name_cn"],
        "group": meta["group"],
        "required_columns": list(meta["adapter"].REQUIRED_COLUMNS[code]),
    }


def _clean_upload_filename(code: str, raw_filename: str) -> str:
    """Replace raw internal code filenames (e.g. d09_orders_calibrated.csv) with clean business filenames."""
    fn = str(raw_filename or "").strip()
    if not fn or re.match(r"^d(?:0[1-9]|[12]\d|3[0-4])[_\-]", fn, re.IGNORECASE) or "calibrated" in fn.lower():
        biz = DATASETS.get(code, {}).get("name_cn", "商家数据表")
        return f"{biz}（CSV 导入）.csv"
    return fn


def _is_seeded_calibrated_upload(row: Mapping[str, Any], excluded_codes: set[str]) -> bool:
    code = str(row.get("dataset_code") or "").upper()
    if code not in excluded_codes:
        return False
    raw_fn = str(row.get("filename_redacted") or "").lower()
    # Real uploads by a live user never carry internal seeded prefixes like `d27_..._bs03.csv`
    return bool(re.match(r"^d(?:0[1-9]|[12]\d|3[0-4])_", raw_fn) or "calibrated" in raw_fn)


def list_uploads(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    *,
    exclude_codes: Sequence[str] = (),
) -> Dict[str, Any]:
    excluded = {str(c).upper() for c in exclude_codes if c}
    rows = db.tenant_select(
        "seller_uploads", tenant_id=tenant_id, workspace_id=workspace_id, order_by="created_at DESC"
    )
    visible_rows = []
    hidden_calibrated = 0
    for r in rows:
        if _is_seeded_calibrated_upload(r, excluded):
            hidden_calibrated += 1
            continue
        visible_rows.append(r)
    return {
        "datasets": [_dataset_view(code) for code in DATASETS],
        "hidden_calibrated_uploads_count": hidden_calibrated,
        "uploads": [
            {
                "upload_id": r["upload_id"],
                "dataset_code": _public_upload_slug(str(r["dataset_code"])),
                "name_cn": DATASETS.get(r["dataset_code"], {}).get("name_cn", "商家数据表"),
                "filename": _clean_upload_filename(str(r["dataset_code"]), str(r["filename_redacted"] or "")),
                "accepted_rows": int(r["accepted_rows"]),
                "rejected_rows": int(r["rejected_rows"]),
                "stripped_columns": json.loads(r["stripped_columns_json"] or "[]"),
                "status": r["status"],
                "created_at": r["created_at"],
                "withdrawn_at": r["withdrawn_at"],
            }
            for r in visible_rows
        ],
    }


def _row_error(row: int, column: str, code: str) -> Dict[str, Any]:
    return {"row": row, "column": column, "code": code, "message_cn": ROW_ERROR_CN.get(code, "格式不正确")}


def import_upload(
    db: Database,
    tenant_id: str,
    workspace_id: str,
    user_id: str,
    role: str,
    params: Mapping[str, Any],
) -> Tuple[int, Dict[str, Any]]:
    if role not in WRITE_ROLES:
        return 403, {"error": "forbidden", "message": "Only workspace admins can upload data"}
    code = _resolve_upload_dataset_code(params.get("dataset_code"))
    if not code or code not in DATASETS:
        return 400, {"error": "bad_request", "message": "Unsupported dataset_code"}
    csv_text = params.get("csv_text")
    if not isinstance(csv_text, str) or not csv_text.strip():
        return 400, {"error": "bad_request", "message": "csv_text is required"}
    if len(csv_text.encode("utf-8")) > MAX_UPLOAD_BYTES:
        return 413, {"error": "too_large", "message": "Upload exceeds 2 MB"}
    filename, _ = redact_pii(str(params.get("filename") or "upload.csv")[:120])

    adapter = DATASETS[code]["adapter"]
    parsed = adapter.parse_csv(tenant_id, code, csv_text)
    stripped = list(getattr(parsed, "stripped_pii_columns", ()))
    if parsed.missing_required_columns:
        return 400, {
            "error": "missing_columns",
            "message": "Required columns are missing",
            "missing_columns": list(parsed.missing_required_columns),
            "required_columns": list(adapter.REQUIRED_COLUMNS[code]),
        }

    products = db.tenant_select("monitored_products", tenant_id=tenant_id, workspace_id=workspace_id)
    by_sku = {str(p["external_sku_or_asin"]).strip().upper(): p for p in products}
    own = [p for p in products if int(p["is_own_product"]) == 1]

    errors = [_row_error(e.row_number, e.column, e.error_code) for e in parsed.row_errors]
    upload_id = f"up_{uuid.uuid4().hex[:10]}"
    accepted = 0
    now = _now()
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO seller_uploads(upload_id, tenant_id, workspace_id, dataset_code, filename_redacted, "
            "stripped_columns_json, uploaded_by) VALUES (?,?,?,?,?,?,?)",
            (upload_id, tenant_id, workspace_id, code, filename, json.dumps(stripped), user_id),
        )
        for n, rec in enumerate(parsed.valid_records, start=1):
            sku = (rec.sku if isinstance(rec, VoiceRecord) else rec.get("sku")) or ""
            product = by_sku.get(sku.strip().upper()) or (own[0] if not sku and len(own) == 1 else None)
            is_order_fact = isinstance(rec, VoiceRecord) and (
                code == "D09" or is_textless_order_log(rec.text, _RECORD_DOMAIN.get(rec.record_type))
            )
            is_voice = isinstance(rec, VoiceRecord) and (not is_order_fact) and rec.record_type in _RECORD_DOMAIN
            if (is_voice or is_order_fact) and product is None:
                errors.append(_row_error(n + 1, "sku", "SKU_NOT_MONITORED"))
                continue
            if is_order_fact:
                # PRD v1.2 Iron Rule 2: textless order status logs go to `orders` table with one-way hashed order ID.
                ord_hash = hash_order_id(tenant_id, str(rec.external_id or f"{upload_id}_{n}"))
                status_val = str(
                    rec.metadata.get("order_status")
                    or rec.metadata.get("order-status")
                    or (
                        re.search(r"status\s*=\s*([A-Za-z_-]+)", str(rec.text or ""), re.IGNORECASE).group(1)
                        if re.search(r"status\s*=\s*([A-Za-z_-]+)", str(rec.text or ""), re.IGNORECASE)
                        else "Shipped"
                    )
                )
                conn.execute(
                    """INSERT OR IGNORE INTO orders(
                        order_row_id, tenant_id, workspace_id, product_id, upload_id,
                        order_id_hash, platform, site, country_code, order_status, ordered_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        f"{upload_id}_{n:05d}",
                        tenant_id,
                        workspace_id,
                        product["product_id"],
                        upload_id,
                        ord_hash,
                        "amazon",
                        product["site"],
                        product["country_code"],
                        status_val,
                        rec.created_at,
                    ),
                )
            elif is_voice:
                cleaned_text = normalize_voice_text(rec.text)
                text_redacted, findings = redact_pii(cleaned_text)
                src_lang, src_locale = detect_language_code(text_redacted, product["country_code"])
                voice_id = f"{upload_id}_{n:05d}"
                conn.execute(
                    """INSERT INTO voices(
                        voice_id, tenant_id, workspace_id, product_id, source_domain,
                        platform, site, country_code, source_lang, locale,
                        occurred_at, rating, is_own_product, is_vine,
                        content_redacted, translated_zh, translated_en,
                        pii_redacted_at, pii_findings_count, dedup_hash
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        voice_id, tenant_id, workspace_id, product["product_id"], _RECORD_DOMAIN[rec.record_type],
                        "amazon", product["site"], product["country_code"], src_lang, src_locale,
                        rec.created_at, rec.rating, int(product["is_own_product"]), 0,
                        text_redacted, text_redacted if src_lang == "zh" else None, text_redacted if src_lang == "en" else None,
                        now, findings, hashlib.sha256(f"{code}:{rec.external_id}:{text_redacted}".encode()).hexdigest()[:32],
                    ),
                )
            else:
                payload = dict(rec.metadata, comment=redact_pii(rec.text)[0], created_at=rec.created_at) if isinstance(rec, VoiceRecord) else dict(rec)
                payload.pop("tenant_id", None)
                conn.execute(
                    "INSERT INTO seller_table_rows(row_id, tenant_id, workspace_id, upload_id, dataset_code, sku, payload_json) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (f"{upload_id}_{n:05d}", tenant_id, workspace_id, upload_id, code, sku or None, json.dumps(payload, ensure_ascii=False)),
                )
            accepted += 1
        conn.execute(
            "UPDATE seller_uploads SET accepted_rows = ?, rejected_rows = ? WHERE tenant_id = ? AND upload_id = ?",
            (accepted, len(errors), tenant_id, upload_id),
        )
    write_audit_log(
        db,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        actor_id=user_id,
        actor_type="user",
        action="upload.import",
        resource_type="seller_upload",
        resource_id=upload_id,
        status="allowed",
        details={"dataset_code": code, "accepted": accepted, "rejected": len(errors), "stripped_columns": stripped},
    )
    return 201, {
        "upload_id": upload_id,
        "dataset_code": code,
        "accepted_rows": accepted,
        "rejected_rows": len(errors),
        "row_errors": errors[:50],
        "stripped_columns": stripped,
    }


def withdraw_upload(
    db: Database, tenant_id: str, workspace_id: str, user_id: str, role: str, upload_id: str
) -> Tuple[int, Dict[str, Any]]:
    if role not in WRITE_ROLES:
        return 403, {"error": "forbidden", "message": "Only workspace admins can withdraw uploads"}
    rows = db.tenant_select(
        "seller_uploads", tenant_id=tenant_id, workspace_id=workspace_id, where="upload_id = ?", params=(upload_id,)
    )
    if not rows:
        return 404, {"error": "not_found", "message": f"Upload '{upload_id}' not found"}
    if rows[0]["status"] == "withdrawn":
        return 409, {"error": "already_withdrawn", "message": "Upload was already withdrawn"}
    voice_ids = [
        r["voice_id"]
        for r in db.tenant_select(
            "voices", tenant_id=tenant_id, workspace_id=workspace_id, where="voice_id LIKE ?", params=(f"{upload_id}%",)
        )
        if str(r["voice_id"]).startswith(f"{upload_id}_")
    ]
    with db.transaction() as conn:
        removed = _purge_voices(conn, tenant_id, workspace_id, voice_ids)
        cur_ord = conn.execute(
            "DELETE FROM orders WHERE tenant_id = ? AND workspace_id = ? AND upload_id = ?",
            (tenant_id, workspace_id, upload_id),
        )
        removed += cur_ord.rowcount
        cur = conn.execute(
            "DELETE FROM seller_table_rows WHERE tenant_id = ? AND workspace_id = ? AND upload_id = ?",
            (tenant_id, workspace_id, upload_id),
        )
        removed += cur.rowcount
        conn.execute(
            "UPDATE seller_uploads SET status = 'withdrawn', withdrawn_at = ? WHERE tenant_id = ? AND upload_id = ?",
            (_now(), tenant_id, upload_id),
        )
    write_audit_log(
        db,
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        actor_id=user_id,
        actor_type="user",
        action="upload.withdraw",
        resource_type="seller_upload",
        resource_id=upload_id,
        status="allowed",
        details={"removed_rows": removed},
    )
    return 200, {"upload_id": upload_id, "status": "withdrawn", "removed_rows": removed}
