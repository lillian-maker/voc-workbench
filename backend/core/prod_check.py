"""Production configuration self-check for Customer Voice Workbench (F3).

Verifies environment safety before production startup without printing, logging, or returning
any secret values. Run with:
    python3 -m backend.core.prod_check
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

from ..connectors.b4_service import ConnectorConfig, _DEV_DEFAULTS
from .db import Database

# Names only — values are read from environment and never echoed.
REQUIRED_SECRET_SPECS = (
    ("SAGE_WORKBENCH_SSO_SECRET", 32),
    ("VOC_KMS_MASTER_KEY", 16),
    ("VOC_CONNECTOR_HASH_KEY", 16),
    ("VOC_RELAY_ROUTE_SECRET", 16),
    ("VOC_RELAY_INGRESS_SECRET", 16),
)

_WEAK_SUBSTRINGS = ("local-dev", "dev-only", "changeme", "example", "placeholder", "test-secret")


def _check(name: str, level: str, ok: bool, detail: str) -> Dict[str, Any]:
    return {"name": name, "level": level, "ok": ok, "detail": detail}


def _looks_like_dev_secret(value: str) -> bool:
    if value in _DEV_DEFAULTS.values():
        return True
    low = value.lower()
    return any(marker in low for marker in _WEAK_SUBSTRINGS)


def run_production_self_check(
    env: Optional[Mapping[str, str]] = None,
    *,
    check_db: bool = True,
) -> Dict[str, Any]:
    """Validate all production deployment guardrails. Never returns or logs secret values."""
    env_map = os.environ if env is None else env
    checks: List[Dict[str, Any]] = []

    voc_env = str(env_map.get("VOC_ENV", "")).strip().lower()
    checks.append(
        _check(
            "voc_env_production",
            "required",
            voc_env == "production",
            "VOC_ENV 已设为 production" if voc_env == "production" else "VOC_ENV 必须设为 production",
        )
    )

    from ..run_server import build_static_tokens

    static_tokens = build_static_tokens(dict(env_map))
    has_dev_token = "sage_internal_dev_token" in static_tokens or bool(static_tokens)
    checks.append(
        _check(
            "no_dev_token",
            "required",
            not has_dev_token,
            "开发令牌已关闭" if not has_dev_token else "生产环境禁止启用开发令牌（sage_internal_dev_token）",
        )
    )

    # Validate required secrets (existence, min length, non-dev placeholder, uniqueness)
    seen_values: Dict[str, str] = {}
    for var_name, min_len in REQUIRED_SECRET_SPECS:
        val = str(env_map.get(var_name) or "")
        if not val:
            checks.append(_check(f"secret:{var_name}", "required", False, f"{var_name} 未设置"))
            continue
        if len(val) < min_len:
            checks.append(
                _check(
                    f"secret:{var_name}",
                    "required",
                    False,
                    f"{var_name} 长度不足（要求至少 {min_len} 字节）",
                )
            )
            continue
        if _looks_like_dev_secret(val):
            checks.append(
                _check(
                    f"secret:{var_name}",
                    "required",
                    False,
                    f"{var_name} 疑似开发占位密钥，必须替换为随机高熵密钥",
                )
            )
            continue
        if val in seen_values:
            checks.append(
                _check(
                    f"secret:{var_name}",
                    "required",
                    False,
                    f"{var_name} 与 {seen_values[val]} 复用了相同密钥，必须独立生成",
                )
            )
            continue
        seen_values[val] = var_name
        checks.append(_check(f"secret:{var_name}", "required", True, f"{var_name} 已配置（长度合规）"))

    # Verify ConnectorConfig actually constructs cleanly under this env
    connector_cfg = ConnectorConfig.from_env(env_map) if voc_env == "production" else None
    if voc_env == "production":
        checks.append(
            _check(
                "connector_config_ready",
                "required",
                connector_cfg is not None,
                "连接器加密与签名配置就绪" if connector_cfg is not None else "连接器加密配置未通过校验",
            )
        )

    # Database path & writability check
    db_path_raw = str(env_map.get("VOC_DB_PATH") or "").strip()
    if not db_path_raw:
        checks.append(_check("db_path", "required", False, "VOC_DB_PATH 未设置（生产环境不得使用默认开发库）"))
    elif db_path_raw == ":memory:":
        checks.append(_check("db_path", "required", False, "VOC_DB_PATH 不得为 :memory:"))
    elif Path(db_path_raw).name == "voc_workbench_dev.sqlite3":
        checks.append(_check("db_path", "required", False, "VOC_DB_PATH 不得指向开发库 voc_workbench_dev.sqlite3"))
    else:
        db_file = Path(db_path_raw)
        parent = db_file.parent
        parent_ok = parent.exists() and os.access(parent, os.W_OK)
        if not parent_ok:
            checks.append(_check("db_path", "required", False, f"数据库目录不可写或不存在：{parent}"))
        elif check_db:
            try:
                db = Database(str(db_file))
                db.apply_migrations()
                db.fetch_one("SELECT 1 AS ok")
                db.close()
                checks.append(_check("db_path", "required", True, "数据库可写且迁移校验通过"))
            except Exception as exc:  # noqa: BLE001 - report error type without leaking data
                checks.append(_check("db_path", "required", False, f"数据库迁移或连通失败：{exc.__class__.__name__}"))
        else:
            checks.append(_check("db_path", "required", True, "数据库路径与目录权限合规"))

    # Recommended (non-blocking) checks for external integrations still in progress
    ads_vars = ("AMAZON_ADS_CLIENT_ID", "AMAZON_ADS_CLIENT_SECRET", "AMAZON_ADS_REDIRECT_URI")
    ads_ready = all(bool(str(env_map.get(v) or "").strip()) for v in ads_vars)
    checks.append(
        _check(
            "optional:amazon_ads_oauth",
            "recommended",
            ads_ready,
            "Amazon Ads 授权参数已配置" if ads_ready else "Amazon Ads 授权参数未配置（B3 审核通过后补充）",
        )
    )

    llm_vars = ("DEEPSEEK_API_KEY", "MOONSHOT_API_KEY", "KIMI_API_KEY", "VOC_LLM_API_KEY", "OPENAI_API_KEY")
    llm_ready = any(bool(str(env_map.get(v) or "").strip()) for v in llm_vars)
    checks.append(
        _check(
            "optional:llm_tagging_key",
            "recommended",
            llm_ready,
            "打标模型密钥已配置" if llm_ready else "打标模型密钥未配置（A7-② 接真实模型后补充）",
        )
    )

    login_url = str(env_map.get("SAGE_LOGIN_URL") or "").strip()
    checks.append(
        _check(
            "optional:sage_login_url",
            "recommended",
            bool(login_url),
            "SAGE_LOGIN_URL 已显式配置" if login_url else "SAGE_LOGIN_URL 未显式配置，将使用默认值 /login?next=customer-voice",
        )
    )

    required_failures = [c for c in checks if c["level"] == "required" and not c["ok"]]
    warnings = [c for c in checks if c["level"] == "recommended" and not c["ok"]]
    return {
        "ok": len(required_failures) == 0,
        "required_passed": sum(1 for c in checks if c["level"] == "required" and c["ok"]),
        "required_total": sum(1 for c in checks if c["level"] == "required"),
        "warnings_count": len(warnings),
        "checks": checks,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Customer Voice Workbench production configuration self-check (F3).")
    parser.add_argument("--json", action="store_true", help="output machine-readable JSON")
    parser.add_argument("--skip-db", action="store_true", help="skip live SQLite migration connectivity check")
    args = parser.parse_args(argv)

    report = run_production_self_check(os.environ, check_db=not args.skip_db)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for c in report["checks"]:
            tag = "PASS" if c["ok"] else ("FAIL" if c["level"] == "required" else "WARN")
            print(f"[{tag}] ({c['level']}) {c['name']}: {c['detail']}")
        summary = "PASSED" if report["ok"] else "FAILED"
        print(
            f"RESULT: {summary} "
            f"(required {report['required_passed']}/{report['required_total']}, warnings {report['warnings_count']})"
        )
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
