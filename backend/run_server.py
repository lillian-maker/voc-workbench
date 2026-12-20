"""Local development launcher for Sage Customer Voice Workbench backend.

Seeds a realistic virtualized WarmSprout (暖芽母婴) tenant with CR-01..CR-14 tables,
60 cross-category core themes, 1+10 monitored products (160 voices), redacted multilingual voices,
5-tuple metric snapshots, 3-in-1 action items, and L1..L4 expert grants.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.api.server import VocApiRouter, create_http_server
from backend.core.db import Database
from backend.core.pii import assert_zero_pii, redact_pii
from backend.connectors.b4_service import ConnectorConfig
from backend.core.sso import SessionTokenStore, SsoConfig

THEMES_PATH = Path(__file__).resolve().parent / "nlp" / "themes_60_core.json"


_SYNTHETIC_PHRASES = [
    # (lang, text, zh, sentiment, rating, theme_index)
    ("en", "Keeps milk at the right temperature for the whole car ride.", "整段车程都能把奶保持在合适温度。", "positive", 5, 19),
    ("en", "Battery lasted three night feeds without recharging.", "不充电也撑过了三次夜奶。", "positive", 5, 6),
    ("en", "Takes almost ten minutes to warm a full bottle.", "加热一整瓶要将近十分钟。", "negative", 2, 4),
    ("en", "The lid seal started leaking after a month of daily use.", "每天使用一个月后盖子密封圈开始漏。", "negative", 1, 9),
    ("en", "Works fine but the display is hard to read at night.", "能用，但夜里屏幕看不清。", "neutral", 3, 15),
    ("de", "Hält die Milch zuverlässig warm, sehr praktisch unterwegs.", "能稳定保温，外出很实用。", "positive", 5, 19),
    ("de", "Der Adapter passt nicht auf unsere Glasflaschen.", "转接环不适配我们的玻璃奶瓶。", "negative", 2, 17),
    ("de", "Verpackung war beschädigt, Gerät funktioniert aber.", "包装破损，但机器能用。", "neutral", 3, 32),
    ("ja", "温度が安定していて夜中の授乳が楽です。", "温度稳定，夜间喂奶轻松。", "positive", 5, 59),
    ("ja", "充電の持ちが思ったより短いです。", "续航比预期短。", "negative", 2, 6),
    ("ja", "サイズは良いが少し重く感じます。", "尺寸不错但有点重。", "neutral", 3, 19),
]


_COMPETITOR_PHRASES = {
    # theme_index: [(lang, text, zh, sentiment, rating), ...] positive first, then negative
    19: [
        ("en", "Small enough to fit in the diaper bag side pocket.", "小到能放进妈咪包侧袋。", "positive", 5),
        ("de", "Zu groß für die Wickeltasche, nimmt viel Platz weg.", "放妈咪包太大，很占地方。", "negative", 2),
    ],
    6: [
        ("ja", "一回の充電で一日中使えました。", "充一次电能用一整天。", "positive", 5),
        ("en", "Battery dies after a single bottle.", "热完一瓶就没电了。", "negative", 1),
    ],
    9: [
        ("de", "Dicht, auch wenn die Flasche in der Tasche liegt.", "放在包里也不漏。", "positive", 4),
        ("en", "Milk leaked through the lid into my bag.", "奶从盖子漏到包里了。", "negative", 1),
    ],
    4: [
        ("en", "Heats evenly and reaches the set temperature reliably.", "加热均匀，能稳定达到设定温度。", "positive", 5),
        ("ja", "設定温度まで温まらないことが多いです。", "经常加热不到设定温度。", "negative", 2),
    ],
}
_COMPETITOR_PER_THEME = 3


def _competitor_voices(slot: int, product_id: str, start: int) -> list:
    """Each competitor covers the same core themes with a slot-specific mix of praise and complaints."""
    rows = []
    n = start
    for j, (tidx, phrases) in enumerate(sorted(_COMPETITOR_PHRASES.items())):
        for k in range(_COMPETITOR_PER_THEME):
            negative = (slot + j + k) % 3 == 0 or (slot * (j + 1)) % 5 == k
            lang, raw, zh, sent, rating = phrases[1 if negative else 0]
            n += 1
            rows.append(
                {
                    "voice_id": f"v_syn_{n:03d}",
                    "product_id": product_id,
                    "lang": lang,
                    "raw": raw,
                    "zh": zh,
                    "sentiment": sent,
                    "rating": rating,
                    "theme_index": tidx,
                    "day": 1 + (n % 28),
                }
            )
    return rows


def _synthetic_voices(product_ids: list) -> list:
    """Deterministic redacted demo voices so reports clear the sample-size floor."""
    rows = []
    n = 0
    for pid in product_ids:
        if pid != "prod_ws_01":
            slot = int(pid.rsplit("_", 1)[1])
            batch = _competitor_voices(slot, pid, n)
            n += len(batch)
            rows.extend(batch)
            continue
        for k in range(36):
            lang, raw, zh, sent, rating, tidx = _SYNTHETIC_PHRASES[(n + k) % len(_SYNTHETIC_PHRASES)]
            n += 1
            rows.append(
                {
                    "voice_id": f"v_syn_{n:03d}",
                    "product_id": pid,
                    "lang": lang,
                    "raw": raw,
                    "zh": zh,
                    "sentiment": sent,
                    "rating": rating,
                    "theme_index": tidx,
                    "day": 1 + (n % 28),
                }
            )
    return rows


_LANG_MARKET = {
    "en": ("US", "amazon.com", "en-US"),
    "de": ("DE", "amazon.de", "de-DE"),
    "ja": ("JP", "amazon.co.jp", "ja-JP"),
}


def _insert_synthetic_voices(conn, themes: list) -> int:
    product_ids = ["prod_ws_01"] + [f"prod_comp_{s:02d}" for s in range(1, 11)]
    rows = _synthetic_voices(product_ids)
    for row in rows:
        redacted, findings_cnt = redact_pii(row["raw"])
        assert_zero_pii(redacted)
        is_own = 1 if row["product_id"] == "prod_ws_01" else 0
        occurred = f"2026-11-{row['day']:02d}T09:00:00Z"
        country, site, locale = _LANG_MARKET.get(row["lang"], ("US", "amazon.com", f"{row['lang']}-US"))
        conn.execute(
            """INSERT INTO voices(
                voice_id, tenant_id, workspace_id, product_id, source_domain,
                platform, site, country_code, source_lang, locale,
                occurred_at, rating, is_own_product, is_vine,
                content_redacted, translated_zh, translated_en,
                pii_redacted_at, pii_findings_count, dedup_hash
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                row["voice_id"], "tenant_ws", "ws_main", row["product_id"], "review",
                "amazon", site, country, row["lang"], locale,
                occurred, row["rating"], is_own, 0,
                redacted, row["zh"], redacted if row["lang"] == "en" else row["zh"],
                occurred, findings_cnt, f"hash_{row['voice_id']}",
            ),
        )
        conn.execute(
            """INSERT INTO label_results(
                label_id, tenant_id, workspace_id, voice_id, theme_id,
                sentiment, intensity, intent, persona, confidence,
                label_method, is_countable, model_version, api_route
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                f"lbl_{row['voice_id']}", "tenant_ws", "ws_main", row["voice_id"],
                themes[row["theme_index"]]["theme_id"], row["sentiment"],
                4 if row["sentiment"] == "negative" else 3,
                "defect" if row["sentiment"] == "negative" else "praise", "parent", 0.9,
                "model", 1, "v7.5.1", "API1",
            ),
        )
    return len(rows)


def _seed_connections(conn) -> None:
    """Two connected stores with a few redacted owned records, so disconnect flows have real data."""
    for cid, platform, account, scopes in (
        ("conn_shopify", "shopify", "warmsprout.myshopify.com", ["read_orders", "read_returns", "read_fulfillments"]),
        ("conn_zendesk", "zendesk", "warmsprout.zendesk.com", ["tickets:read"]),
    ):
        conn.execute(
            """INSERT INTO oauth_connections(
                connection_id, tenant_id, workspace_id, platform, shop_account_id,
                kms_token_ref, scopes_json, status, last_refreshed_at
            ) VALUES (?,?,?,?,?,?,?,?,?)""",
            (cid, "tenant_ws", "ws_main", platform, account, f"kms://local-dev/{cid}", json.dumps(scopes), "connected", "2026-12-10T08:00:00Z"),
        )
    owned = [
        ("v_shop_01", "shopify", "return", "Returned: adapter ring does not fit our glass bottles.", "退货：转接环不适配玻璃奶瓶。", "THM-UD-06", "negative"),
        ("v_shop_02", "shopify", "return", "Returned: lid leaked after two weeks.", "退货：两周后盖子漏水。", "THM-PQ-10", "negative"),
        ("v_shop_03", "shopify", "order", "Gift order, asked for a gift receipt.", "礼品订单，要求附礼品小票。", "THM-CS-08", "neutral"),
        ("v_shop_04", "shopify", "return", "Returned: heating too slow for night feeds.", "退货：夜奶加热太慢。", "THM-PQ-05", "negative"),
        ("v_zd_01", "zendesk", "service_ticket", "Customer reports the charging port gets hot.", "客户反映充电口发烫。", "THM-PQ-01", "negative"),
        ("v_zd_02", "zendesk", "service_ticket", "Asked how to clean the seal ring.", "咨询密封圈如何清洗。", "THM-UD-07", "neutral"),
        ("v_zd_03", "zendesk", "service_ticket", "Display shows 37C but milk is cold.", "屏幕显示 37 度但奶是凉的。", "THM-PQ-05", "negative"),
        ("v_zd_04", "zendesk", "service_ticket", "Requested replacement adapter for wide-neck bottles.", "申请更换宽口奶瓶转接环。", "THM-UD-06", "negative"),
    ]
    for vid, platform, domain, raw, zh, tid, sent in owned:
        redacted, findings = redact_pii(raw)
        assert_zero_pii(redacted)
        conn.execute(
            """INSERT INTO voices(
                voice_id, tenant_id, workspace_id, product_id, source_domain,
                platform, site, country_code, source_lang, locale,
                occurred_at, rating, is_own_product, is_vine,
                content_redacted, translated_zh, translated_en,
                pii_redacted_at, pii_findings_count, dedup_hash
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                vid, "tenant_ws", "ws_main", "prod_ws_01", domain,
                platform, "warmsprout.com", "US", "en", "en-US",
                "2026-12-08T10:00:00Z", None, 1, 0,
                redacted, zh, redacted,
                "2026-12-08T10:01:00Z", findings, f"hash_{vid}",
            ),
        )
        conn.execute(
            """INSERT INTO label_results(
                label_id, tenant_id, workspace_id, voice_id, theme_id,
                sentiment, intensity, intent, persona, confidence,
                label_method, is_countable, model_version, api_route
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                f"lbl_{vid}",
                "tenant_ws",
                "ws_main",
                vid,
                tid,
                sent,
                4 if sent == "negative" else 3,
                "defect" if sent == "negative" else "inquiry",
                "parent",
                0.91,
                "model",
                1,
                "v7.5.1",
                "API1",
            ),
        )


def seed_demo_database(db: Database) -> dict:
    """Idempotently seed virtualized WarmSprout (暖芽母婴) data with zero PII."""
    db.apply_migrations()
    existing = db.fetch_one("SELECT tenant_id FROM tenants WHERE tenant_id = ?", ("tenant_ws",))
    themes_raw = json.loads(THEMES_PATH.read_text(encoding="utf-8"))
    themes = themes_raw["themes"] if isinstance(themes_raw, dict) else themes_raw
    if existing:
        # Older local databases predate the synthetic sample; top them up so reports can publish.
        has_sample = db.fetch_one("SELECT voice_id FROM voices WHERE voice_id = ?", ("v_syn_001",))
        added = 0
        if not has_sample:
            with db.transaction() as conn:
                added = _insert_synthetic_voices(conn, themes)
        return {"tenant_id": "tenant_ws", "workspace_id": "ws_main", "seeded": False, "voices_added": added}

    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO tenants(tenant_id, workspace_id, name, subscription_tier) VALUES (?,?,?,?)",
            ("tenant_ws", "ws_main", "WarmSprout", "growth"),
        )
        conn.execute(
            "INSERT INTO users(user_id, tenant_id, workspace_id, display_name, email_hash, role) VALUES (?,?,?,?,?,?)",
            ("user_owner", "tenant_ws", "ws_main", "Internal Reviewer", "sha256_demo_owner", "admin"),
        )
        # 1 own product (slot 0) + 10 competitor products (slots 1..10)
        conn.execute(
            """INSERT INTO monitored_products(
                product_id, tenant_id, workspace_id, parent_own_product_id,
                slot_index, is_own_product, platform, site, country_code,
                external_sku_or_asin, title, category
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            ("prod_ws_01", "tenant_ws", "ws_main", None, 0, 1, "amazon", "amazon.com", "US", "B0WS000001", "暖芽便携恒温温奶器 Pro", "母婴喂养"),
        )
        for slot in range(1, 11):
            conn.execute(
                """INSERT INTO monitored_products(
                    product_id, tenant_id, workspace_id, parent_own_product_id,
                    slot_index, is_own_product, platform, site, country_code,
                    external_sku_or_asin, title, category
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (f"prod_comp_{slot:02d}", "tenant_ws", "ws_main", "prod_ws_01", slot, 0, "amazon", "amazon.com", "US", f"B0CP0000{slot:02d}", f"竞品便携温奶器 #{slot}", "母婴喂养"),
            )

        # Load all 60 core themes
        for t in themes:
            conn.execute(
                """INSERT INTO theme_trees(
                    theme_id, tenant_id, workspace_id, layer, parent_id,
                    name_cn, name_en, definition, dept_owner, risk_level,
                    gate_status, confidence_floor
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    t["theme_id"],
                    "tenant_ws",
                    "ws_main",
                    "core",
                    None,
                    t["name_cn"],
                    t["name_en"],
                    t["definition"],
                    t["dept_owner"],
                    t["risk_level"],
                    "passed",
                    float(t["confidence_floor"]),
                ),
            )

        # Seed redacted multilingual voices + evidences + model-only label_results
        sample_voices = [
            (
                "v_01", "ev_01", "prod_ws_01", "review", "en",
                "Charged overnight and the cable became very hot near the USB-C port.",
                "整夜充电后 USB-C 接口附近的充电线明显发烫。",
                themes[0]["theme_id"], "negative", 0.94,
            ),
            (
                "v_02", "ev_02", "prod_ws_01", "return", "de",
                "Nach zwei Wochen zeigt das Display 37 Grad, aber die Milch bleibt kalt.",
                "使用两周后屏幕显示 37 度，但奶还是凉的。",
                themes[4]["theme_id"], "negative", 0.91,
            ),
            (
                "v_03", "ev_03", "prod_ws_01", "buyer_message", "en",
                "Bottle adapter leaks slightly with wide-neck glass bottles when tilted.",
                "搭配宽口玻璃奶瓶倾斜时转接环有轻微漏水。",
                themes[9]["theme_id"], "negative", 0.88,
            ),
            (
                "v_04", "ev_04", "prod_ws_01", "review", "ja",
                "軽くて旅行バッグに入れやすい。夜間授乳がとても楽になりました。",
                "很轻便，方便装进旅行包，夜间喂奶轻松很多。",
                themes[19]["theme_id"], "positive", 0.92,
            ),
        ]
        for vid, eid, pid, domain, lang, raw_txt, zh_txt, tid, sent, conf in sample_voices:
            redacted, findings_cnt = redact_pii(raw_txt)
            assert_zero_pii(redacted)
            country, site, locale = _LANG_MARKET.get(lang, ("US", "amazon.com", f"{lang}-US"))
            conn.execute(
                """INSERT INTO voices(
                    voice_id, tenant_id, workspace_id, product_id, source_domain,
                    platform, site, country_code, source_lang, locale,
                    occurred_at, rating, is_own_product, is_vine,
                    content_redacted, translated_zh, translated_en,
                    pii_redacted_at, pii_findings_count, dedup_hash
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    vid, "tenant_ws", "ws_main", pid, domain,
                    "amazon", site, country, lang, locale,
                    "2026-12-10T08:00:00Z", 1 if sent == "negative" else 5, 1, 0,
                    redacted, zh_txt, redacted if lang == "en" else zh_txt,
                    "2026-12-10T08:01:00Z", findings_cnt, f"hash_{vid}",
                ),
            )
            conn.execute(
                """INSERT INTO evidences(
                    evidence_id, tenant_id, workspace_id, voice_id, product_id,
                    source_domain, source_platform, source_url, fetched_at,
                    source_lang, locale, is_own_product,
                    content_redacted, translated_zh, translated_en, pii_redacted_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    eid, "tenant_ws", "ws_main", vid, pid,
                    domain, "amazon", f"https://example.invalid/{vid}", "2026-12-10T08:00:00Z",
                    lang, f"{lang}-US", 1,
                    redacted, zh_txt, redacted if lang == "en" else zh_txt, "2026-12-10T08:01:00Z",
                ),
            )
            conn.execute(
                """INSERT INTO label_results(
                    label_id, tenant_id, workspace_id, voice_id, theme_id,
                    sentiment, intensity, intent, persona, confidence,
                    label_method, is_countable, model_version, api_route
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    f"lbl_{vid}", "tenant_ws", "ws_main", vid, tid,
                    sent, 4 if sent == "negative" else 5, "defect" if sent == "negative" else "praise", "parent", conf,
                    "model", 1, "v7.5.1", "API1",
                ),
            )

        _insert_synthetic_voices(conn, themes)
        _seed_connections(conn)

        # Seed expert grants L1..L4
        for lvl, exp_id in [(1, "exp_l1"), (2, "exp_l2"), (3, "exp_l3"), (4, "exp_voc")]:
            conn.execute(
                """INSERT INTO expert_grants(
                    grant_id, tenant_id, workspace_id, expert_id, level,
                    decision_scope, scope_ref_id, granted_by
                ) VALUES (?,?,?,?,?,?,?,?)""",
                (f"grant_{exp_id}", "tenant_ws", "ws_main", exp_id, lvl, "workspace", "ws_main", "user_owner"),
            )

    return {"tenant_id": "tenant_ws", "workspace_id": "ws_main", "seeded": True, "themes_loaded": len(themes)}


def build_static_tokens(
    env: Optional[Mapping[str, str]] = None,
    *,
    tenant_id: str = "tenant_ws",
    workspace_id: str = "ws_main",
    user_id: str = "user_owner",
) -> Dict[str, Dict[str, Any]]:
    """Return static dev session tokens; guaranteed empty when VOC_ENV=production."""
    env_map = os.environ if env is None else env
    if str(env_map.get("VOC_ENV", "development")).strip().lower() == "production":
        return {}
    token_val = str(env_map.get("VOC_DEV_BEARER_TOKEN") or "sage_internal_dev_token").strip()
    return {
        token_val: {
            "tenant_id": str(env_map.get("VOC_TENANT_ID") or tenant_id),
            "workspace_id": str(env_map.get("VOC_WORKSPACE_ID") or workspace_id),
            "user_id": str(env_map.get("VOC_USER_ID") or user_id),
            "role": "admin",
        }
    }


def _build_optional_tagger(
    env_map: Mapping[str, str],
) -> tuple[Any, Optional[Path], Optional[bool]]:
    """Mount an A7-gated OpenAICompatiblePredictor when VOC_REAL_TAGGER_ENABLED=true."""
    enabled = str(env_map.get("VOC_REAL_TAGGER_ENABLED") or "").strip().lower() == "true"
    raw_receipt = str(env_map.get("VOC_TAGGER_GATE_RECEIPT") or "").strip()
    receipt_path = Path(raw_receipt) if raw_receipt else None
    if not enabled:
        return None, receipt_path, None

    from backend.nlp.openai_predictor import THEMES_60_PATH, OpenAICompatiblePredictor
    from backend.nlp.serving import verify_serving_gate_receipt

    provider = str(env_map.get("VOC_TAGGER_PROVIDER") or "deepseek").strip().lower()
    model = str(env_map.get("VOC_LLM_MODEL") or "").strip() or None
    max_budget = float(env_map.get("VOC_TAGGER_MAX_BUDGET_USD") or "25.0")
    predictor = OpenAICompatiblePredictor.from_env(
        provider,
        env=env_map,
        model=model,
        max_budget_usd=max_budget,
        themes_path=THEMES_60_PATH,
    )
    verify_serving_gate_receipt(receipt_path, predictor.binding_fingerprint(), approval_enabled=True)
    return predictor, receipt_path, True


def main() -> None:
    voc_env = str(os.environ.get("VOC_ENV", "development")).strip().lower()
    if voc_env == "production":
        from backend.core.prod_check import run_production_self_check

        report = run_production_self_check(os.environ, check_db=True)
        if not report["ok"]:
            failed = [c["name"] for c in report["checks"] if c["level"] == "required" and not c["ok"]]
            print(
                f"Refusing to start in production mode; failed checks: {', '.join(failed)}",
                file=sys.stderr,
                flush=True,
            )
            sys.exit(1)

    default_db_path = str(ROOT / "backend" / "voc_workbench_dev.sqlite3")
    explicit_db = str(os.environ.get("VOC_DB_PATH") or "").strip()
    db_path = explicit_db or default_db_path
    host = os.environ.get("VOC_HOST", "127.0.0.1")
    port = int(os.environ.get("VOC_PORT", "8787"))

    from backend.analytics.extended_insights import resolve_lineage_manifest, resolve_listing_pack

    db = Database(db_path)
    db.apply_migrations()
    existing_tenant = db.fetch_one("SELECT tenant_id, workspace_id, name FROM tenants LIMIT 1")
    if voc_env == "production":
        info: Dict[str, Any] = {"mode": "production", "seeded": False}
    elif explicit_db and existing_tenant is not None:
        # Never seed demo data into an existing external / staging database.
        info = {
            "mode": "external_db",
            "tenant_id": str(existing_tenant["tenant_id"]),
            "workspace_id": str(existing_tenant["workspace_id"]),
            "seeded": False,
        }
    else:
        info = seed_demo_database(db)

    active_tenant_id = str(info.get("tenant_id") or "tenant_ws")
    active_workspace_id = str(info.get("workspace_id") or "ws_main")
    admin_row = db.fetch_one(
        "SELECT user_id FROM users WHERE tenant_id = ? AND workspace_id = ? LIMIT 1",
        (active_tenant_id, active_workspace_id),
    )
    active_user_id = str(admin_row["user_id"]) if admin_row else "user_owner"

    lineage_manifest = resolve_lineage_manifest(db_path=db_path if explicit_db else None, env=os.environ)
    listing_pack = resolve_listing_pack(lineage_manifest, env=os.environ)
    predictor, receipt_path, real_tagger_enabled = _build_optional_tagger(os.environ)

    static_tokens = build_static_tokens(
        os.environ,
        tenant_id=active_tenant_id,
        workspace_id=active_workspace_id,
        user_id=active_user_id,
    )
    router = VocApiRouter(
        db,
        SessionTokenStore(db, static_tokens),
        default_workspace_id=active_workspace_id,
        sso_config=SsoConfig.from_env(),
        connector_config=ConnectorConfig.from_env(),
        runtime_env=voc_env,
        tagger_predictor=predictor,
        gate_receipt_path=receipt_path,
        real_tagger_enabled=real_tagger_enabled,
        lineage_manifest=lineage_manifest,
        listing_pack=listing_pack,
    )
    srv = create_http_server(router, host=host, port=port)
    print(
        f"Sage Customer Voice Workbench API listening on http://{host}:{port} | seed={info} | "
        f"lineage={'loaded' if lineage_manifest else 'none'} | real_tagger={bool(real_tagger_enabled)}",
        flush=True,
    )
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.shutdown()
        srv.server_close()


if __name__ == "__main__":
    main()
