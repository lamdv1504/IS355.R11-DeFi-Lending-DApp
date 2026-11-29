"""H04 Automated Verification Suite: Gas Benchmark, IPFS Latency, Charts & Report Completeness.

Verifies:
1. Local-only guard on `benchmark_local_gas()` (refuses Sepolia / non-31337 chain IDs).
2. Real `time.perf_counter()` IPFS pipeline benchmark (`PDF -> SHA-256 -> AES-256-GCM -> Upload/Retrieve`).
3. Read-only Sepolia receipt manifest loader (`deployments/sepolia.json`, zero mutations).
4. End-to-end `run_h04_benchmark()` on an isolated ephemeral Hardhat local node + PNG chart generation.
5. Presence & structural completeness of H04 deliverables (`reports/financial_inclusion_and_benchmark.md`,
   `reports/Hung/h04_benchmark_results.json`, PNG charts, captions, references, and Unbanked limitations).
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Iterator

import pytest
from PIL import Image
from web3 import HTTPProvider, Web3

from scripts.benchmark_h04 import (
    benchmark_ipfs_performance,
    benchmark_local_gas,
    benchmark_sepolia_receipts,
    run_h04_benchmark,
)
from scripts.deploy_utils import CHAIN_LOCAL, CHAIN_SEPOLIA, CONTRACT_NAMES, PROJECT_ROOT

MANDATORY_GAS_OPERATIONS = (
    "depositLender",
    "depositCollateral (NFT)",
    "depositCollateral (ERC-20)",
    "borrow",
    "repay",
    "withdrawLender",
    "transferPositionNFT",
    "liquidate (NFT)",
    "liquidate (ERC-20)",
)


def _free_tcp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _hardhat_node_cmd(port: int) -> list[str]:
    node_exe = shutil.which("node")
    hardhat_cli = PROJECT_ROOT / "node_modules" / "hardhat" / "internal" / "cli" / "cli.js"
    if node_exe and hardhat_cli.exists():
        return [
            node_exe,
            str(hardhat_cli),
            "node",
            "--hostname",
            "127.0.0.1",
            "--port",
            str(port),
        ]
    npx_exe = shutil.which("npx.cmd" if os.name == "nt" else "npx") or "npx"
    return [npx_exe, "hardhat", "node", "--hostname", "127.0.0.1", "--port", str(port)]


@pytest.fixture(scope="module")
def hardhat_w3() -> Iterator[Web3]:
    port = _free_tcp_port()
    rpc_url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        _hardhat_node_cmd(port),
        cwd=str(PROJECT_ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    w3 = Web3(HTTPProvider(rpc_url, request_kwargs={"timeout": 5}))

    deadline = time.monotonic() + 30.0
    ready = False
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            err_text = (proc.stderr.read() or b"").decode("utf-8", errors="replace") if proc.stderr else ""
            pytest.fail(f"Ephemeral Hardhat node exited early (code={proc.returncode}): {err_text}")
        try:
            if w3.is_connected() and int(w3.eth.chain_id) == CHAIN_LOCAL:
                ready = True
                break
        except Exception:
            pass
        time.sleep(0.25)

    if not ready:
        proc.terminate()
        pytest.fail(f"Ephemeral Hardhat node failed to listen on {rpc_url} within 30s.")

    try:
        yield w3
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)


def test_benchmark_local_gas_refuses_non_local_chain_id() -> None:
    fake_sepolia_w3 = SimpleNamespace(eth=SimpleNamespace(chain_id=CHAIN_SEPOLIA))
    with pytest.raises(PermissionError, match="11155111"):
        benchmark_local_gas(fake_sepolia_w3)  # type: ignore[arg-type]


def test_sepolia_receipt_loader_reads_all_7_contracts_and_4_smoke_ops_offline() -> None:
    sep = benchmark_sepolia_receipts(verify_live_rpc=False)
    assert sep["environment"] == "SEPOLIA_TESTNET_11155111"
    assert sep["available"] is True
    assert sep["chain_id"] == CHAIN_SEPOLIA
    assert [row["contract"] for row in sep["deployments"]] == list(CONTRACT_NAMES)
    assert [row["operation"] for row in sep["core_smoke_operations"]] == [
        "depositLender",
        "depositCollateral",
        "borrow",
        "repay",
    ]
    assert all(row["manifest_status"] == 1 for row in sep["core_smoke_operations"])


def test_ipfs_pipeline_benchmark_measures_all_stages_with_perf_counter() -> None:
    ipfs_res = benchmark_ipfs_performance(w3=None, iterations=2, include_http_api=False)
    assert ipfs_res["timer"] == "time.perf_counter()"
    assert ipfs_res["iterations_per_stage"] == 2
    stages = ipfs_res["stages"]
    for key in (
        "pdf_generation_reportlab",
        "sha256_hashing",
        "aes_256_gcm_encrypt",
        "ipfs_upload_encrypted_pdf_only",
        "end_to_end_pdf_sha256_encrypt_upload",
        "ipfs_upload_credit_report_encrypted",
        "ipfs_upload_audit_logs_public",
        "gateway_retrieve_decrypt_verify_pdf",
        "gateway_retrieve_decrypt_verify_credit_report",
        "gateway_retrieve_verify_audit_logs_public",
    ):
        assert key in stages
        assert stages[key]["avg_ms"] >= 0.0
        assert stages[key]["p95_ms"] >= stages[key]["min_ms"]


def test_full_h04_benchmark_on_isolated_hardhat_node_and_chart_generation(
    hardhat_w3: Web3,
    tmp_path: Path,
) -> None:
    charts_dir = tmp_path / "charts"
    results = run_h04_benchmark(
        hardhat_w3,
        iterations=2,
        verify_sepolia_rpc=False,
        include_http_api=True,
        charts_dir=charts_dir,
    )

    local = results["local_gas_benchmark"]
    assert local["chain_id"] == CHAIN_LOCAL
    assert len(local["deployments"]) == len(CONTRACT_NAMES)
    assert local["total_deployment_gas"] > 0

    op_names = [row["operation"] for row in local["core_operations"]]
    for expected in MANDATORY_GAS_OPERATIONS:
        assert expected in op_names, f"Missing mandatory Gas benchmark operation: {expected}"
    for row in local["core_operations"]:
        assert row["status"] == 1
        assert row["gas_used"] > 21_000
        assert "1_gwei_eth" in row["reference_fees_eth"]

    http_bench = results["ipfs_performance_benchmark"]["fastapi_ui_http_path"]
    assert http_bench["enabled"] is True
    assert http_bench["retrieve_pdf_owner_http_200"]["avg_ms"] > 0
    assert http_bench["retrieve_pdf_unauthorized_lender_http_403"]["avg_ms"] > 0
    assert http_bench["retrieve_audit_logs_public_http_200"]["avg_ms"] > 0

    # Verify both PNG charts were rendered cleanly
    gas_png = charts_dir / "h04_gas_benchmark.png"
    ipfs_png = charts_dir / "h04_ipfs_latency_benchmark.png"
    for png in (gas_png, ipfs_png):
        assert png.exists() and png.stat().st_size > 10_000
        with Image.open(png) as img:
            assert img.format == "PNG"
            assert img.size[0] >= 1000 and img.size[1] >= 600


def test_h04_checked_in_report_json_and_charts_are_complete() -> None:
    report_md = PROJECT_ROOT / "reports" / "financial_inclusion_and_benchmark.md"
    result_json = PROJECT_ROOT / "reports" / "Hung" / "h04_benchmark_results.json"
    gas_png = PROJECT_ROOT / "reports" / "Hung" / "charts" / "h04_gas_benchmark.png"
    ipfs_png = PROJECT_ROOT / "reports" / "Hung" / "charts" / "h04_ipfs_latency_benchmark.png"

    assert report_md.exists(), "Missing mandatory report reports/financial_inclusion_and_benchmark.md"
    assert result_json.exists(), "Missing benchmark JSON reports/Hung/h04_benchmark_results.json"
    assert gas_png.exists() and gas_png.stat().st_size > 10_000
    assert ipfs_png.exists() and ipfs_png.stat().st_size > 10_000

    data = json.loads(result_json.read_text(encoding="utf-8"))
    assert data["task"] == "H04"
    assert data["sepolia_receipt_benchmark"]["all_7_deploy_receipts_verified_live"] is True
    assert data["sepolia_receipt_benchmark"]["all_4_smoke_receipts_verified_live"] is True

    text_lower = report_md.read_text(encoding="utf-8").lower()
    for required_marker in (
        "depositlender",
        "depositcollateral",
        "borrow",
        "repay",
        "liquidate",
        "withdrawlender",
        "transferpositionnft",
        "unbanked",
        "bảng 1:",
        "hình 1:",
        "hình 2:",
        "tài liệu tham khảo",
        "sepolia",
    ):
        assert required_marker in text_lower, (
            f"Report missing required section/term: {required_marker}"
        )
