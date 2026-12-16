#!/usr/bin/env python3
"""Concurrent read/write stress test for shared SQLite connection (F4)."""

from __future__ import annotations

import argparse
import sys
import tempfile
import threading
import time
from pathlib import Path

from _common import CheckRunner, ensure_repo_on_path


def run(duration_seconds: float = 10.0) -> int:
    ensure_repo_on_path()
    from backend.api.server import VocApiRouter
    from backend.core.db import Database
    from backend.run_server import seed_demo_database

    runner = CheckRunner()
    errs = []
    with tempfile.TemporaryDirectory(prefix="voc_stress_") as tmpdir:
        db = Database(str(Path(tmpdir) / "stress.sqlite3"))
        seed_demo_database(db)
        router = VocApiRouter(
            db,
            {"a": {"tenant_id": "tenant_ws", "workspace_id": "ws_main", "user_id": "user_owner", "role": "admin"}},
        )
        headers = {"Authorization": "Bearer a"}
        stop = time.time() + float(duration_seconds)

        def reader():
            while time.time() < stop:
                for path in (
                    "/api/v1/workbench/overview",
                    "/api/v1/workbench/products",
                    "/api/v1/workbench/actions",
                    "/api/v1/workbench/connections",
                ):
                    try:
                        status, _ = router.handle_request("GET", path, headers=headers)
                        if status >= 500:
                            errs.append(f"GET {path} -> {status}")
                    except Exception as exc:
                        errs.append(repr(exc)[:120])

        def writer():
            while time.time() < stop:
                try:
                    s1, _ = router.handle_request(
                        "POST",
                        "/api/v1/workbench/events",
                        headers=headers,
                        body={
                            "event_name": "wb_home_view",
                            "props": {"lens_selected": "boss", "p0_count": 1, "focus_count": 3},
                        },
                    )
                    s2, _ = router.handle_request(
                        "POST",
                        "/api/v1/workbench/actions/handoff",
                        headers=headers,
                        body={"product_id": "prod_ws_01", "title": "t", "severity": "P2", "item_type": "action"},
                    )
                    if s1 >= 500 or s2 >= 500:
                        errs.append(f"POST status {s1}/{s2}")
                except Exception as exc:
                    errs.append(repr(exc)[:120])

        threads = [threading.Thread(target=reader) for _ in range(6)] + [threading.Thread(target=writer) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

    runner.check(f"并发压测 {duration_seconds:.1f}s 零异常零 5xx", len(errs) == 0, errs[:3])
    return runner.summary()


def main() -> int:
    parser = argparse.ArgumentParser(description="Run SQLite concurrency stress test.")
    parser.add_argument("seconds", nargs="?", type=float, default=10.0, help="Stress duration in seconds.")
    args = parser.parse_args()
    return run(args.seconds)


if __name__ == "__main__":
    sys.exit(main())
