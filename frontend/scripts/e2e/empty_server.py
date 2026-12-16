#!/usr/bin/env python3
"""Empty-workspace test backend for first-use E2E checks (tok_new / tok_col)."""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

from _common import ensure_repo_on_path

EMPTY_TOKENS = {
    "tok_new": {"tenant_id": "tenant_new", "workspace_id": "ws_new", "user_id": "u_new", "role": "admin"},
    "tok_col": {"tenant_id": "tenant_col", "workspace_id": "ws_col", "user_id": "u_col", "role": "admin"},
}


def setup_empty_tenants(db) -> None:
    with db.transaction() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO tenants(tenant_id, workspace_id, name, subscription_tier) "
            "VALUES ('tenant_new','ws_new','新卖家','starter')"
        )
        conn.execute(
            "INSERT OR IGNORE INTO tenants(tenant_id, workspace_id, name, subscription_tier) "
            "VALUES ('tenant_col','ws_col','收集中卖家','starter')"
        )
        conn.execute(
            """INSERT OR IGNORE INTO monitored_products(
                product_id, tenant_id, workspace_id, is_own_product, platform,
                site, country_code, external_sku_or_asin, title
            ) VALUES ('prod_col_1','tenant_col','ws_col',1,'amazon','amazon.com','US','B0COL00001','新品')"""
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run empty-workspace backend for first-use checks.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--db", default="", help="Optional SQLite path; defaults to a fresh temp DB.")
    parser.add_argument("--fresh", action="store_true", help="Remove existing DB file before seeding.")
    args = parser.parse_args()

    ensure_repo_on_path()
    from backend.api.server import VocApiRouter, create_http_server
    from backend.core.db import Database
    from backend.run_server import seed_demo_database

    tmp_ctx = None
    if args.db:
        db_path = Path(args.db)
        if args.fresh and db_path.exists():
            db_path.unlink()
    else:
        tmp_ctx = tempfile.TemporaryDirectory(prefix="voc_empty_srv_")
        db_path = Path(tmp_ctx.name) / "empty_ws.sqlite3"

    try:
        db = Database(str(db_path))
        seed_demo_database(db)
        setup_empty_tenants(db)
        srv = create_http_server(VocApiRouter(db, EMPTY_TOKENS), host=args.host, port=args.port)
        print(f"empty server listening on http://{args.host}:{args.port} (db={db_path})", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            srv.shutdown()
            srv.server_close()
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


if __name__ == "__main__":
    main()
