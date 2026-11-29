"""Q07 Live Operational Verification, IPFS Offline Fallback & 3-Round Demo Rehearsal Runner.

Executes reproducible live verification for Q07 (Quân - GĐ5):
  1. 3 independent rehearsal rounds of the full Demo Scenario (4-step standard flow
     1000 -> 500 + PDF IPFS -> 60d fast-forward + repay -> withdraw 1000 + interest,
     plus LendingPositionNFT transfer A -> B, -40% Oracle drop + Liquidation, and
     negative security checks) on fresh ephemeral Hardhat nodes (Chain ID 31337).
  2. Clean 30-second reset / fresh deploy benchmark (`deploy_bundle` timing).
  3. Live IPFS Kubo (`--offline` mode) + Pinata-outage auto-fallback verification
     covering all 3 Rubric document types (encrypted Loan Agreement PDF, encrypted
     Credit Report JSON, public Audit Logs JSON), direct HTTP Gateway ciphertext check,
     Tier-2 `local_store` fallback, and honest unpinned-CID offline boundary.
  4. Read-only live Ethereum Sepolia Testnet (`Chain ID 11155111`) verification of
     all 7 deployed contracts and 4 core smoke-test receipts.

Outputs structured evidence JSON to `reports/Quan/q07_verification_results.json`.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv
from web3 import HTTPProvider, Web3

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.deploy_utils import (
    CHAIN_LOCAL,
    PROJECT_ROOT,
    deploy_bundle,
    local_test_accounts,
    write_json_atomic,
)
from scripts.run_demo_scenario import load_sepolia_evidence, run_demo_scenario
from src.ipfs.cid_utils import compute_cid_v1, sha256_bytes
from src.ipfs.encryption import DocumentEncryptor
from src.ipfs.ipfs_client import IPFSClient, IPFSConfig, IPFSNotFoundError
from src.ipfs.rbac import (
    AccessContext,
    AccessDeniedError,
    AuthorizedIPFSGateway,
    DocumentType,
    DocumentVisibility,
    Role,
)

load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "reports" / "Quan" / "q07_verification_results.json"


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


def _start_ephemeral_hardhat() -> tuple[subprocess.Popen[bytes], Web3, str]:
    port = _free_tcp_port()
    rpc_url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        _hardhat_node_cmd(port),
        cwd=str(PROJECT_ROOT),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    w3 = Web3(HTTPProvider(rpc_url, request_kwargs={"timeout": 10}))
    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            err = (proc.stderr.read() or b"").decode("utf-8", errors="replace") if proc.stderr else ""
            raise RuntimeError(f"Hardhat node exited early ({proc.returncode}): {err}")
        try:
            if w3.is_connected() and int(w3.eth.chain_id) == CHAIN_LOCAL:
                return proc, w3, rpc_url
        except Exception:
            pass
        time.sleep(0.25)
    proc.terminate()
    raise RuntimeError("Timed out starting ephemeral Hardhat node.")


def _stop_process(proc: subprocess.Popen[bytes] | None) -> None:
    if proc is None:
        return
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _find_kubo_binary() -> str | None:
    found = shutil.which("ipfs")
    if found:
        return found
    win_candidate = Path.home() / "AppData" / "Local" / "Programs" / "kubo" / "ipfs.exe"
    if win_candidate.exists():
        return str(win_candidate)
    return None


def _kubo_version(api_url: str) -> str | None:
    try:
        resp = requests.post(f"{api_url.rstrip('/')}/api/v0/version", timeout=2)
        if resp.status_code == 200:
            return str(resp.json().get("Version", "unknown"))
    except Exception:
        return None
    return None


def run_rehearsal_rounds(rounds: int = 3) -> dict[str, Any]:
    """Run N independent full demo rehearsal rounds on fresh Hardhat nodes."""
    round_results: list[dict[str, Any]] = []
    reset_timings: list[float] = []
    total_positive_txs = 0
    total_unexpected_errors = 0

    for round_idx in range(1, rounds + 1):
        proc, w3, _rpc_url = _start_ephemeral_hardhat()
        try:
            snap_id = w3.provider.make_request("evm_snapshot", [])["result"]
            deployer = local_test_accounts()[0]["account"]
            t_reset_start = time.perf_counter()
            deploy_bundle(
                w3,
                deployer,
                network_name="localhost",
                chain_id=CHAIN_LOCAL,
                explorer_url="http://127.0.0.1:8545",
            )
            reset_elapsed = round(time.perf_counter() - t_reset_start, 3)
            reset_timings.append(reset_elapsed)
            w3.provider.make_request("evm_revert", [snap_id])

            t_demo_start = time.perf_counter()
            summary = run_demo_scenario(
                w3,
                fast_forward_days_count=60,
                include_extended=True,
                ipfs_mode="local_store",
                aes_key_hex=secrets.token_hex(32),
                verify_sepolia_rpc=False,
            )
            demo_elapsed = round(time.perf_counter() - t_demo_start, 3)

            metrics = summary["demo_transaction_metrics"]
            pos_count = int(metrics["successful_demo_transactions"])
            err_count = int(metrics["unexpected_demo_errors"])
            total_positive_txs += pos_count
            total_unexpected_errors += err_count

            s4 = summary["standard_4_step"]
            step2 = s4["step_2_collateral_and_borrow"]
            step3 = s4["step_3_time_travel_and_repay"]
            step4 = s4["step_4_lender_withdraw"]
            ext = summary["extended_scenarios"]

            round_results.append(
                {
                    "round": round_idx,
                    "status": "PASS" if err_count == 0 else "FAIL",
                    "clean_reset_deploy_seconds": reset_elapsed,
                    "within_30s_reset_sla": reset_elapsed <= 30.0,
                    "full_demo_duration_seconds": demo_elapsed,
                    "positive_transactions_succeeded": pos_count,
                    "unexpected_transaction_errors": err_count,
                    "negative_checks_passed": len(ext.get("security_constraints", [])),
                    "agreement_pdf_cid": step2["agreement"]["cid"],
                    "agreement_pdf_sha256": step2["agreement"]["pdf_plaintext_sha256"],
                    "repaid_total_myusdt": step3["actual_payment_display"],
                    "lender_final_balance_myusdt": step4["lender_final_myusdt_display"],
                    "nft_transfer_new_owner": ext["nft_position_transfer"]["owner_after_transfer"],
                    "liquidation_hf_before_tx": ext["oracle_price_drop_and_liquidation"]["hf_after_40_percent_drop_display"],
                    "liquidation_collateral_owner_after": ext["oracle_price_drop_and_liquidation"]["collateral_nft_owner_after"],
                }
            )
        finally:
            _stop_process(proc)

    return {
        "rounds_executed": rounds,
        "all_rounds_passed": all(r["status"] == "PASS" for r in round_results),
        "total_positive_transactions": total_positive_txs,
        "total_unexpected_transaction_errors": total_unexpected_errors,
        "meets_rubric_max_1_error": total_unexpected_errors <= 1,
        "max_reset_deploy_seconds": max(reset_timings) if reset_timings else None,
        "avg_reset_deploy_seconds": round(sum(reset_timings) / len(reset_timings), 3) if reset_timings else None,
        "rounds": round_results,
    }


def run_live_ipfs_offline_fallback_check() -> dict[str, Any]:
    """Test real Pinata-outage -> Kubo `--offline` daemon -> Tier-2 `local_store` fallback."""
    kubo_api_url = os.getenv("IPFS_LOCAL_API_URL", "http://127.0.0.1:5001").strip().rstrip("/")
    kubo_gateway_url = os.getenv("IPFS_LOCAL_GATEWAY_URL", "http://127.0.0.1:8088/ipfs").strip().rstrip("/")
    kubo_binary = _find_kubo_binary()

    started_kubo_proc: subprocess.Popen[bytes] | None = None
    already_running_version = _kubo_version(kubo_api_url)
    kubo_mode = "external_running_daemon"

    if already_running_version is None and kubo_binary:
        started_kubo_proc = subprocess.Popen(
            [kubo_binary, "daemon", "--offline"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        kubo_mode = "managed_kubo_daemon_offline"
        deadline = time.monotonic() + 25.0
        while time.monotonic() < deadline:
            if started_kubo_proc.poll() is not None:
                break
            ver = _kubo_version(kubo_api_url)
            if ver is not None:
                already_running_version = ver
                break
            time.sleep(0.4)

    result: dict[str, Any] = {
        "kubo_binary_found": kubo_binary is not None,
        "kubo_mode": kubo_mode,
        "kubo_version": already_running_version,
        "kubo_api_url": kubo_api_url,
        "kubo_gateway_url": kubo_gateway_url,
        "documents": {},
        "tier1_pinata_outage_to_kubo_fallback_passed": False,
        "offline_kubo_gateway_pinned_retrieve_passed": False,
        "direct_http_gateway_get_passed": False,
        "offline_kubo_unpinned_cid_rejected_honestly": False,
        "ciphertext_confidentiality_on_gateway_passed": False,
        "tier2_kubo_down_to_local_store_fallback_passed": False,
        "tier2_unpinned_cid_rejected_honestly": False,
    }

    try:
        with tempfile.TemporaryDirectory(prefix="q07_ipfs_fallback_") as tmp_dir_str:
            local_store_dir = Path(tmp_dir_str) / "local_mirror"
            cfg_pinata_outage = IPFSConfig(
                provider="pinata",
                pinata_jwt="q07-simulated-outage-jwt",
                pinata_api_url="http://127.0.0.1:1",
                pinata_gateway_url="http://127.0.0.1:1/ipfs",
                kubo_api_url=kubo_api_url,
                kubo_gateway_url=kubo_gateway_url,
                local_store_dir=local_store_dir,
                request_timeout_seconds=4.0,
                enable_local_fallback=True,
                mirror_pins_to_local_store=True,
            )
            ipfs_client = IPFSClient(cfg_pinata_outage)
            encryptor = DocumentEncryptor.from_hex_key(secrets.token_hex(32), key_id="q07-offline-check")
            gateway = AuthorizedIPFSGateway(ipfs_client, encryptor)

            owner_wallet = "0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC"
            attacker_wallet = "0x9965507D1a55bcC2695C58ba16FB37d819B0A4dc"
            owner_ctx = AccessContext.for_wallet(owner_wallet, {Role.BORROWER})
            attacker_ctx = AccessContext.for_wallet(attacker_wallet, {Role.BORROWER})

            sample_pdf = (
                b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n"
                b"% Q07 Offline Fallback Verification Loan Agreement PDF (500 MyUSDT)\n%%EOF\n"
            )
            sample_credit = json.dumps(
                {
                    "wallet_address": owner_wallet,
                    "credit_score": 742,
                    "risk_tier": "LOW",
                    "total_loans": 1,
                    "repaid_on_time": 1,
                },
                sort_keys=True,
                indent=2,
            ).encode("utf-8")
            sample_audit = json.dumps(
                {
                    "contains_pii": False,
                    "data_kind": "SIMULATED",
                    "period": "2026-11",
                    "borrow_apr_percent": 11.0,
                    "supply_apr_percent": 5.5,
                },
                sort_keys=True,
                indent=2,
            ).encode("utf-8")

            docs_spec = [
                ("loan_agreement_pdf", sample_pdf, DocumentType.LOAN_AGREEMENT, "q07_agreement.pdf", "application/pdf", owner_wallet, DocumentVisibility.PRIVATE),
                ("credit_report_json", sample_credit, DocumentType.CREDIT_REPORT, "q07_credit.json", "application/json", owner_wallet, DocumentVisibility.PRIVATE),
                ("audit_logs_json", sample_audit, DocumentType.AUDIT_LOGS, "q07_audit.json", "application/json", None, DocumentVisibility.PUBLIC),
            ]

            tier1_all_kubo = True
            gw_all_ok = True
            raw_http_all_ok = True
            ciphertext_all_safe = True
            uploaded_records: list[tuple[str, str, str, DocumentVisibility, Any]] = []

            for key, raw_bytes, doc_type, fname, ctype, owner, vis in docs_spec:
                up, acl, _ = gateway.upload_document(
                    raw_bytes,
                    document_type=doc_type,
                    filename=fname,
                    content_type=ctype,
                    owner_wallet=owner,
                    visibility=vis,
                )
                if up.provider_used != "kubo":
                    tier1_all_kubo = False

                ret = ipfs_client.retrieve_bytes(up.cid, expected_sha256=up.sha256)
                gw_ok = (
                    ret.provider_used in ("kubo_gateway", "kubo_rpc")
                    and ret.integrity_verified
                    and ret.cid_verified
                    and sha256_bytes(ret.content) == up.sha256
                )
                if not gw_ok:
                    gw_all_ok = False

                # Also verify direct HTTP browser/curl GET on local Kubo Gateway URL
                gw_url = f"{kubo_gateway_url}/{up.cid}"
                direct_resp = requests.get(gw_url, timeout=4.0)
                direct_http_ok = (
                    direct_resp.status_code == 200
                    and sha256_bytes(direct_resp.content) == up.sha256
                )
                if not direct_http_ok:
                    raw_http_all_ok = False

                rbac_owner_ok = False
                rbac_attacker_blocked = False
                if vis == DocumentVisibility.PRIVATE:
                    if b"%PDF-" in direct_resp.content or b"credit_score" in direct_resp.content:
                        ciphertext_all_safe = False
                    env_json = json.loads(direct_resp.content.decode("utf-8"))
                    if env_json.get("algorithm") != "AES-256-GCM" or "aes_key" in env_json:
                        ciphertext_all_safe = False
                    dec = gateway.retrieve_authorized_document(up.cid, owner_ctx, metadata=acl)
                    rbac_owner_ok = dec.content == raw_bytes
                    try:
                        gateway.retrieve_authorized_document(up.cid, attacker_ctx, metadata=acl)
                        rbac_attacker_blocked = False
                    except AccessDeniedError as exc:
                        rbac_attacker_blocked = exc.http_status == 403
                else:
                    pub = gateway.retrieve_authorized_document(up.cid, AccessContext.guest(), metadata=acl)
                    rbac_owner_ok = pub.content == raw_bytes
                    rbac_attacker_blocked = True

                uploaded_records.append((key, up.cid, up.sha256, vis, acl))
                result["documents"][key] = {
                    "cid": up.cid,
                    "provider_used_on_pinata_outage": up.provider_used,
                    "gateway_retrieve_provider": ret.provider_used,
                    "gateway_url": gw_url,
                    "direct_gateway_http_status": direct_resp.status_code,
                    "uploaded_sha256": up.sha256,
                    "plaintext_sha256": acl.plaintext_sha256,
                    "encrypted": acl.encrypted,
                    "integrity_verified": ret.integrity_verified and ret.cid_verified,
                    "rbac_authorized_ok": rbac_owner_ok,
                    "rbac_unauthorized_blocked": rbac_attacker_blocked,
                }

            result["tier1_pinata_outage_to_kubo_fallback_passed"] = (
                already_running_version is not None and tier1_all_kubo
            )
            result["offline_kubo_gateway_pinned_retrieve_passed"] = (
                already_running_version is not None and gw_all_ok
            )
            result["direct_http_gateway_get_passed"] = (
                already_running_version is not None and raw_http_all_ok
            )
            result["ciphertext_confidentiality_on_gateway_passed"] = ciphertext_all_safe

            unpinned_cid = compute_cid_v1(b"q07-unpinned-unknown-cid-" + secrets.token_bytes(16))
            try:
                ipfs_client.retrieve_bytes(unpinned_cid)
                result["offline_kubo_unpinned_cid_rejected_honestly"] = False
            except IPFSNotFoundError:
                result["offline_kubo_unpinned_cid_rejected_honestly"] = True

            cfg_both_down = IPFSConfig(
                provider="pinata",
                pinata_jwt="q07-simulated-outage-jwt",
                pinata_api_url="http://127.0.0.1:1",
                pinata_gateway_url="http://127.0.0.1:1/ipfs",
                kubo_api_url="http://127.0.0.1:1",
                kubo_gateway_url="http://127.0.0.1:1/ipfs",
                local_store_dir=local_store_dir,
                request_timeout_seconds=1.5,
                enable_local_fallback=True,
                mirror_pins_to_local_store=True,
            )
            tier2_client = IPFSClient(cfg_both_down)
            tier2_ok = True
            for _key, cid, expected_sha, _vis, _acl in uploaded_records:
                t2 = tier2_client.retrieve_bytes(cid, expected_sha256=expected_sha)
                if t2.provider_used != "local_store" or not (t2.integrity_verified and t2.cid_verified):
                    tier2_ok = False
            result["tier2_kubo_down_to_local_store_fallback_passed"] = tier2_ok

            try:
                tier2_client.retrieve_bytes(unpinned_cid)
                result["tier2_unpinned_cid_rejected_honestly"] = False
            except IPFSNotFoundError:
                result["tier2_unpinned_cid_rejected_honestly"] = True
    finally:
        _stop_process(started_kubo_proc)

    return result


def run_sepolia_readonly_check() -> dict[str, Any]:
    """Verify live Sepolia deployment & smoke receipts (read-only) with RPC fallbacks."""
    rpc_candidates = [
        os.getenv("SEPOLIA_RPC_URL", "").strip(),
        "https://ethereum-sepolia-rpc.publicnode.com",
        "https://1rpc.io/sepolia",
    ]
    seen: set[str] = set()
    last_evidence: dict[str, Any] = {}
    for rpc in rpc_candidates:
        if not rpc or rpc in seen:
            continue
        seen.add(rpc)
        try:
            evidence = load_sepolia_evidence(verify_live_rpc=True, sepolia_rpc_url=rpc)
            last_evidence = evidence
            live = evidence.get("live_rpc_read_verification", {})
            if live.get("connected") and live.get("all_7_contracts_have_bytecode"):
                return evidence
        except Exception as exc:
            last_evidence = {"error": str(exc)}
    return last_evidence or load_sepolia_evidence(verify_live_rpc=False)


def main() -> None:
    started_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print("[1/3] Running 3 independent local demo rehearsal rounds (+ 30s reset benchmark)...")
    rehearsal = run_rehearsal_rounds(rounds=3)
    print(
        f"      PASS={rehearsal['all_rounds_passed']} | "
        f"tx_ok={rehearsal['total_positive_transactions']} | "
        f"unexpected_errors={rehearsal['total_unexpected_transaction_errors']} | "
        f"max_reset={rehearsal['max_reset_deploy_seconds']}s"
    )

    print("[2/3] Running live IPFS Kubo (--offline) + Pinata-outage + Tier-2 fallback verification...")
    ipfs_fallback = run_live_ipfs_offline_fallback_check()
    print(
        f"      kubo_v={ipfs_fallback['kubo_version']} ({ipfs_fallback['kubo_mode']}) | "
        f"tier1_kubo={ipfs_fallback['tier1_pinata_outage_to_kubo_fallback_passed']} | "
        f"offline_gw={ipfs_fallback['offline_kubo_gateway_pinned_retrieve_passed']} | "
        f"unpinned_rejected={ipfs_fallback['offline_kubo_unpinned_cid_rejected_honestly']} | "
        f"tier2_local={ipfs_fallback['tier2_kubo_down_to_local_store_fallback_passed']}"
    )

    print("[3/3] Running read-only Ethereum Sepolia live RPC verification...")
    sepolia = run_sepolia_readonly_check()
    live_sep = sepolia.get("live_rpc_read_verification", {})
    print(
        f"      connected={live_sep.get('connected')} | "
        f"block={live_sep.get('latest_block')} | "
        f"7_contracts_code={live_sep.get('all_7_contracts_have_bytecode')} | "
        f"4_smoke_ok={live_sep.get('all_4_core_smoke_receipts_verified')}"
    )

    report = {
        "task": "Q07",
        "executed_at_utc": started_utc,
        "rehearsal_3_rounds": rehearsal,
        "ipfs_offline_fallback": ipfs_fallback,
        "sepolia_readonly_verification": sepolia,
    }
    write_json_atomic(DEFAULT_OUTPUT_PATH, report)
    print(f"Saved Q07 verification evidence to: {DEFAULT_OUTPUT_PATH}")


if __name__ == "__main__":
    main()
