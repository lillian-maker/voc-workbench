"""Database helper with CR-01..CR-14 migration loader, FK enforcement, and tenant isolation."""

from __future__ import annotations

import contextlib
import os
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, FrozenSet, Iterator, List, Optional, Sequence, Tuple


DEFAULT_MIGRATION_PATH = (
    Path(__file__).resolve().parent.parent / "migrations" / "0001_cr01_to_cr14.sql"
)

TENANT_SCOPED_TABLES: FrozenSet[str] = frozenset(
    {
        "tenants",
        "users",
        "monitored_products",
        "oauth_connections",
        "voices",
        "evidences",
        "theme_trees",
        "subcluster_versions",
        "label_results",
        "metric_snapshots",
        "tracked_claims",
        "action_items",
        "ai_visibility_prompts",
        "ai_visibility_runs",
        "ai_visibility_answers",
        "expert_grants",
        "audit_logs",
        "claim_registry",
        "reports",
        "app_artifact_pointers",
        "cost_ledger",
        "query_quota_daily",
        "scheduled_builds",
        "seller_uploads",
        "seller_table_rows",
        "product_events",
        "auth_sessions",
        "connector_records",
        "connector_sync_state",
        "connector_credentials",
        "mail_relay_routes",
        "ad_report_jobs",
        "ad_search_term_rows",
        "workspace_onboarding",
        "collection_jobs",
        "action_handoff_snapshots",
        "orders",
        "workspace_expert_auth",
    }
)

GLOBAL_TABLES: FrozenSet[str] = frozenset({"public_raw_cache", "price_catalog"})


class TenantIsolationError(PermissionError):
    """Raised when a query violates multi-tenant isolation boundaries."""


class Database:
    """SQLite-backed (PostgreSQL-SQL-compatible) DB helper enforcing FK and tenant scoping."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(
            db_path, isolation_level=None, check_same_thread=False
        )
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON;")

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    def apply_migrations(self, migration_path: Optional[os.PathLike] = None) -> None:
        """Apply SQL migrations idempotently while preventing older table-rebuild migrations from downgrading newer schemas."""
        if migration_path is not None:
            paths = [Path(migration_path)]
        else:
            paths = sorted(Path(DEFAULT_MIGRATION_PATH).parent.glob("*.sql"))
        with self._lock:
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    filename TEXT PRIMARY KEY,
                    applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            cur = self.conn.execute("SELECT filename FROM schema_migrations")
            applied = {str(r[0]) for r in cur.fetchall()}
            cur.close()
            for path in paths:
                if path.name in applied:
                    continue
                if path.name == "0011_social_source_domain.sql":
                    # Never let 0011 rebuild `voices` with an older CHECK constraint if 0013 already widened it.
                    c2 = self.conn.execute(
                        "SELECT sql FROM sqlite_master WHERE type='table' AND name='voices'"
                    )
                    row = c2.fetchone()
                    c2.close()
                    if row and "'seller_feedback'" in str(row[0] or ""):
                        self.conn.execute(
                            "INSERT OR IGNORE INTO schema_migrations(filename) VALUES (?)",
                            (path.name,),
                        )
                        continue
                self.conn.executescript(path.read_text(encoding="utf-8"))
                self.conn.execute(
                    "INSERT OR IGNORE INTO schema_migrations(filename) VALUES (?)",
                    (path.name,),
                )
            # executescript resets implicit transaction state; re-assert foreign_keys pragma.
            self.conn.execute("PRAGMA foreign_keys = ON;")

    @contextlib.contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run statements in an atomic transaction; roll back completely on any exception."""
        with self._lock:
            in_tx = self.conn.in_transaction
            if not in_tx:
                self.conn.execute("BEGIN IMMEDIATE;")
            try:
                yield self.conn
                if not in_tx:
                    self.conn.execute("COMMIT;")
            except Exception:
                if not in_tx and self.conn.in_transaction:
                    self.conn.execute("ROLLBACK;")
                raise

    # Each cursor is closed while the lock is held. The connection is shared across
    # request threads, and a cursor finalised after the lock is released races with
    # another thread's statement inside SQLite and can crash the process.
    def execute(
        self, sql: str, params: Sequence[Any] = ()
    ) -> int:
        """Run one statement and return the number of affected rows."""
        with self._lock:
            cur = self.conn.execute(sql, tuple(params))
            try:
                return cur.rowcount
            finally:
                cur.close()

    def fetch_all(
        self, sql: str, params: Sequence[Any] = ()
    ) -> List[Dict[str, Any]]:
        with self._lock:
            cur = self.conn.execute(sql, tuple(params))
            try:
                return [dict(row) for row in cur.fetchall()]
            finally:
                cur.close()

    def fetch_one(
        self, sql: str, params: Sequence[Any] = ()
    ) -> Optional[Dict[str, Any]]:
        with self._lock:
            cur = self.conn.execute(sql, tuple(params))
            try:
                row = cur.fetchone()
                return dict(row) if row is not None else None
            finally:
                cur.close()

    def tenant_select(
        self,
        table: str,
        tenant_id: str,
        workspace_id: Optional[str] = None,
        where: Optional[str] = None,
        params: Sequence[Any] = (),
        order_by: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Query a tenant-scoped table with mandatory tenant_id (+ optional workspace_id) filter."""
        if not tenant_id or not isinstance(tenant_id, str):
            raise TenantIsolationError("tenant_id is required for tenant-scoped queries")
        if table in GLOBAL_TABLES:
            raise TenantIsolationError(
                f"Table '{table}' is global read-only and has no tenant_id; use read_public_cache() or global lookup"
            )
        if table not in TENANT_SCOPED_TABLES:
            raise TenantIsolationError(f"Unknown or non-allowlisted table '{table}'")

        clauses: List[str] = ["tenant_id = ?"]
        bind_params: List[Any] = [tenant_id]

        if workspace_id is not None:
            clauses.append("workspace_id = ?")
            bind_params.append(workspace_id)

        if where:
            clauses.append(f"({where})")
            bind_params.extend(params)

        sql = f"SELECT * FROM {table} WHERE {' AND '.join(clauses)}"
        if order_by:
            sql += f" ORDER BY {order_by}"
        if limit is not None:
            sql += " LIMIT ?"
            bind_params.append(int(limit))

        return self.fetch_all(sql, bind_params)

    def read_public_cache(
        self, cache_key: str, now_iso: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Read a non-expired entry from global read-only public_raw_cache (CR-06)."""
        if now_iso is not None:
            return self.fetch_one(
                "SELECT * FROM public_raw_cache WHERE cache_key = ? AND expires_at > ?",
                (cache_key, now_iso),
            )
        return self.fetch_one(
            "SELECT * FROM public_raw_cache WHERE cache_key = ? AND expires_at > CURRENT_TIMESTAMP",
            (cache_key,),
        )

    def list_tables(self) -> List[str]:
        rows = self.fetch_all(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
        return [r["name"] for r in rows]

    def table_columns(self, table: str) -> List[str]:
        if table not in TENANT_SCOPED_TABLES and table not in GLOBAL_TABLES:
            raise TenantIsolationError(f"Unknown table '{table}'")
        rows = self.fetch_all(f"PRAGMA table_info({table})")
        return [r["name"] for r in rows]
