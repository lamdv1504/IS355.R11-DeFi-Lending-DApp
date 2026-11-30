"""Ensure local `.env` has valid auth, AES-256-GCM, and local demo role settings.

Prevents first-run `HTTP 503 ("AUTH_TOKEN_SECRET must contain at least 32 bytes.")`,
missing `ADMIN_WALLETS` for local demo controls, or placeholder `DOCUMENT_AES_KEY_HEX`
errors when running `scripts/start_all.bat` / `scripts/start_all.sh`.

Security rules:
- Never commits `.env` and never prints secret values to stdout/stderr.
- Never overwrites existing valid secrets or user API keys (`SEPOLIA_*`, `PINATA_*`,
  `ETHERSCAN_API_KEY`).
- Only auto-populates Hardhat local `ADMIN_WALLETS` / `LENDER_WALLETS` when
  `ACTIVE_NETWORK` is local (`local`, `localhost`, `hardhat`, or empty).
"""

from __future__ import annotations

import argparse
import re
import secrets
import shutil
import sys
from pathlib import Path
from typing import Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ENV_PATH = PROJECT_ROOT / ".env"
DEFAULT_EXAMPLE_PATH = PROJECT_ROOT / ".env.example"

LOCAL_ADMIN_WALLETS = "0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266"
LOCAL_LENDER_WALLETS = (
    "0x70997970C51812dc3A010C7d01b50e0d17dc79C8,"
    "0x90F79bf6EB2c4f870365E785982E1f101E93b906"
)

_HEX_64_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_DEMO_AES_KEYS = frozenset(
    {
        "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
        "0" * 64,
        "f" * 64,
    }
)


def _parse_env_map(lines: List[str]) -> Dict[str, str]:
    values: Dict[str, str] = {}
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, raw_val = stripped.split("=", 1)
        values[key.strip()] = raw_val.strip().strip('"').strip("'")
    return values


def _is_valid_aes_key(value: str) -> bool:
    cleaned = value.strip()
    if not _HEX_64_RE.fullmatch(cleaned):
        return False
    return cleaned.lower() not in _DEMO_AES_KEYS


def ensure_local_env(
    *,
    env_path: Path = DEFAULT_ENV_PATH,
    example_path: Path = DEFAULT_EXAMPLE_PATH,
    check_only: bool = False,
) -> Dict[str, object]:
    """Validate and (unless `check_only=True`) repair local `.env` in place."""
    created_from_example = False
    if not env_path.exists():
        if check_only:
            return {
                "ok": False,
                "created_from_example": False,
                "updated_keys": [],
                "missing_or_invalid": [".env (file missing)"],
            }
        if example_path.is_file():
            shutil.copy2(example_path, env_path)
            created_from_example = True
        else:
            env_path.write_text("", encoding="utf-8")

    lines = env_path.read_text(encoding="utf-8").splitlines()
    current = _parse_env_map(lines)
    active_network = (current.get("ACTIVE_NETWORK") or "local").strip().lower()
    is_local = active_network in ("", "local", "localhost", "hardhat")

    updates: Dict[str, str] = {}
    issues: List[str] = []

    auth_secret = current.get("AUTH_TOKEN_SECRET", "")
    if len(auth_secret.encode("utf-8")) < 32:
        issues.append("AUTH_TOKEN_SECRET")
        updates["AUTH_TOKEN_SECRET"] = secrets.token_urlsafe(48)

    if not current.get("AUTH_DOMAIN", "").strip():
        issues.append("AUTH_DOMAIN")
        updates["AUTH_DOMAIN"] = "localhost"

    aes_key = current.get("DOCUMENT_AES_KEY_HEX", "")
    if not _is_valid_aes_key(aes_key):
        issues.append("DOCUMENT_AES_KEY_HEX")
        updates["DOCUMENT_AES_KEY_HEX"] = secrets.token_hex(32)

    if is_local:
        if not current.get("ADMIN_WALLETS", "").strip():
            issues.append("ADMIN_WALLETS")
            updates["ADMIN_WALLETS"] = LOCAL_ADMIN_WALLETS
        if not current.get("LENDER_WALLETS", "").strip():
            issues.append("LENDER_WALLETS")
            updates["LENDER_WALLETS"] = LOCAL_LENDER_WALLETS

    if check_only:
        return {
            "ok": len(issues) == 0,
            "created_from_example": False,
            "updated_keys": [],
            "missing_or_invalid": issues,
        }

    if updates:
        seen = set()
        out_lines: List[str] = []
        for line in lines:
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                key = stripped.split("=", 1)[0].strip()
                if key in updates:
                    out_lines.append(f"{key}={updates[key]}")
                    seen.add(key)
                    continue
            out_lines.append(line)
        for key, value in updates.items():
            if key not in seen:
                out_lines.append(f"{key}={value}")
        env_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")

    return {
        "ok": True,
        "created_from_example": created_from_example,
        "updated_keys": sorted(updates.keys()),
        "missing_or_invalid": [],
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Ensure local .env has valid AUTH_TOKEN_SECRET, DOCUMENT_AES_KEY_HEX, and local role wallets."
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Validate .env without modifying it (exit 1 if missing/invalid keys).",
    )
    args = parser.parse_args()

    result = ensure_local_env(check_only=args.check_only)
    if args.check_only:
        if result["ok"]:
            print("[ENV] Local .env auth/AES configuration is ready.")
            return 0
        print(
            "[ENV] Missing or invalid keys in .env: "
            + ", ".join(result["missing_or_invalid"]),
            file=sys.stderr,
        )
        return 1

    if result["created_from_example"]:
        print("[ENV] Created .env from .env.example.")
    updated = result["updated_keys"]
    if updated:
        print("[ENV] Auto-configured missing/placeholder keys in .env: " + ", ".join(updated))
    else:
        print("[ENV] Local .env auth/AES configuration is ready.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
