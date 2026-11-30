"""Unit tests for `scripts/ensure_local_env.py` and startup script hooks."""

from __future__ import annotations

import shutil
from pathlib import Path

from scripts.ensure_local_env import (
    LOCAL_ADMIN_WALLETS,
    LOCAL_LENDER_WALLETS,
    _parse_env_map,
    ensure_local_env,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_ensure_local_env_creates_from_example_and_generates_valid_secrets(
    tmp_path: Path,
) -> None:
    example = tmp_path / ".env.example"
    shutil.copy2(PROJECT_ROOT / ".env.example", example)
    env_file = tmp_path / ".env"

    check_before = ensure_local_env(
        env_path=env_file, example_path=example, check_only=True
    )
    assert check_before["ok"] is False

    res = ensure_local_env(env_path=env_file, example_path=example, check_only=False)
    assert res["ok"] is True
    assert res["created_from_example"] is True
    assert "AUTH_TOKEN_SECRET" in res["updated_keys"]
    assert "DOCUMENT_AES_KEY_HEX" in res["updated_keys"]

    parsed = _parse_env_map(env_file.read_text(encoding="utf-8").splitlines())
    assert len(parsed["AUTH_TOKEN_SECRET"].encode("utf-8")) >= 32
    assert len(parsed["DOCUMENT_AES_KEY_HEX"]) == 64
    assert not parsed["DOCUMENT_AES_KEY_HEX"].lower().startswith("0123456789abcdef")
    assert parsed["ADMIN_WALLETS"] == LOCAL_ADMIN_WALLETS
    assert parsed["LENDER_WALLETS"] == LOCAL_LENDER_WALLETS

    # Re-running is idempotent and does NOT rotate existing valid secrets
    second = ensure_local_env(env_path=env_file, example_path=example, check_only=False)
    assert second["ok"] is True
    assert second["updated_keys"] == []
    parsed_after = _parse_env_map(env_file.read_text(encoding="utf-8").splitlines())
    assert parsed_after["AUTH_TOKEN_SECRET"] == parsed["AUTH_TOKEN_SECRET"]
    assert parsed_after["DOCUMENT_AES_KEY_HEX"] == parsed["DOCUMENT_AES_KEY_HEX"]


def test_ensure_local_env_repairs_legacy_q01_env_without_clobbering_other_keys(
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "ACTIVE_NETWORK=local",
                "AUTH_SESSION_SECRET=short_legacy_secret_28bytes!",
                "DOCUMENT_AES_KEY_HEX=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
                "SEPOLIA_RPC_URL=https://custom-sepolia.example/v2/key",
                "PINATA_JWT=keep_my_pinata_jwt",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    res = ensure_local_env(
        env_path=env_file, example_path=tmp_path / ".env.example", check_only=False
    )
    assert res["ok"] is True
    assert set(res["updated_keys"]) == {
        "ADMIN_WALLETS",
        "AUTH_DOMAIN",
        "AUTH_TOKEN_SECRET",
        "DOCUMENT_AES_KEY_HEX",
        "LENDER_WALLETS",
    }

    parsed = _parse_env_map(env_file.read_text(encoding="utf-8").splitlines())
    assert len(parsed["AUTH_TOKEN_SECRET"].encode("utf-8")) >= 32
    assert len(parsed["DOCUMENT_AES_KEY_HEX"]) == 64
    assert not parsed["DOCUMENT_AES_KEY_HEX"].lower().startswith("0123456789abcdef")
    assert parsed["SEPOLIA_RPC_URL"] == "https://custom-sepolia.example/v2/key"
    assert parsed["PINATA_JWT"] == "keep_my_pinata_jwt"
    assert parsed["ADMIN_WALLETS"] == LOCAL_ADMIN_WALLETS
    assert parsed["LENDER_WALLETS"] == LOCAL_LENDER_WALLETS


def test_ensure_local_env_does_not_inject_hardhat_wallets_on_sepolia_mode(
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "ACTIVE_NETWORK=sepolia\nADMIN_WALLETS=\nLENDER_WALLETS=\n",
        encoding="utf-8",
    )
    res = ensure_local_env(
        env_path=env_file, example_path=tmp_path / ".env.example", check_only=False
    )
    assert res["ok"] is True
    assert "ADMIN_WALLETS" not in res["updated_keys"]
    assert "LENDER_WALLETS" not in res["updated_keys"]
    parsed = _parse_env_map(env_file.read_text(encoding="utf-8").splitlines())
    assert parsed["ADMIN_WALLETS"] == ""
    assert parsed["LENDER_WALLETS"] == ""


def test_start_all_scripts_invoke_ensure_local_env() -> None:
    bat = (PROJECT_ROOT / "scripts" / "start_all.bat").read_text(encoding="utf-8")
    sh = (PROJECT_ROOT / "scripts" / "start_all.sh").read_text(encoding="utf-8")
    assert "ensure_local_env.py" in bat
    assert "ensure_local_env.py" in sh
