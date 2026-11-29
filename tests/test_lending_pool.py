"""HI06 Comprehensive Smart Contract Integration & 4-Step Demo Test Suite (Pytest + Web3.py).

Runs 100% real EVM transactions against an isolated ephemeral Hardhat local node (Chain ID 31337)
using the compiled 7-contract MVP bundle, Web3Service (Q02), AgreementGeneratorService (Q03),
IPFS + AES-256-GCM + RBAC (H03), HI03 Vietnamese error decoding, HI04 time-travel, and HI05 Oracle.

Also verifies checked-in Sepolia testnet deployment/smoke-test evidence (read-only manifest check)
separately from local demo runs.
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
from typing import Any, Iterator

import pytest
from web3 import HTTPProvider, Web3
from web3.logs import DISCARD

from backend.config import constants
from backend.config.errors import decode_contract_error
from backend.config.settings import load_settings
from backend.services.time_travel import SECONDS_PER_DAY, fast_forward_days
from backend.services.web3_service import Web3Service
from scripts.deploy_utils import (
    CHAIN_LOCAL,
    CHAIN_SEPOLIA,
    CONTRACT_NAMES,
    PROJECT_ROOT,
    call,
    deploy_bundle,
    local_test_accounts,
    registry_network,
    transact,
    write_json_atomic,
)
from scripts.run_demo_scenario import load_sepolia_evidence, run_demo_scenario

WAD = constants.WAD


def _free_tcp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _hardhat_node_cmd(port: int) -> list[str]:
    node_exe = shutil.which("node")
    hardhat_cli = (
        PROJECT_ROOT / "node_modules" / "hardhat" / "internal" / "cli" / "cli.js"
    )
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
    """Start an isolated ephemeral Hardhat local node on a free port for real EVM tests."""
    port = _free_tcp_port()
    rpc_url = f"http://127.0.0.1:{port}"
    cmd = _hardhat_node_cmd(port)
    proc = subprocess.Popen(
        cmd,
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
            pytest.fail(f"Ephemeral Hardhat node exited prematurely (code={proc.returncode}): {err_text}")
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


def _deploy_fresh_env(w3: Web3, tmp_path: Path) -> dict[str, Any]:
    """Deploy a fresh 7-contract protocol instance for an isolated test case."""
    accounts = local_test_accounts()
    admin = accounts[0]["account"]
    manifest, contracts = deploy_bundle(
        w3,
        admin,
        network_name="localhost",
        chain_id=CHAIN_LOCAL,
        explorer_url="http://127.0.0.1:8545",
    )
    registry_path = tmp_path / "contracts.json"
    write_json_atomic(registry_path, {"local": registry_network(manifest)})
    service = Web3Service(
        network_name="local",
        w3=w3,
        app_settings=load_settings(),
        contracts_config_path=registry_path,
    )
    return {
        "w3": w3,
        "manifest": manifest,
        "contracts": contracts,
        "service": service,
        "admin": admin,
        "lender_a": accounts[1]["account"],
        "borrower_a": accounts[2]["account"],
        "lender_b": accounts[3]["account"],
        "liquidator": accounts[4]["account"],
        "borrower_b": accounts[5]["account"],
    }


def _assert_revert_code(
    contract: Any,
    sender: Any,
    fn_name: str,
    args: tuple[Any, ...],
    expected_code: str,
    expected_http: int | None = None,
) -> dict[str, Any]:
    with pytest.raises(Exception) as exc_info:
        getattr(contract.functions, fn_name)(*args).call({"from": sender.address})
    decoded = decode_contract_error(exc_info.value)
    assert decoded.code == expected_code, (
        f"Expected revert {expected_code}, got {decoded.code} ({decoded.message_vi})"
    )
    if expected_http is not None:
        assert decoded.http_status == expected_http
    return decoded.to_dict()


# =============================================================================
# 1. Sepolia Testnet Evidence & Local-Only Demo Safety Guard (Offline-Safe)
# =============================================================================


def test_sepolia_manifest_has_all_7_contracts_smoke_receipts_and_screenshots() -> None:
    evidence = load_sepolia_evidence(verify_live_rpc=False)
    assert evidence["environment"] == "SEPOLIA_TESTNET_EVIDENCE"
    assert evidence["available"] is True
    assert evidence["chain_id"] == CHAIN_SEPOLIA
    assert evidence["all_7_contracts_deployed"] is True
    assert evidence["all_4_core_smoke_txs_succeeded"] is True

    for name in CONTRACT_NAMES:
        entry = evidence["contracts"][name]
        assert Web3.is_address(entry["address"]), f"Invalid Sepolia address for {name}"
        assert str(entry["tx_hash"]).startswith("0x") and len(str(entry["tx_hash"])) == 66
        assert str(entry["explorer_url"]).startswith("https://sepolia.etherscan.io/tx/0x")

    for action in ("depositLender", "depositCollateral", "borrow", "repay"):
        tx = evidence["core_smoke_transactions"][action]
        assert tx["status"] == 1
        assert str(tx["explorer_url"]).startswith("https://sepolia.etherscan.io/tx/0x")

    assert evidence["smoke_test_verified_state"]["borrowerTotalDebtWad"] == "0"
    assert len(evidence["etherscan_screenshots"]) >= 7
    screenshots_dir = PROJECT_ROOT / "reports" / "Quan" / "screenshots"
    for filename in evidence["etherscan_screenshots"]:
        img_path = screenshots_dir / filename
        assert img_path.exists() and img_path.stat().st_size > 0


def test_run_demo_scenario_blocks_non_local_chain_id() -> None:
    fake_sepolia_w3 = SimpleNamespace(eth=SimpleNamespace(chain_id=CHAIN_SEPOLIA))
    with pytest.raises(PermissionError, match="11155111"):
        run_demo_scenario(fake_sepolia_w3)  # type: ignore[arg-type]


# =============================================================================
# 2. Full 4-Step Standard Demo + Extended 9+ Rubric Scenario (100% On-Chain)
# =============================================================================


def test_standard_4_step_demo_1000_to_500_with_ipfs_pdf_rbac_and_extended_scenarios(
    hardhat_w3: Web3,
    tmp_path: Path,
) -> None:
    report = run_demo_scenario(
        hardhat_w3,
        fast_forward_days_count=60,
        include_extended=True,
        ipfs_store_dir=tmp_path / "ipfs_local_store",
        binding_store_path=tmp_path / "agreement_bindings.json",
        ipfs_mode="local_store",
        aes_key_hex="42" * 32,
    )

    assert report["environment"] == "LOCAL_HARDHAT_DEMO"
    assert report["chain_id"] == CHAIN_LOCAL

    # Step 1: Lender A deposits 1,000 MyUSDT
    s1 = report["standard_4_step"]["step_1_lender_deposit"]
    assert s1["position_id"] == 1
    assert int(s1["pool_total_supplied_wad"]) == 1_000 * WAD
    assert int(s1["pool_available_liquidity_wad"]) == 1_000 * WAD

    # Step 2: Borrower A locks CollateralNFT #1 (1,000) & borrows 500 with Q03 PDF on IPFS
    s2 = report["standard_4_step"]["step_2_collateral_and_borrow"]
    assert s2["collateral_nft_id"] == 1
    assert s2["collateral_receipt_nft_id"] == 1
    assert int(s2["debt_token_balance_wad"]) == 500 * WAD
    assert s2["ltv_bps"] == 5_000
    assert s2["risk_status"] == "SAFE"
    assert s2["agreement"]["pre_borrow_tx_hash"] is None
    assert s2["agreement"]["bound_tx_hash"] == s2["borrow_tx_hash"]
    assert s2["agreement"]["owner_pdf_retrieve_verified"] is True
    assert s2["agreement"]["unauthorized_lender_retrieve_http_status"] == 403

    # Step 3: Fast-forward 60 days -> Borrower repays 500 + interest & unlocks NFT
    s3 = report["standard_4_step"]["step_3_time_travel_and_repay"]
    assert s3["fast_forward"]["days_elapsed"] >= 60.0
    assert int(s3["principal_paid_wad"]) == 500 * WAD
    assert int(s3["interest_paid_wad"]) > 0
    assert int(s3["remaining_debt_wad"]) == 0
    assert int(s3["debt_token_balance_after_wad"]) == 0
    assert s3["collateral_nft_owner_after"] == report["accounts"]["borrower_a"]
    assert s3["active_receipt_id_after"] == 0

    # Step 4: Lender A withdraws 1,000 principal + interest allocated by Pool rules
    s4 = report["standard_4_step"]["step_4_lender_withdraw"]
    assert int(s4["principal_withdrawn_wad"]) == 1_000 * WAD
    assert int(s4["interest_withdrawn_wad"]) > 0
    assert int(s4["interest_withdrawn_wad"]) == int(s3["interest_paid_wad"])
    assert int(s4["lender_final_myusdt_wad"]) == 1_000 * WAD + int(s4["interest_withdrawn_wad"])
    assert s4["position_active_after"] is False

    # Extended security checks, NFT Transfer & Oracle Liquidation
    ext = report["extended_scenarios"]
    assert len(ext["security_constraints"]) >= 7
    assert all(item["passed"] for item in ext["security_constraints"])
    assert ext["nft_position_transfer"]["owner_after_transfer"] == report["accounts"]["lender_b"]
    assert int(ext["nft_position_transfer"]["lender_b_withdrawn_wad"]) >= 1_000 * WAD
    assert ext["oracle_price_drop_and_liquidation"]["status_after_drop"] == "LIQUIDATABLE"
    assert (
        ext["oracle_price_drop_and_liquidation"]["collateral_nft_owner_after"]
        == report["accounts"]["liquidator"]
    )
    assert int(ext["oracle_price_drop_and_liquidation"]["borrower_debt_token_after_wad"]) == 0

    # Rubric TC2 transaction error budget: 0 unexpected errors (<= 1 allowed)
    metrics = report["demo_transaction_metrics"]
    assert metrics["total_demo_transactions"] >= 20
    assert metrics["successful_demo_transactions"] == metrics["total_demo_transactions"]
    assert metrics["unexpected_demo_errors"] == 0
    assert metrics["rubric_error_budget_passed"] is True

    # Separate Sepolia evidence attached cleanly
    assert report["sepolia_evidence"]["available"] is True
    assert report["sepolia_evidence"]["all_7_contracts_deployed"] is True


# =============================================================================
# 3. Focused Smart Contract Rubric Tests via Web3.py (TC1, TC2, TC4)
# =============================================================================


def test_ltv_70_percent_constraint_blocks_excess_and_allows_exact_70_percent(
    hardhat_w3: Web3,
    tmp_path: Path,
) -> None:
    env = _deploy_fresh_env(hardhat_w3, tmp_path)
    w3, c = env["w3"], env["contracts"]
    admin, lender_a, borrower_a = env["admin"], env["lender_a"], env["borrower_a"]
    myusdt, nft, pool = c["MyUSDT"], c["CollateralNFT"], c["LendingPool"]

    transact(w3, admin, myusdt, "faucet", lender_a.address, 1_000 * WAD)
    transact(w3, lender_a, myusdt, "approve", pool.address, 1_000 * WAD)
    transact(w3, lender_a, pool, "depositLender", 1_000 * WAD)

    transact(w3, admin, nft, "mintCollateral", borrower_a.address, 1_000 * WAD, "ipfs://ltv-nft")
    transact(w3, borrower_a, nft, "approve", pool.address, 1)
    transact(w3, borrower_a, pool, "depositCollateral", 1, True)

    # 75% LTV (750 > 700) MUST revert ExceedsMaxLTV with HTTP 400 and Vietnamese message.
    err = _assert_revert_code(
        pool,
        borrower_a,
        "borrow",
        (750 * WAD, "bafkreiltvtestcid0000000000000000000000000000000000000000000"),
        "ExceedsMaxLTV",
        expected_http=400,
    )
    assert "70%" in err["message_vi"]

    # Exact 70% LTV (700 MyUSDT) succeeds.
    transact(
        w3,
        borrower_a,
        pool,
        "borrow",
        700 * WAD,
        "bafkreiltvtestcid0000000000000000000000000000000000000000000",
    )
    assert int(call(c["DebtToken"], "balanceOf", borrower_a.address)) == 700 * WAD

    # Borrowing even 1 more wei exceeds 70% LTV and reverts.
    _assert_revert_code(
        pool,
        borrower_a,
        "borrow",
        (1, "bafkreiltvtestcid0000000000000000000000000000000000000000000"),
        "ExceedsMaxLTV",
        expected_http=400,
    )


def test_pool_withdrawal_enforces_real_balance_of_pool(
    hardhat_w3: Web3,
    tmp_path: Path,
) -> None:
    env = _deploy_fresh_env(hardhat_w3, tmp_path)
    w3, c = env["w3"], env["contracts"]
    admin, lender_a, borrower_a = env["admin"], env["lender_a"], env["borrower_a"]
    myusdt, nft, pool = c["MyUSDT"], c["CollateralNFT"], c["LendingPool"]

    transact(w3, admin, myusdt, "faucet", lender_a.address, 1_000 * WAD)
    transact(w3, lender_a, myusdt, "approve", pool.address, 1_000 * WAD)
    transact(w3, lender_a, pool, "depositLender", 1_000 * WAD)

    transact(w3, admin, nft, "mintCollateral", borrower_a.address, 1_000 * WAD, "ipfs://liq-nft")
    transact(w3, borrower_a, nft, "approve", pool.address, 1)
    transact(w3, borrower_a, pool, "depositCollateral", 1, True)
    transact(
        w3,
        borrower_a,
        pool,
        "borrow",
        500 * WAD,
        "bafkreiliqtestcid0000000000000000000000000000000000000000000",
    )

    # Real MyUSDT balance in Pool is 500; withdrawing 501 MUST revert InsufficientPoolLiquidity.
    assert int(call(myusdt, "balanceOf", pool.address)) == 500 * WAD
    assert int(call(pool, "getAvailableLiquidity")) == 500 * WAD
    _assert_revert_code(
        pool,
        lender_a,
        "withdrawLender",
        (1, 501 * WAD),
        "InsufficientPoolLiquidity",
        expected_http=409,
    )

    # Withdrawing 400 leaves 100 real Pool balance; then withdrawing 101 reverts.
    transact(w3, lender_a, pool, "withdrawLender", 1, 400 * WAD)
    assert int(call(myusdt, "balanceOf", pool.address)) == 100 * WAD
    assert int(call(pool, "getAvailableLiquidity")) == 100 * WAD
    _assert_revert_code(
        pool,
        lender_a,
        "withdrawLender",
        (1, 101 * WAD),
        "InsufficientPoolLiquidity",
        expected_http=409,
    )


def test_access_control_blocks_unauthorized_mint_burn_and_oracle_updates(
    hardhat_w3: Web3,
    tmp_path: Path,
) -> None:
    env = _deploy_fresh_env(hardhat_w3, tmp_path)
    c = env["contracts"]
    attacker = env["borrower_a"]

    _assert_revert_code(
        c["DebtToken"], attacker, "mint", (attacker.address, 100 * WAD), "UnauthorizedPool", 403
    )
    _assert_revert_code(
        c["DebtToken"], attacker, "burn", (attacker.address, 1 * WAD), "UnauthorizedPool", 403
    )
    _assert_revert_code(
        c["DebtToken"],
        attacker,
        "transfer",
        (env["lender_a"].address, 1 * WAD),
        "DebtNonTransferable",
        403,
    )
    _assert_revert_code(
        c["CollateralReceiptNFT"],
        attacker,
        "mintReceipt",
        (attacker.address, True, 1),
        "UnauthorizedPool",
        403,
    )
    _assert_revert_code(
        c["CollateralReceiptNFT"],
        attacker,
        "settleReceipt",
        (1, False),
        "UnauthorizedPool",
        403,
    )
    _assert_revert_code(
        c["LendingPositionNFT"],
        attacker,
        "mintPosition",
        (attacker.address, 100 * WAD),
        "UnauthorizedPool",
        403,
    )
    _assert_revert_code(
        c["LendingPositionNFT"], attacker, "burnPosition", (1,), "UnauthorizedPool", 403
    )
    _assert_revert_code(
        c["PriceOracle"],
        attacker,
        "setPriceMultiplierBps",
        (5_000,),
        "OwnableUnauthorizedAccount",
        403,
    )
    _assert_revert_code(
        c["PriceOracle"],
        attacker,
        "setCollateralTokenPrice",
        (WAD // 2,),
        "OwnableUnauthorizedAccount",
        403,
    )
    _assert_revert_code(
        c["PriceOracle"],
        attacker,
        "setCollateralNFTValuation",
        (1, 500 * WAD),
        "OwnableUnauthorizedAccount",
        403,
    )
    _assert_revert_code(
        c["LendingPool"],
        attacker,
        "setPriceOracle",
        (c["PriceOracle"].address,),
        "OwnableUnauthorizedAccount",
        403,
    )


def test_30_day_interest_accrual_and_non_retroactive_multi_period_rate_change(
    hardhat_w3: Web3,
    tmp_path: Path,
) -> None:
    env = _deploy_fresh_env(hardhat_w3, tmp_path)
    w3, c, service = env["w3"], env["contracts"], env["service"]
    admin, lender_a, lender_b, borrower_a = (
        env["admin"],
        env["lender_a"],
        env["lender_b"],
        env["borrower_a"],
    )
    myusdt, nft, pool = c["MyUSDT"], c["CollateralNFT"], c["LendingPool"]

    transact(w3, admin, myusdt, "faucet", lender_a.address, 1_000 * WAD)
    transact(w3, lender_a, myusdt, "approve", pool.address, 1_000 * WAD)
    transact(w3, lender_a, pool, "depositLender", 1_000 * WAD)

    transact(w3, admin, nft, "mintCollateral", borrower_a.address, 1_000 * WAD, "ipfs://rate-nft")
    transact(w3, borrower_a, nft, "approve", pool.address, 1)
    transact(w3, borrower_a, pool, "depositCollateral", 1, True)
    borrow_rcpt = transact(
        w3,
        borrower_a,
        pool,
        "borrow",
        500 * WAD,
        "bafkreiratereftestcid000000000000000000000000000000000000000",
    )
    t0 = int(w3.eth.get_block(borrow_rcpt["blockNumber"])["timestamp"])

    # Period 1: 50% utilization -> Borrow APR = 10% (1,000 BPS) for 30 days.
    snap_p1 = service.get_interest_rate_snapshot()
    assert snap_p1["utilization"]["bps"] == 5_000
    assert snap_p1["borrow_apr"]["bps"] == 1_000

    fast_forward_days(w3, 30)
    t1 = int(w3.eth.get_block("latest")["timestamp"])
    accrued_p1 = int(service.calculate_accrued_interest(borrower_a.address)["wad"])
    expected_p1 = constants.calculate_simple_interest(500 * WAD, 1_000, t1 - t0)
    assert abs(accrued_p1 - expected_p1) <= 10**6  # exact within 1e-12 MyUSDT rounding

    # Lender B adds 1,000 MyUSDT -> utilization drops 50% -> 25%, Borrow APR drops 10% -> 7.5% (750 BPS).
    transact(w3, admin, myusdt, "faucet", lender_b.address, 1_000 * WAD)
    transact(w3, lender_b, myusdt, "approve", pool.address, 1_000 * WAD)
    dep2_rcpt = transact(w3, lender_b, pool, "depositLender", 1_000 * WAD)
    t_change = int(w3.eth.get_block(dep2_rcpt["blockNumber"])["timestamp"])

    snap_p2 = service.get_interest_rate_snapshot()
    assert snap_p2["utilization"]["bps"] == 2_500
    assert snap_p2["borrow_apr"]["bps"] == 750

    # Period 2: 30 more days at 7.5% APR (must NOT retroactively reduce Period 1 interest!).
    fast_forward_days(w3, 30)
    t2 = int(w3.eth.get_block("latest")["timestamp"])
    accrued_total = int(service.calculate_accrued_interest(borrower_a.address)["wad"])

    expected_period1_exact = constants.calculate_simple_interest(
        500 * WAD, 1_000, t_change - t0
    )
    expected_period2_exact = constants.calculate_simple_interest(
        500 * WAD, 750, t2 - t_change
    )
    expected_non_retro = expected_period1_exact + expected_period2_exact
    retroactive_wrong = constants.calculate_simple_interest(500 * WAD, 750, t2 - t0)

    assert abs(accrued_total - expected_non_retro) <= 10**6
    assert accrued_total > retroactive_wrong + 10**17  # strictly greater than retroactive 7.5%


def test_erc20_collateral_deposit_borrow_repay_and_unlock(
    hardhat_w3: Web3,
    tmp_path: Path,
) -> None:
    env = _deploy_fresh_env(hardhat_w3, tmp_path)
    w3, c = env["w3"], env["contracts"]
    admin, lender_a, borrower_a = env["admin"], env["lender_a"], env["borrower_a"]
    myusdt, pool, receipt_nft, debt_token = (
        c["MyUSDT"],
        c["LendingPool"],
        c["CollateralReceiptNFT"],
        c["DebtToken"],
    )

    transact(w3, admin, myusdt, "faucet", lender_a.address, 1_000 * WAD)
    transact(w3, lender_a, myusdt, "approve", pool.address, 1_000 * WAD)
    transact(w3, lender_a, pool, "depositLender", 1_000 * WAD)

    # Borrower gets 1,000 MyUSDT for ERC-20 collateral + 200 buffer for repay interest.
    transact(w3, admin, myusdt, "faucet", borrower_a.address, 1_000 * WAD)
    transact(w3, admin, myusdt, "faucet", borrower_a.address, 200 * WAD)
    transact(w3, borrower_a, myusdt, "approve", pool.address, 1_000 * WAD)
    transact(w3, borrower_a, pool, "depositCollateral", 1_000 * WAD, False)

    # Segregated accounting: ERC-20 collateral must NOT inflate lender available liquidity!
    assert int(call(pool, "getAvailableLiquidity")) == 1_000 * WAD
    assert int(call(receipt_nft, "activeReceiptOf", borrower_a.address)) == 1

    # Borrow 500 -> fast-forward 30 days -> repay full debt -> ERC-20 collateral returned.
    transact(
        w3,
        borrower_a,
        pool,
        "borrow",
        500 * WAD,
        "bafkreierc20collateraltest0000000000000000000000000000000000",
    )
    assert int(call(debt_token, "balanceOf", borrower_a.address)) == 500 * WAD
    assert int(call(pool, "getAvailableLiquidity")) == 500 * WAD

    fast_forward_days(w3, 30)
    bal_before_repay = int(call(myusdt, "balanceOf", borrower_a.address))
    transact(w3, borrower_a, myusdt, "approve", pool.address, 600 * WAD)
    repay_rcpt = transact(w3, borrower_a, pool, "repay", 600 * WAD)
    repay_args = pool.events.LoanRepaid().process_receipt(repay_rcpt, errors=DISCARD)[0]["args"]

    assert int(repay_args["remainingDebtWad"]) == 0
    assert int(call(debt_token, "balanceOf", borrower_a.address)) == 0
    assert int(call(receipt_nft, "activeReceiptOf", borrower_a.address)) == 0
    # Net balance change = +1,000 collateral unlocked - actualPayment
    bal_after_repay = int(call(myusdt, "balanceOf", borrower_a.address))
    assert bal_after_repay == bal_before_repay + 1_000 * WAD - int(repay_args["amountPaidWad"])


def test_lending_position_nft_transfer_switches_principal_and_interest_owner(
    hardhat_w3: Web3,
    tmp_path: Path,
) -> None:
    env = _deploy_fresh_env(hardhat_w3, tmp_path)
    w3, c, service = env["w3"], env["contracts"], env["service"]
    admin, lender_a, lender_b, borrower_a = (
        env["admin"],
        env["lender_a"],
        env["lender_b"],
        env["borrower_a"],
    )
    myusdt, nft, pos_nft, pool = (
        c["MyUSDT"],
        c["CollateralNFT"],
        c["LendingPositionNFT"],
        c["LendingPool"],
    )

    transact(w3, admin, myusdt, "faucet", lender_a.address, 1_000 * WAD)
    transact(w3, lender_a, myusdt, "approve", pool.address, 1_000 * WAD)
    transact(w3, lender_a, pool, "depositLender", 1_000 * WAD)

    transact(w3, admin, myusdt, "faucet", borrower_a.address, 200 * WAD)
    transact(w3, admin, nft, "mintCollateral", borrower_a.address, 1_000 * WAD, "ipfs://pos-nft")
    transact(w3, borrower_a, nft, "approve", pool.address, 1)
    transact(w3, borrower_a, pool, "depositCollateral", 1, True)
    transact(
        w3,
        borrower_a,
        pool,
        "borrow",
        500 * WAD,
        "bafkreipostransfertest00000000000000000000000000000000000000",
    )

    fast_forward_days(w3, 30)

    # Lender A transfers LendingPositionNFT #1 -> Lender B.
    transact(w3, lender_a, pos_nft, "safeTransferFrom", lender_a.address, lender_b.address, 1)
    assert Web3.to_checksum_address(call(pos_nft, "ownerOf", 1)) == Web3.to_checksum_address(
        lender_b.address
    )

    # Former owner Lender A is blocked from withdrawing.
    _assert_revert_code(
        pool, lender_a, "withdrawLender", (1, 100 * WAD), "NotPositionOwner", expected_http=403
    )

    # Borrower repays full debt; Lender B withdraws principal + accrued interest.
    transact(w3, borrower_a, myusdt, "approve", pool.address, 600 * WAD)
    transact(w3, borrower_a, pool, "repay", 600 * WAD)

    lender_b_before = int(call(myusdt, "balanceOf", lender_b.address))
    claimable = int(service.get_lender_claimable_balance(1)["wad"])
    assert claimable > 1_000 * WAD

    transact(w3, lender_b, pool, "withdrawLender", 1, claimable)
    assert int(call(myusdt, "balanceOf", lender_b.address)) == lender_b_before + claimable

    # Double-claim after burn reverts PositionNotFound.
    _assert_revert_code(
        pool, lender_b, "withdrawLender", (1, 1 * WAD), "PositionNotFound", expected_http=404
    )


def test_oracle_price_drop_and_explicit_liquidation_below_hf_1(
    hardhat_w3: Web3,
    tmp_path: Path,
) -> None:
    env = _deploy_fresh_env(hardhat_w3, tmp_path)
    w3, c, service = env["w3"], env["contracts"], env["service"]
    admin, lender_a, borrower_a, liquidator = (
        env["admin"],
        env["lender_a"],
        env["borrower_a"],
        env["liquidator"],
    )
    myusdt, nft, pool, oracle, debt_token = (
        c["MyUSDT"],
        c["CollateralNFT"],
        c["LendingPool"],
        c["PriceOracle"],
        c["DebtToken"],
    )

    transact(w3, admin, myusdt, "faucet", lender_a.address, 1_000 * WAD)
    transact(w3, lender_a, myusdt, "approve", pool.address, 1_000 * WAD)
    transact(w3, lender_a, pool, "depositLender", 1_000 * WAD)

    transact(w3, admin, myusdt, "faucet", liquidator.address, 1_000 * WAD)
    transact(w3, admin, nft, "mintCollateral", borrower_a.address, 1_000 * WAD, "ipfs://liq-hi06")
    transact(w3, borrower_a, nft, "approve", pool.address, 1)
    transact(w3, borrower_a, pool, "depositCollateral", 1, True)
    transact(
        w3,
        borrower_a,
        pool,
        "borrow",
        500 * WAD,
        "bafkreiliqhi06testcid000000000000000000000000000000000000000",
    )

    # Safe HF (1.60 >= 1.0): liquidate MUST revert HealthFactorSafe.
    risk_safe = service.get_borrower_risk(borrower_a.address)
    assert risk_safe["status"] == "SAFE"
    assert risk_safe["liquidatable"] is False
    _assert_revert_code(
        pool, liquidator, "liquidate", (borrower_a.address,), "HealthFactorSafe", expected_http=400
    )

    # Drop price by 40% (multiplier 6000 BPS -> valuation 600 -> HF = 0.96 < 1.0).
    transact(w3, admin, oracle, "setPriceMultiplierBps", 6_000)
    risk_liq = service.get_borrower_risk(borrower_a.address)
    assert risk_liq["status"] == "LIQUIDATABLE"
    assert risk_liq["liquidatable"] is True
    assert int(risk_liq["health_factor_wad"]) < WAD
    # Loan remains active until an explicit keeper transaction calls liquidate().
    assert service.get_loan_position(borrower_a.address)["active"] is True

    # Liquidator calls liquidate() and seizes CollateralNFT #1 while repaying pool debt.
    transact(w3, liquidator, myusdt, "approve", pool.address, 600 * WAD)
    liq_rcpt = transact(w3, liquidator, pool, "liquidate", borrower_a.address)
    liq_args = pool.events.LoanLiquidated().process_receipt(liq_rcpt, errors=DISCARD)[0]["args"]
    assert int(liq_args["debtCoveredWad"]) >= 500 * WAD
    assert Web3.to_checksum_address(call(nft, "ownerOf", 1)) == Web3.to_checksum_address(
        liquidator.address
    )
    assert int(call(debt_token, "balanceOf", borrower_a.address)) == 0

    # Pool recovered capital -> Lender A can withdraw full principal + interest.
    claimable = int(service.get_lender_claimable_balance(1)["wad"])
    assert claimable >= 1_000 * WAD
    transact(w3, lender_a, pool, "withdrawLender", 1, claimable)
    assert int(call(myusdt, "balanceOf", lender_a.address)) == claimable
