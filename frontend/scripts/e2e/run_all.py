#!/usr/bin/env python3
"""Unified entry point to run all customer-voice workbench E2E acceptance suites.

Prerequisites:
  - Backend running on http://127.0.0.1:8787 (cd backend && python3 run_server.py)
  - Vite dev server running on http://localhost:5179 (cd frontend && npx vite --port 5179 --strictPort)

Usage:
  python3 frontend/scripts/e2e/run_all.py
  python3 frontend/scripts/e2e/run_all.py --only main_flow,first_use
  python3 frontend/scripts/e2e/run_all.py --with-a11y --stress-seconds 5
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import DEFAULT_API_URL, DEFAULT_BASE_URL, FRONTEND_DIR
import batch1_check
import batch2_check
import d11_check
import d13_e2e
import d15_check
import d16_check
import db_stress
import drawer_refinement_check
import e6_check
import e7_check
import final_seal_check
import first_use_check
import full_closure_ae_check
import g1_check
import main_flow
import stage1_overview_check
import stage2_overview_check
import stage3_closed_loop_check
import stage4_roles_and_routing_check
import stage5_structural_roles_check
import stage6_overview_polish_check
import stage_ab_extended_check


def _run_a11y(base_url: str) -> int:
    cmd = [sys.executable, str(FRONTEND_DIR / "scripts" / "a11y_check.py"), "--base", f"{base_url}/"]
    return subprocess.call(cmd)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run all E2E acceptance suites for the workbench.")
    parser.add_argument("--base", default=DEFAULT_BASE_URL, help="Frontend base URL (default: http://localhost:5179)")
    parser.add_argument("--api", default=DEFAULT_API_URL, help="Backend API URL (default: http://127.0.0.1:8787)")
    parser.add_argument(
        "--only",
        default="",
        help="Comma-separated suite names to run (choices: main_flow,first_use,d11,d13,e7,db_stress,a11y).",
    )
    parser.add_argument("--with-a11y", action="store_true", help="Also run frontend/scripts/a11y_check.py.")
    parser.add_argument("--stress-seconds", type=float, default=5.0, help="Duration for db_stress (default: 5s).")
    parser.add_argument("--screenshots-dir", default="", help="Optional screenshot directory for first_use.")
    args = parser.parse_args()

    base = args.base.rstrip("/")
    api = args.api.rstrip("/")

    registry: Dict[str, Callable[[], int]] = {
        "main_flow": lambda: main_flow.run(base, api),
        "first_use": lambda: first_use_check.run(base, screenshots_dir=args.screenshots_dir),
        "d11": lambda: d11_check.run(base, api),
        "d13": lambda: d13_e2e.run(base),
        "d15": lambda: d15_check.run(base),
        "d16": lambda: d16_check.run(base, api),
        "e6": lambda: e6_check.run(base),
        "e7": lambda: e7_check.run(base),
        "g1": lambda: g1_check.run(base),
        "batch1": lambda: batch1_check.run(base),
        "batch2": lambda: batch2_check.run(base),
        "stage1": lambda: stage1_overview_check.run(base),
        "stage2": lambda: stage2_overview_check.run(base),
        "stage3": lambda: stage3_closed_loop_check.run(base),
        "stage4": lambda: stage4_roles_and_routing_check.run(base),
        "stage5": lambda: stage5_structural_roles_check.run(base),
        "stage6": lambda: stage6_overview_polish_check.run(base),
        "full_closure": lambda: full_closure_ae_check.run(base),
        "drawer_refinement": lambda: drawer_refinement_check.run(base),
        "final_seal": lambda: final_seal_check.run(base, screenshots_dir=args.screenshots_dir),
        "stage_ab": lambda: stage_ab_extended_check.run(base),
        "db_stress": lambda: db_stress.run(args.stress_seconds),
        "a11y": lambda: _run_a11y(base),
    }

    if args.only:
        selected = [s.strip() for s in args.only.split(",") if s.strip()]
        unknown = [s for s in selected if s not in registry]
        if unknown:
            print(f"Unknown suite(s): {', '.join(unknown)}. Valid: {', '.join(registry)}", file=sys.stderr)
            return 2
    else:
        selected = ["main_flow", "first_use", "d11", "d13", "d15", "d16", "e6", "e7", "g1", "batch1", "batch2", "stage1", "stage2", "stage3", "stage4", "stage5", "stage6", "full_closure", "drawer_refinement", "final_seal", "stage_ab", "db_stress"]
        if args.with_a11y:
            selected.append("a11y")

    results: List[Tuple[str, int, float]] = []
    for name in selected:
        print(f"\n==================== [{name}] ====================", flush=True)
        t0 = time.monotonic()
        try:
            code = registry[name]()
        except Exception as exc:
            print(f"FAIL suite {name} raised exception: {exc}", flush=True)
            code = 1
        dt = time.monotonic() - t0
        results.append((name, code, dt))

    print("\n==================== E2E 汇总 ====================", flush=True)
    failed = 0
    for name, code, dt in results:
        status = "PASS" if code == 0 else "FAIL"
        if code != 0:
            failed += 1
        print(f"  {status:4s}  {name:12s}  ({dt:.1f}s)", flush=True)

    print(f"TOTAL {len(results) - failed}/{len(results)} suites passed.", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
