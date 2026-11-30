"""Regression tests for M2/M3 polish: Sepolia source verification, H03 Pinata tool,
/analytics JS budget & 4-route live health, zero local Windows paths, and Excel doc pointers.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from scripts.pin_h03_samples import pin_static_samples, verify_static_samples_integrity
from src.ipfs import IPFSClient, IPFSConfig, compute_cid_v1, sha256_bytes

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_zero_windows_local_paths_across_tracked_repo() -> None:
    files = subprocess.check_output(
        ["git", "ls-files"], cwd=str(PROJECT_ROOT), text=True
    ).splitlines()
    text_exts = {
        ".md",
        ".json",
        ".txt",
        ".py",
        ".js",
        ".ts",
        ".tsx",
        ".yml",
        ".yaml",
        ".bat",
        ".sh",
        ".csv",
        ".html",
        ".css",
    }
    pattern = re.compile(r"[A-Za-z]:[/\\]+Users[/\\]+", re.IGNORECASE)
    hits: list[str] = []
    for rel in files:
        path = PROJECT_ROOT / rel
        if path.suffix.lower() not in text_exts or not path.is_file():
            continue
        for idx, line in enumerate(
            path.read_text(encoding="utf-8", errors="ignore").splitlines(), start=1
        ):
            if pattern.search(line):
                hits.append(f"{rel}:{idx}")
    assert hits == [], f"Found machine-local Windows paths in tracked files: {hits}"


def test_zero_broken_markdown_links_across_repo() -> None:
    link_re = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
    md_files = sorted(
        p
        for p in PROJECT_ROOT.rglob("*.md")
        if "node_modules" not in p.parts
        and ".venv" not in p.parts
        and ".next" not in p.parts
        and "out" not in p.parts
    )
    assert len(md_files) >= 70
    broken: list[str] = []
    for md in md_files:
        text = md.read_text(encoding="utf-8", errors="ignore")
        # strip fenced code blocks
        cleaned = re.sub(r"```[\s\S]*?```", "", text)
        for match in link_re.finditer(cleaned):
            raw_target = match.group(1).strip().split()[0].strip("<>")
            if (
                not raw_target
                or raw_target.startswith(("http://", "https://", "mailto:", "#", "file://"))
            ):
                continue
            target_path = raw_target.split("#", 1)[0].split("?", 1)[0]
            if not target_path:
                continue
            resolved = (md.parent / target_path).resolve()
            if not resolved.exists():
                broken.append(f"{md.relative_to(PROJECT_ROOT)} -> {raw_target}")
    assert broken == [], f"Broken Markdown links found: {broken}"


def test_excel_draft_doc_pointers_exist() -> None:
    spec_stub = PROJECT_ROOT / "docs" / "smart_contract_spec.md"
    wire_stub = PROJECT_ROOT / "docs" / "ui_wireframes.md"
    docs_readme = PROJECT_ROOT / "docs" / "README.md"
    assert spec_stub.is_file()
    assert wire_stub.is_file()
    assert "Hieu/smart_contract_spec.md" in spec_stub.read_text(encoding="utf-8")
    assert "Lam/ui_wireframes.md" in wire_stub.read_text(encoding="utf-8")
    readme_text = docs_readme.read_text(encoding="utf-8")
    for expected in ("HI01", "L01", "L02", "L03", "L04", "L05", "Q05"):
        assert expected in readme_text


def test_h03_static_samples_integrity_matches_manifest() -> None:
    checked = verify_static_samples_integrity()
    assert len(checked) == 4
    assert all(item["integrity_ok"] for item in checked)


def test_pin_h03_samples_preserves_deterministic_cids_with_mock_pinata_and_kubo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    samples_src = PROJECT_ROOT / "ipfs_storage" / "samples"
    samples_dst = tmp_path / "ipfs_storage" / "samples"
    shutil.copytree(samples_src, samples_dst)
    report_dst = tmp_path / "reports" / "Hung" / "h03_ipfs_verification.json"
    report_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PROJECT_ROOT / "reports" / "Hung" / "h03_ipfs_verification.json", report_dst)
    manifest_dst = samples_dst / "sample_cids_manifest.json"
    original_manifest = json.loads(manifest_dst.read_text(encoding="utf-8"))
    original_cids = {d["document_type"]: d["ipfs_cid"] for d in original_manifest["documents"]}

    # 1. Mock Pinata upload (returns valid CIDv1 without altering deterministic ipfs_cid)
    pinata_session = MagicMock()

    def fake_pinata_post(url: str, **kwargs):
        file_bytes = kwargs["files"]["file"][1]
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        resp.json.return_value = {"IpfsHash": compute_cid_v1(file_bytes)}
        return resp

    pinata_session.post.side_effect = fake_pinata_post
    pinata_cfg = IPFSConfig(
        provider="pinata",
        pinata_jwt="mock-test-jwt",
        local_store_dir=tmp_path / "local_repo",
        enable_local_fallback=False,
    )
    pinata_client = IPFSClient(config=pinata_cfg, session=pinata_session)
    summary = pin_static_samples(
        provider="pinata",
        manifest_path=manifest_dst,
        h03_report_path=report_dst,
        client=pinata_client,
        project_root=tmp_path,
        write_updates=True,
    )
    assert summary["total_pinned"] == 4
    assert summary["provider_used"] == "pinata"

    updated_manifest = json.loads(manifest_dst.read_text(encoding="utf-8"))
    assert updated_manifest["verification_status"] == "LIVE_PINATA_AND_KUBO_VERIFIED"
    for doc in updated_manifest["documents"]:
        assert doc["ipfs_cid"] == original_cids[doc["document_type"]]
        assert doc["provider_used"] == "pinata"
        assert doc["pinata_cid"] == original_cids[doc["document_type"]]
        assert doc["pinata_gateway_url"].endswith(original_cids[doc["document_type"]])

    # 2. Missing Pinata credentials fails cleanly without mutating manifest
    monkeypatch.delenv("PINATA_JWT", raising=False)
    monkeypatch.delenv("PINATA_API_KEY", raising=False)
    monkeypatch.delenv("PINATA_SECRET_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="PINATA_JWT"):
        pin_static_samples(
            provider="pinata",
            manifest_path=manifest_dst,
            h03_report_path=report_dst,
            client=None,
            project_root=tmp_path,
            write_updates=True,
        )


def test_sepolia_source_verification_proof_valid() -> None:
    report_path = PROJECT_ROOT / "reports" / "Quan" / "sepolia_source_verification.json"
    manifest_path = PROJECT_ROOT / "deployments" / "sepolia.json"
    assert report_path.is_file(), "Expected Sepolia source verification report"
    report = json.loads(report_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert report["chainId"] == 11155111
    expected_contracts = {
        "MyUSDT",
        "CollateralNFT",
        "CollateralReceiptNFT",
        "DebtToken",
        "LendingPositionNFT",
        "LendingPool",
        "PriceOracle",
    }
    assert set(report["contracts"].keys()) == expected_contracts
    summary = report["summary"]
    sourcify_ok = summary.get("sourcify", {}).get("verified", 0) == 7
    blockscout_ok = summary.get("blockscout", {}).get("verified", 0) == 7
    etherscan_ok = summary.get("etherscan", {}).get("verified", 0) == 7
    assert sourcify_ok or blockscout_ok or etherscan_ok, f"Incomplete Sepolia verification: {summary}"
    assert "sourceVerification" in manifest


def test_post_l06_frontend_perf_followup_valid() -> None:
    perf_path = PROJECT_ROOT / "reports" / "Lam" / "l06_frontend_perf_followup.json"
    assert perf_path.is_file(), "Expected post-L06 4-route Chrome perf report"
    data = json.loads(perf_path.read_text(encoding="utf-8"))
    summary = data["summary"]
    assert summary["routes_checked"] == 4
    assert summary["total_broken_requests"] == 0
    assert summary["total_console_errors"] == 0
    assert summary["any_horizontal_overflow"] is False
    assert summary["all_routes_initial_js_under_900_kib"] is True
    assert data["static_initial_js_budget"]["/analytics/"]["initial_js_parsed_kib"] < 900.0
