"""H04 Automated Gas Benchmark, IPFS Latency Benchmark & Chart Generator (Hung, GD5).

Measures real, reproducible performance metrics for the IS355.R11 DeFi Lending DApp:
  1. Smart Contract Gas Benchmark (Local Hardhat 31337 via Web3.py txReceipt):
     - Deployment gas for all 7 MVP contracts.
     - All 7 mandatory H04 operations: depositLender, depositCollateral (NFT & ERC-20),
       borrow, repay, withdrawLender, transferPositionNFT, liquidate (NFT & ERC-20),
       plus ERC-20/NFT approve helpers and normalized ETH/Gwei fee estimates.
  2. Sepolia Testnet Receipt Benchmark (Read-only, Chain ID 11155111):
     - Live `eth_getTransactionReceipt` verification for all 7 contract deployments and
       4 core smoke-test transactions (`depositLender`, `depositCollateral`, `borrow`, `repay`).
     - Strictly read-only; NEVER sends mutating transactions to Sepolia.
  3. IPFS Pipeline Performance Benchmark (`time.perf_counter()` over N iterations):
     - Loan Agreement PDF generation (ReportLab) -> SHA-256 -> AES-256-GCM encryption
       -> IPFS Upload (CIDv1) -> Gateway Retrieve/Decrypt/SHA-256 Verify.
     - Credit Report JSON (encrypted PRIVATE) & Audit Logs JSON (PUBLIC) upload/retrieve.
     - FastAPI HTTP Retrieve path (`GET /api/ipfs/documents/{cid}/retrieve`) with real
       EIP-191 wallet session (`200` Owner, `403` Unauthorized Lender, `200` Public Audit).
  4. High-Contrast PNG Charts (Pillow + TrueType fonts) with explicit titles, units & sources.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import urlparse

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv
from eth_account import Account
from eth_account.messages import encode_defunct
from PIL import Image, ImageDraw, ImageFont
from web3 import HTTPProvider, Web3
from web3.logs import DISCARD

from backend.config import constants
from backend.config.settings import load_settings
from backend.main import create_app
from backend.security.auth import WalletAuthManager
from backend.services.agreement_generator import AgreementGeneratorService
from backend.services.credit_and_audit_ipfs import CreditAndAuditIPFSService
from backend.services.time_travel import assert_local_demo_chain, fast_forward_days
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
from src.documents.loan_agreement_template import render_loan_agreement_pdf
from src.documents.schemas import (
    build_sample_audit_logs,
    build_sample_credit_report,
    build_sample_loan_agreement,
)
from src.ipfs.cid_utils import sha256_bytes
from src.ipfs.encryption import DocumentEncryptor
from src.ipfs.ipfs_client import IPFSClient, IPFSConfig
from src.ipfs.rbac import (
    AccessContext,
    AuthorizedIPFSGateway,
    DocumentType,
    Role,
)

WAD = constants.WAD
ONE_THOUSAND_WAD = 1_000 * WAD
FIVE_HUNDRED_WAD = 500 * WAD
DEFAULT_SEPOLIA_RPC_URL = "https://ethereum-sepolia-rpc.publicnode.com"
FALLBACK_SEPOLIA_RECEIPT_RPC_URL = "https://1rpc.io/sepolia"

# Illustrative reference gas prices (Gwei) for fee comparison tables (clearly labeled in report).
REFERENCE_GAS_PRICES_GWEI: tuple[float, ...] = (0.05, 1.0, 5.0, 20.0)


def _sanitize_rpc_host(url: str) -> str:
    parsed = urlparse(url.strip())
    if not parsed.hostname:
        return "redacted"
    host = f"{parsed.scheme}://{parsed.hostname}"
    if parsed.port is not None:
        host = f"{host}:{parsed.port}"
    return host


def _tx_hash_hex(receipt: Mapping[str, Any]) -> str:
    raw = receipt["transactionHash"]
    hex_str = raw.hex() if hasattr(raw, "hex") else str(raw)
    return hex_str if hex_str.startswith("0x") else f"0x{hex_str}"


def _fee_breakdown(gas_used: int, effective_gas_price_wei: int) -> dict[str, Any]:
    actual_fee_wei = gas_used * effective_gas_price_wei
    actual_fee_eth = actual_fee_wei / 1e18
    gas_price_gwei = effective_gas_price_wei / 1e9
    ref_eth: dict[str, str] = {}
    for gwei in REFERENCE_GAS_PRICES_GWEI:
        fee_eth = (gas_used * gwei * 1e9) / 1e18
        label = f"{gwei:g}_gwei_eth"
        ref_eth[label] = f"{fee_eth:.8f}"
    return {
        "gas_used": int(gas_used),
        "effective_gas_price_wei": str(int(effective_gas_price_wei)),
        "effective_gas_price_gwei": round(gas_price_gwei, 6),
        "actual_tx_fee_wei": str(int(actual_fee_wei)),
        "actual_tx_fee_eth": f"{actual_fee_eth:.10f}",
        "reference_fees_eth": ref_eth,
    }


def _record_gas_entry(
    *,
    operation: str,
    contract: str,
    function_sig: str,
    collateral_mode: str,
    receipt: Mapping[str, Any],
    notes: str,
) -> dict[str, Any]:
    gas_used = int(receipt["gasUsed"])
    eff_price = int(receipt.get("effectiveGasPrice", 0))
    status = int(receipt["status"])
    if status != 1:
        raise RuntimeError(f"Benchmark transaction failed for {operation} (status={status}).")
    return {
        "operation": operation,
        "contract": contract,
        "function": function_sig,
        "collateral_mode": collateral_mode,
        "tx_hash": _tx_hash_hex(receipt),
        "block_number": int(receipt["blockNumber"]),
        "status": status,
        "logs_count": len(receipt.get("logs", [])),
        **_fee_breakdown(gas_used, eff_price),
        "notes": notes,
    }


def _measure_ms(fn: Callable[[], Any], iterations: int) -> tuple[dict[str, Any], Any]:
    """Time `fn` for `iterations` runs with `time.perf_counter()` after 1 warm-up call."""
    if iterations < 1:
        raise ValueError("iterations must be >= 1")
    # Warm-up run (stabilizes font loading / JIT / module caches)
    last_result = fn()
    samples_ms: list[float] = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        last_result = fn()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        samples_ms.append(elapsed_ms)

    ordered = sorted(samples_ms)
    p95_idx = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    stats = {
        "iterations": iterations,
        "min_ms": round(ordered[0], 3),
        "avg_ms": round(statistics.fmean(ordered), 3),
        "median_ms": round(statistics.median(ordered), 3),
        "p95_ms": round(ordered[p95_idx], 3),
        "max_ms": round(ordered[-1], 3),
    }
    return stats, last_result


# ==============================================================================
# 1. LOCAL HARDHAT GAS BENCHMARK (ALL 7 MANDATORY OPERATIONS + DEPLOYMENTS)
# ==============================================================================


def benchmark_local_gas(w3: Web3) -> dict[str, Any]:
    """Measure real gasUsed & tx fees from Web3.py receipts on Local Hardhat (31337)."""
    chain_id = assert_local_demo_chain(w3)
    accounts = local_test_accounts()
    admin = accounts[0]["account"]
    lender_a = accounts[1]["account"]
    borrower_a = accounts[2]["account"]
    lender_b = accounts[3]["account"]
    liquidator = accounts[4]["account"]
    borrower_b = accounts[5]["account"]
    borrower_c = accounts[6]["account"]

    manifest, contracts = deploy_bundle(
        w3,
        admin,
        network_name="localhost",
        chain_id=CHAIN_LOCAL,
        explorer_url="http://127.0.0.1:8545",
    )

    deployments_gas: list[dict[str, Any]] = []
    for name in CONTRACT_NAMES:
        entry = manifest["contracts"][name]
        rcpt = w3.eth.get_transaction_receipt(entry["txHash"])
        gas_used = int(rcpt["gasUsed"])
        eff_price = int(rcpt.get("effectiveGasPrice", 0))
        deployments_gas.append(
            {
                "contract": name,
                "address": entry["address"],
                "tx_hash": entry["txHash"],
                "block_number": int(rcpt["blockNumber"]),
                "status": int(rcpt["status"]),
                **_fee_breakdown(gas_used, eff_price),
            }
        )

    myusdt = contracts["MyUSDT"]
    collateral_nft = contracts["CollateralNFT"]
    position_nft = contracts["LendingPositionNFT"]
    pool = contracts["LendingPool"]
    oracle = contracts["PriceOracle"]

    # Seed balances & collateral NFTs
    faucet_rcpt = transact(w3, admin, myusdt, "faucet", lender_a.address, ONE_THOUSAND_WAD)
    transact(w3, admin, myusdt, "faucet", lender_a.address, ONE_THOUSAND_WAD)
    transact(w3, admin, myusdt, "faucet", lender_b.address, ONE_THOUSAND_WAD)
    transact(w3, admin, myusdt, "faucet", borrower_a.address, 200 * WAD)
    transact(w3, admin, myusdt, "faucet", borrower_b.address, ONE_THOUSAND_WAD)
    transact(w3, admin, myusdt, "faucet", borrower_b.address, 200 * WAD)
    transact(w3, admin, myusdt, "faucet", liquidator.address, ONE_THOUSAND_WAD)
    transact(w3, admin, myusdt, "faucet", liquidator.address, ONE_THOUSAND_WAD)

    transact(
        w3,
        admin,
        collateral_nft,
        "mintCollateral",
        borrower_a.address,
        ONE_THOUSAND_WAD,
        "ipfs://h04-bench-nft-1",
    )
    transact(
        w3,
        admin,
        collateral_nft,
        "mintCollateral",
        borrower_c.address,
        ONE_THOUSAND_WAD,
        "ipfs://h04-bench-nft-2",
    )

    operations: list[dict[str, Any]] = []
    helpers: list[dict[str, Any]] = []

    helpers.append(
        _record_gas_entry(
            operation="faucet",
            contract="MyUSDT",
            function_sig="faucet(address,uint256)",
            collateral_mode="N/A",
            receipt=faucet_rcpt,
            notes="Cap phat 1,000 MyUSDT cho vi thu nghiem",
        )
    )

    # 1. depositLender (1,000 MyUSDT -> Position NFT #1)
    approve_lender_rcpt = transact(
        w3, lender_a, myusdt, "approve", pool.address, ONE_THOUSAND_WAD
    )
    helpers.append(
        _record_gas_entry(
            operation="approve_erc20",
            contract="MyUSDT",
            function_sig="approve(address,uint256)",
            collateral_mode="N/A",
            receipt=approve_lender_rcpt,
            notes="Cap quyen allowance ERC-20 truoc depositLender/repay",
        )
    )
    dep_lender_rcpt = transact(w3, lender_a, pool, "depositLender", ONE_THOUSAND_WAD)
    pos1_id = int(
        pool.events.LenderDeposited().process_receipt(dep_lender_rcpt, errors=DISCARD)[0]["args"][
            "positionId"
        ]
    )
    operations.append(
        _record_gas_entry(
            operation="depositLender",
            contract="LendingPool",
            function_sig="depositLender(uint256)",
            collateral_mode="N/A",
            receipt=dep_lender_rcpt,
            notes="Lender A nap 1,000 MyUSDT, mint LendingPositionNFT #1",
        )
    )

    # 2a. depositCollateral (CollateralNFT #1)
    approve_nft_rcpt = transact(w3, borrower_a, collateral_nft, "approve", pool.address, 1)
    helpers.append(
        _record_gas_entry(
            operation="approve_erc721",
            contract="CollateralNFT",
            function_sig="approve(address,uint256)",
            collateral_mode="NFT",
            receipt=approve_nft_rcpt,
            notes="Cap quyen chuyen CollateralNFT #1 cho LendingPool",
        )
    )
    dep_coll_nft_rcpt = transact(w3, borrower_a, pool, "depositCollateral", 1, True)
    operations.append(
        _record_gas_entry(
            operation="depositCollateral (NFT)",
            contract="LendingPool",
            function_sig="depositCollateral(uint256,bool)",
            collateral_mode="NFT",
            receipt=dep_coll_nft_rcpt,
            notes="Borrower A khoa CollateralNFT #1 (1,000 MyUSDT), mint CollateralReceiptNFT #1",
        )
    )

    # 3. borrow (500 MyUSDT + IPFS CIDv1)
    sample_cid = "bafkreihkemritep5uxob6ymkzsc5n6qcf3yxwhzrspct2hyukxa46xthfu"
    borrow_rcpt = transact(w3, borrower_a, pool, "borrow", FIVE_HUNDRED_WAD, sample_cid)
    operations.append(
        _record_gas_entry(
            operation="borrow",
            contract="LendingPool",
            function_sig="borrow(uint256,string)",
            collateral_mode="NFT",
            receipt=borrow_rcpt,
            notes="Borrower A vay 500 MyUSDT (LTV 50%), luu IPFS CID, mint 500 DebtToken",
        )
    )

    # Fast-forward 60 days so repay settles real accrued interest
    fast_forward_days(w3, 60)
    transact(w3, borrower_a, myusdt, "approve", pool.address, 600 * WAD)

    # 4. repay (full principal + 60d accrued interest -> burn DebtToken, unlock NFT #1)
    repay_rcpt = transact(w3, borrower_a, pool, "repay", 600 * WAD)
    operations.append(
        _record_gas_entry(
            operation="repay",
            contract="LendingPool",
            function_sig="repay(uint256)",
            collateral_mode="NFT",
            receipt=repay_rcpt,
            notes="Borrower A tra du goc + lai sau 60 ngay, burn DebtToken & mo khoa NFT #1",
        )
    )

    # 5. withdrawLender (1,000 principal + interest -> burn Position NFT #1)
    claimable_pos1 = int(call(pool, "getLenderClaimableBalance", pos1_id))
    withdraw_rcpt = transact(w3, lender_a, pool, "withdrawLender", pos1_id, claimable_pos1)
    operations.append(
        _record_gas_entry(
            operation="withdrawLender",
            contract="LendingPool",
            function_sig="withdrawLender(uint256,uint256)",
            collateral_mode="N/A",
            receipt=withdraw_rcpt,
            notes="Lender A rut toan bo 1,000 MyUSDT goc + lai, burn LendingPositionNFT #1",
        )
    )

    # 6. transferPositionNFT (LendingPositionNFT.safeTransferFrom A -> B)
    transact(w3, lender_a, myusdt, "approve", pool.address, ONE_THOUSAND_WAD)
    dep2_rcpt = transact(w3, lender_a, pool, "depositLender", ONE_THOUSAND_WAD)
    pos2_id = int(
        pool.events.LenderDeposited().process_receipt(dep2_rcpt, errors=DISCARD)[0]["args"][
            "positionId"
        ]
    )
    transfer_pos_rcpt = transact(
        w3,
        lender_a,
        position_nft,
        "safeTransferFrom",
        lender_a.address,
        lender_b.address,
        pos2_id,
    )
    operations.append(
        _record_gas_entry(
            operation="transferPositionNFT",
            contract="LendingPositionNFT",
            function_sig="safeTransferFrom(address,address,uint256)",
            collateral_mode="N/A",
            receipt=transfer_pos_rcpt,
            notes="Chuyen nhuong quyen thu hoi goc + lai LendingPositionNFT #2 tu Lender A sang B",
        )
    )

    # Extra pool liquidity from Lender B so both ERC-20 and NFT liquidation paths can run
    transact(w3, lender_b, myusdt, "approve", pool.address, ONE_THOUSAND_WAD)
    transact(w3, lender_b, pool, "depositLender", ONE_THOUSAND_WAD)

    # 2b. depositCollateral (ERC-20: 1,000 MyUSDT) -> borrow 500 -> Oracle -40% -> liquidate (ERC-20)
    transact(w3, borrower_b, myusdt, "approve", pool.address, ONE_THOUSAND_WAD)
    dep_coll_erc20_rcpt = transact(w3, borrower_b, pool, "depositCollateral", ONE_THOUSAND_WAD, False)
    operations.append(
        _record_gas_entry(
            operation="depositCollateral (ERC-20)",
            contract="LendingPool",
            function_sig="depositCollateral(uint256,bool)",
            collateral_mode="ERC-20",
            receipt=dep_coll_erc20_rcpt,
            notes="Borrower B khoa 1,000 token the chap ERC-20, mint CollateralReceiptNFT #2",
        )
    )
    transact(w3, borrower_b, pool, "borrow", FIVE_HUNDRED_WAD, sample_cid)

    # Setup Borrower C with CollateralNFT #2 -> borrow 500 -> liquidate (NFT)
    transact(w3, borrower_c, collateral_nft, "approve", pool.address, 2)
    transact(w3, borrower_c, pool, "depositCollateral", 2, True)
    transact(w3, borrower_c, pool, "borrow", FIVE_HUNDRED_WAD, sample_cid)

    # Simulate 40% price crash via local mock PriceOracle -> HF = 0.96 < 1.0
    oracle_drop_rcpt = transact(w3, admin, oracle, "setPriceMultiplierBps", 6_000)
    helpers.append(
        _record_gas_entry(
            operation="setPriceMultiplierBps",
            contract="PriceOracle",
            function_sig="setPriceMultiplierBps(uint256)",
            collateral_mode="N/A",
            receipt=oracle_drop_rcpt,
            notes="Admin giam gia gia lap -40% tren Local Hardhat (6000 BPS -> HF = 0.96)",
        )
    )

    # 7a. liquidate (NFT collateral)
    transact(w3, liquidator, myusdt, "approve", pool.address, 1_500 * WAD)
    liq_nft_rcpt = transact(w3, liquidator, pool, "liquidate", borrower_c.address)
    operations.append(
        _record_gas_entry(
            operation="liquidate (NFT)",
            contract="LendingPool",
            function_sig="liquidate(address)",
            collateral_mode="NFT",
            receipt=liq_nft_rcpt,
            notes="Liquidator thanh ly khoan vay HF=0.96, thu giu CollateralNFT #2 & burn DebtToken",
        )
    )

    # 7b. liquidate (ERC-20 collateral + 5% bonus + surplus refund)
    liq_erc20_rcpt = transact(w3, liquidator, pool, "liquidate", borrower_b.address)
    operations.append(
        _record_gas_entry(
            operation="liquidate (ERC-20)",
            contract="LendingPool",
            function_sig="liquidate(address)",
            collateral_mode="ERC-20",
            receipt=liq_erc20_rcpt,
            notes="Liquidator thanh ly ERC-20 (+5% Liquidation Bonus), hoan phan du cho Borrower B",
        )
    )

    total_deploy_gas = sum(item["gas_used"] for item in deployments_gas)
    standard_4_step_ops = {
        "depositLender",
        "depositCollateral (NFT)",
        "borrow",
        "repay",
        "withdrawLender",
    }
    standard_4_step_core_gas = sum(
        item["gas_used"] for item in operations if item["operation"] in standard_4_step_ops
    )

    return {
        "environment": "LOCAL_HARDHAT_31337",
        "chain_id": chain_id,
        "evm_target": "paris",
        "solc_version": "0.8.24",
        "optimizer_runs": 200,
        "total_deployment_gas": total_deploy_gas,
        "deployments": deployments_gas,
        "core_operations": operations,
        "helper_operations": helpers,
        "standard_4_step_core_gas_total": standard_4_step_core_gas,
    }


# ==============================================================================
# 2. SEPOLIA TESTNET RECEIPT BENCHMARK (READ-ONLY)
# ==============================================================================


def benchmark_sepolia_receipts(
    *,
    sepolia_manifest_path: Path | None = None,
    verify_live_rpc: bool = False,
    sepolia_rpc_url: str | None = None,
) -> dict[str, Any]:
    """Load Sepolia deployment & smoke receipts (read-only; optional live RPC enrichment)."""
    manifest_path = sepolia_manifest_path or (PROJECT_ROOT / "deployments" / "sepolia.json")
    if not manifest_path.exists():
        return {
            "environment": "SEPOLIA_TESTNET_11155111",
            "available": False,
            "reason": "deployments/sepolia.json not found",
        }

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    contracts_map = manifest.get("contracts", {})
    smoke_rows = manifest.get("smokeTestTransactions", [])
    core_actions = ("depositLender", "depositCollateral", "borrow", "repay")

    rpc_clients: list[tuple[str, Web3]] = []
    primary_url = (
        sepolia_rpc_url or os.getenv("SEPOLIA_RPC_URL", DEFAULT_SEPOLIA_RPC_URL)
    ).strip()
    primary_host = _sanitize_rpc_host(primary_url)

    latest_block: int | None = None
    live_connected = False
    if verify_live_rpc:
        primary_w3 = Web3(HTTPProvider(primary_url, request_kwargs={"timeout": 15}))
        if primary_w3.is_connected():
            live_connected = True
            latest_block = int(primary_w3.eth.block_number)
            rpc_clients.append((primary_host, primary_w3))
        if primary_url != FALLBACK_SEPOLIA_RECEIPT_RPC_URL:
            fallback_w3 = Web3(
                HTTPProvider(FALLBACK_SEPOLIA_RECEIPT_RPC_URL, request_kwargs={"timeout": 15})
            )
            rpc_clients.append((_sanitize_rpc_host(FALLBACK_SEPOLIA_RECEIPT_RPC_URL), fallback_w3))

    def _fetch_receipt(tx_hash: str) -> tuple[Mapping[str, Any] | None, str | None]:
        for host, client_w3 in rpc_clients:
            try:
                rcpt = client_w3.eth.get_transaction_receipt(tx_hash)
                if rcpt is not None:
                    return rcpt, host
            except Exception:
                continue
        return None, None

    deploy_receipts: list[dict[str, Any]] = []
    for name in CONTRACT_NAMES:
        entry = contracts_map.get(name, {})
        tx_hash = entry.get("txHash")
        record: dict[str, Any] = {
            "contract": name,
            "address": entry.get("address"),
            "tx_hash": tx_hash,
            "block_number": entry.get("blockNumber"),
            "explorer_url": entry.get("explorerUrl"),
            "receipt_verified_live": False,
        }
        if verify_live_rpc and tx_hash:
            rcpt, host = _fetch_receipt(tx_hash)
            if rcpt is not None:
                eff_price = int(rcpt.get("effectiveGasPrice", 0))
                record.update(
                    {
                        "receipt_verified_live": True,
                        "verified_via_rpc_host": host,
                        "status": int(rcpt["status"]),
                        "logs_count": len(rcpt.get("logs", [])),
                        **_fee_breakdown(int(rcpt["gasUsed"]), eff_price),
                    }
                )
        deploy_receipts.append(record)

    smoke_receipts: list[dict[str, Any]] = []
    for action in core_actions:
        row = next((item for item in smoke_rows if item.get("action") == action), None)
        if not row:
            continue
        tx_hash = row["txHash"]
        record = {
            "operation": action,
            "tx_hash": tx_hash,
            "block_number": row.get("blockNumber"),
            "explorer_url": row.get("explorerUrl"),
            "manifest_status": int(row.get("status", 0)),
            "receipt_verified_live": False,
        }
        if verify_live_rpc and tx_hash:
            rcpt, host = _fetch_receipt(tx_hash)
            if rcpt is not None:
                eff_price = int(rcpt.get("effectiveGasPrice", 0))
                record.update(
                    {
                        "receipt_verified_live": True,
                        "verified_via_rpc_host": host,
                        "status": int(rcpt["status"]),
                        "to": Web3.to_checksum_address(rcpt["to"]) if rcpt.get("to") else None,
                        "logs_count": len(rcpt.get("logs", [])),
                        **_fee_breakdown(int(rcpt["gasUsed"]), eff_price),
                    }
                )
        smoke_receipts.append(record)

    return {
        "environment": "SEPOLIA_TESTNET_11155111",
        "available": True,
        "chain_id": int(manifest.get("chainId", CHAIN_SEPOLIA)),
        "deployer": manifest.get("deployer", {}).get("address"),
        "deployed_at": manifest.get("deployedAt"),
        "verify_live_rpc_requested": verify_live_rpc,
        "live_connected": live_connected,
        "primary_rpc_host": primary_host,
        "latest_block": latest_block,
        "all_7_deploy_receipts_verified_live": all(
            item["receipt_verified_live"] for item in deploy_receipts
        ),
        "all_4_smoke_receipts_verified_live": all(
            item["receipt_verified_live"] for item in smoke_receipts
        ),
        "deployments": deploy_receipts,
        "core_smoke_operations": smoke_receipts,
    }


# ==============================================================================
# 3. IPFS PIPELINE LATENCY BENCHMARK (PDF -> SHA256 -> AES-GCM -> UPLOAD/RETRIEVE)
# ==============================================================================


def _login_test_client(client: Any, account: Any, *, chain_id: int = CHAIN_LOCAL) -> dict[str, str]:
    resp = client.post(
        "/api/auth/nonce",
        json={
            "wallet_address": account.address,
            "chain_id": chain_id,
            "domain": "localhost",
        },
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Nonce request failed: {resp.status_code} {resp.text}")
    challenge = resp.json()
    sig = Account.sign_message(encode_defunct(text=challenge["message"]), account.key).signature.hex()
    if not sig.startswith("0x"):
        sig = "0x" + sig
    verify = client.post(
        "/api/auth/verify",
        json={
            "wallet_address": account.address,
            "chain_id": chain_id,
            "domain": "localhost",
            "nonce": challenge["nonce"],
            "signature": sig,
        },
    )
    if verify.status_code != 200:
        raise RuntimeError(f"Verify request failed: {verify.status_code} {verify.text}")
    return {"Authorization": f"Bearer {verify.json()['access_token']}"}


def _probe_live_kubo(kubo_api_url: str, sample_bytes: bytes, iterations: int) -> dict[str, Any]:
    """Optionally measure live IPFS Kubo daemon if running locally on 127.0.0.1:5001."""
    cfg = IPFSConfig(
        provider="kubo",
        kubo_api_url=kubo_api_url,
        enable_local_fallback=False,
        request_timeout_seconds=3.0,
    )
    client = IPFSClient(cfg)
    try:
        probe_upload = client.upload_bytes(sample_bytes, filename="h04_kubo_probe.bin")
        probe_result = client.retrieve_bytes(probe_upload.cid)
        if probe_result.content != sample_bytes:
            return {"kubo_live_available": False, "reason": "Kubo probe byte mismatch"}
    except Exception as exc:
        return {
            "kubo_live_available": False,
            "kubo_api_host": _sanitize_rpc_host(kubo_api_url),
            "note": (
                f"IPFS Kubo daemon khong bat trong phien do ({type(exc).__name__}); "
                "doi chieu ghim song Kubo v0.43.2 da duoc xac minh tai reports/Quan/q03_q04_ipfs_e2e_validation.md."
            ),
        }

    up_stats, up_res = _measure_ms(
        lambda: client.upload_bytes(sample_bytes, filename="h04_kubo_bench.bin"),
        iterations,
    )
    ret_stats, _ = _measure_ms(lambda: client.retrieve_bytes(up_res.cid), iterations)
    return {
        "kubo_live_available": True,
        "kubo_api_host": _sanitize_rpc_host(kubo_api_url),
        "sample_cid": up_res.cid,
        "payload_bytes": len(sample_bytes),
        "upload_ms": up_stats,
        "retrieve_ms": ret_stats,
    }


def benchmark_ipfs_performance(
    *,
    w3: Web3 | None = None,
    iterations: int = 10,
    include_http_api: bool = True,
) -> dict[str, Any]:
    """Benchmark PDF generation, SHA-256, AES-256-GCM, IPFS Upload/Retrieve & FastAPI HTTP path."""
    if iterations < 1:
        raise ValueError("iterations must be >= 1")

    accounts = local_test_accounts()
    admin = accounts[0]["account"]
    lender_a = accounts[1]["account"]
    borrower_a = accounts[2]["account"]

    agreement_payload = build_sample_loan_agreement(borrower_wallet=borrower_a.address)
    credit_payload = build_sample_credit_report(wallet_address=borrower_a.address)
    audit_payload = build_sample_audit_logs()

    credit_json_bytes = credit_payload.model_dump_json(indent=2).encode("utf-8")
    audit_json_bytes = audit_payload.model_dump_json(indent=2).encode("utf-8")

    with tempfile.TemporaryDirectory(prefix="h04_ipfs_bench_") as tmp_str:
        tmp_dir = Path(tmp_str)
        encryptor = DocumentEncryptor.from_hex_key("44" * 32, key_id="h04-benchmark-key")
        ipfs_client = IPFSClient(
            IPFSConfig(
                provider="local_store",
                local_store_dir=tmp_dir / "ipfs_store",
                enable_local_fallback=True,
                mirror_pins_to_local_store=True,
            )
        )
        gateway = AuthorizedIPFSGateway(ipfs_client, encryptor)

        # Stage 1: ReportLab PDF generation
        pdf_gen_stats, pdf_bytes = _measure_ms(
            lambda: render_loan_agreement_pdf(agreement_payload),
            iterations,
        )

        # Stage 2: SHA-256 hashing of plaintext PDF
        sha256_stats, pdf_sha256 = _measure_ms(
            lambda: sha256_bytes(pdf_bytes),
            iterations,
        )

        # Stage 3: AES-256-GCM authenticated encryption
        encrypt_stats, enc_envelope = _measure_ms(
            lambda: encryptor.encrypt_bytes(
                pdf_bytes,
                document_type=DocumentType.LOAN_AGREEMENT.value,
                owner_wallet=borrower_a.address,
                original_filename="loan_agreement_h04.pdf",
                content_type="application/pdf",
            ),
            iterations,
        )
        encrypted_pdf_bytes = enc_envelope.to_json_bytes()

        # Stage 4: IPFS Upload (CIDv1 + local_store pin)
        upload_pdf_stats, upload_pdf_res = _measure_ms(
            lambda: ipfs_client.upload_bytes(
                encrypted_pdf_bytes, filename="loan_agreement_h04.encrypted.json"
            ),
            iterations,
        )

        # Stage 5: Full End-to-End PDF -> SHA-256 -> AES-256-GCM -> IPFS Upload (Gateway)
        def _e2e_pdf_upload() -> Any:
            raw_pdf = render_loan_agreement_pdf(agreement_payload)
            _ = sha256_bytes(raw_pdf)
            _, acl, _ = gateway.upload_document(
                raw_pdf,
                document_type=DocumentType.LOAN_AGREEMENT,
                owner_wallet=borrower_a.address,
                content_type="application/pdf",
                filename="loan_agreement_h04_e2e.pdf",
            )
            return acl

        e2e_pdf_upload_stats, e2e_pdf_meta = _measure_ms(_e2e_pdf_upload, iterations)

        # Credit Report (PRIVATE AES-256-GCM) & Audit Logs (PUBLIC)
        upload_credit_stats, credit_tuple = _measure_ms(
            lambda: gateway.upload_document(
                credit_json_bytes,
                document_type=DocumentType.CREDIT_REPORT,
                owner_wallet=borrower_a.address,
                content_type="application/json",
                filename="credit_report_h04.json",
            ),
            iterations,
        )
        credit_meta = credit_tuple[1]

        upload_audit_stats, audit_tuple = _measure_ms(
            lambda: gateway.upload_document(
                audit_json_bytes,
                document_type=DocumentType.AUDIT_LOGS,
                content_type="application/json",
                filename="audit_logs_h04.json",
            ),
            iterations,
        )
        audit_meta = audit_tuple[1]

        # Stage 6: Gateway Retrieve + RBAC + AES-256-GCM Decrypt + SHA-256 Verification
        owner_ctx = AccessContext.for_wallet(borrower_a.address, (Role.BORROWER,))
        guest_ctx = AccessContext.guest()

        def _retrieve_verify_pdf() -> bytes:
            res = gateway.retrieve_authorized_document(e2e_pdf_meta.cid, owner_ctx, metadata=e2e_pdf_meta)
            if sha256_bytes(res.content) != e2e_pdf_meta.plaintext_sha256:
                raise RuntimeError("PDF SHA-256 mismatch during benchmark retrieve")
            return res.content

        retrieve_pdf_stats, _ = _measure_ms(_retrieve_verify_pdf, iterations)

        def _retrieve_verify_credit() -> bytes:
            res = gateway.retrieve_authorized_document(credit_meta.cid, owner_ctx, metadata=credit_meta)
            if sha256_bytes(res.content) != credit_meta.plaintext_sha256:
                raise RuntimeError("Credit Report SHA-256 mismatch during benchmark retrieve")
            return res.content

        retrieve_credit_stats, _ = _measure_ms(_retrieve_verify_credit, iterations)

        def _retrieve_verify_audit() -> bytes:
            res = gateway.retrieve_authorized_document(audit_meta.cid, guest_ctx, metadata=audit_meta)
            if sha256_bytes(res.content) != audit_meta.plaintext_sha256:
                raise RuntimeError("Audit Logs SHA-256 mismatch during benchmark retrieve")
            return res.content

        retrieve_audit_stats, _ = _measure_ms(_retrieve_verify_audit, iterations)

        stages: dict[str, Any] = {
            "pdf_generation_reportlab": {
                **pdf_gen_stats,
                "payload_bytes": len(pdf_bytes),
                "sha256_sample": pdf_sha256,
            },
            "sha256_hashing": {
                **sha256_stats,
                "payload_bytes": len(pdf_bytes),
            },
            "aes_256_gcm_encrypt": {
                **encrypt_stats,
                "plaintext_bytes": len(pdf_bytes),
                "ciphertext_envelope_bytes": len(encrypted_pdf_bytes),
            },
            "ipfs_upload_encrypted_pdf_only": {
                **upload_pdf_stats,
                "payload_bytes": len(encrypted_pdf_bytes),
                "sample_cid": upload_pdf_res.cid,
            },
            "end_to_end_pdf_sha256_encrypt_upload": {
                **e2e_pdf_upload_stats,
                "plaintext_bytes": len(pdf_bytes),
                "sample_cid": e2e_pdf_meta.cid,
            },
            "ipfs_upload_credit_report_encrypted": {
                **upload_credit_stats,
                "plaintext_bytes": len(credit_json_bytes),
                "sample_cid": credit_meta.cid,
            },
            "ipfs_upload_audit_logs_public": {
                **upload_audit_stats,
                "plaintext_bytes": len(audit_json_bytes),
                "sample_cid": audit_meta.cid,
            },
            "gateway_retrieve_decrypt_verify_pdf": {
                **retrieve_pdf_stats,
                "plaintext_bytes": len(pdf_bytes),
            },
            "gateway_retrieve_decrypt_verify_credit_report": {
                **retrieve_credit_stats,
                "plaintext_bytes": len(credit_json_bytes),
            },
            "gateway_retrieve_verify_audit_logs_public": {
                **retrieve_audit_stats,
                "plaintext_bytes": len(audit_json_bytes),
            },
        }

        # Stage 7: FastAPI HTTP Retrieve Path (exact UI endpoint L04/L05 calls)
        http_api_bench: dict[str, Any] = {"enabled": False}
        if include_http_api and w3 is not None:
            from fastapi.testclient import TestClient

            manifest, contracts = deploy_bundle(
                w3,
                admin,
                network_name="localhost",
                chain_id=CHAIN_LOCAL,
                explorer_url="http://127.0.0.1:8545",
            )
            reg_path = tmp_dir / "contracts.json"
            write_json_atomic(reg_path, {"local": registry_network(manifest)})
            web3_service = Web3Service(
                network_name="local",
                w3=w3,
                app_settings=load_settings(),
                contracts_config_path=reg_path,
            )

            # Seed CollateralNFT #1 for Borrower A so AgreementGeneratorService runs live on-chain
            myusdt = contracts["MyUSDT"]
            nft = contracts["CollateralNFT"]
            pool = contracts["LendingPool"]
            transact(w3, admin, myusdt, "faucet", lender_a.address, ONE_THOUSAND_WAD)
            transact(w3, lender_a, myusdt, "approve", pool.address, ONE_THOUSAND_WAD)
            transact(w3, lender_a, pool, "depositLender", ONE_THOUSAND_WAD)
            transact(
                w3,
                admin,
                nft,
                "mintCollateral",
                borrower_a.address,
                ONE_THOUSAND_WAD,
                "ipfs://h04-http-bench-nft",
            )
            transact(w3, borrower_a, nft, "approve", pool.address, 1)
            transact(w3, borrower_a, pool, "depositCollateral", 1, True)

            agreement_service = AgreementGeneratorService(
                web3_service,
                binding_store_path=tmp_dir / "agreements.json",
                gateway=gateway,
            )
            credit_audit_service = CreditAndAuditIPFSService(
                web3_service,
                gateway=gateway,
                agreement_generator=agreement_service,
                metadata_store_path=tmp_dir / "credit_audit.json",
            )
            auth_manager = WalletAuthManager(
                "h04-benchmark-ephemeral-signing-secret-at-least-32-bytes",
                domain="localhost",
                allowed_chain_ids=(CHAIN_LOCAL,),
                admin_wallets=(admin.address,),
                lender_wallets=(lender_a.address,),
            )

            app = create_app()
            app.state.auth_manager = auth_manager
            app.state.web3_service = web3_service
            app.state.agreement_generator = agreement_service
            app.state.credit_audit_service = credit_audit_service

            with TestClient(app) as client:
                borrower_headers = _login_test_client(client, borrower_a)
                lender_headers = _login_test_client(client, lender_a)
                admin_headers = _login_test_client(client, admin)

                # Create real agreement PDF via HTTP endpoint (exact L05 pre-borrow path)
                create_pdf_stats, create_resp = _measure_ms(
                    lambda: client.post(
                        "/api/ipfs/create-agreement",
                        headers=borrower_headers,
                        json={
                            "principal_wad": str(FIVE_HUNDRED_WAD),
                            "asset_description": "CollateralNFT #1 - H04 Benchmark",
                        },
                    ),
                    iterations,
                )
                if create_resp.status_code != 200:
                    raise RuntimeError(f"HTTP create-agreement failed: {create_resp.text}")
                created_cid = create_resp.json()["cid"]
                expected_sha = create_resp.json()["pdf_plaintext_sha256"]

                # Create public Audit Logs via HTTP endpoint
                audit_resp = client.post(
                    "/api/ipfs/audit-logs",
                    headers=admin_headers,
                    json={"seed_simulated_months": 6},
                )
                if audit_resp.status_code != 200:
                    raise RuntimeError(f"HTTP audit-logs failed: {audit_resp.text}")
                audit_cid = audit_resp.json()["json"]["cid"]

                def _http_retrieve_owner_pdf() -> None:
                    r = client.get(
                        f"/api/ipfs/documents/{created_cid}/retrieve",
                        headers=borrower_headers,
                    )
                    if r.status_code != 200 or sha256_bytes(r.content) != expected_sha:
                        raise RuntimeError(f"Owner HTTP PDF retrieve failed: {r.status_code}")

                def _http_retrieve_lender_403() -> None:
                    r = client.get(
                        f"/api/ipfs/documents/{created_cid}/retrieve",
                        headers=lender_headers,
                    )
                    if r.status_code != 403:
                        raise RuntimeError(f"Expected 403 for unauthorized lender, got {r.status_code}")

                def _http_retrieve_audit_public() -> None:
                    r = client.get(f"/api/ipfs/documents/{audit_cid}/retrieve")
                    if r.status_code != 200:
                        raise RuntimeError(f"Public Audit Logs retrieve failed: {r.status_code}")

                http_pdf_owner_stats, _ = _measure_ms(_http_retrieve_owner_pdf, iterations)
                http_pdf_403_stats, _ = _measure_ms(_http_retrieve_lender_403, iterations)
                http_audit_stats, _ = _measure_ms(_http_retrieve_audit_public, iterations)

                http_api_bench = {
                    "enabled": True,
                    "endpoint_create_agreement": "POST /api/ipfs/create-agreement",
                    "endpoint_retrieve": "GET /api/ipfs/documents/{cid}/retrieve",
                    "create_agreement_http_200": {
                        **create_pdf_stats,
                        "sample_cid": created_cid,
                    },
                    "retrieve_pdf_owner_http_200": http_pdf_owner_stats,
                    "retrieve_pdf_unauthorized_lender_http_403": http_pdf_403_stats,
                    "retrieve_audit_logs_public_http_200": http_audit_stats,
                }

        kubo_url = os.getenv("IPFS_KUBO_API_URL", "http://127.0.0.1:5001").strip()
        kubo_probe = _probe_live_kubo(kubo_url, encrypted_pdf_bytes, min(iterations, 5))

    return {
        "timer": "time.perf_counter()",
        "storage_mode_primary": "local_store (CIDv1 raw-leaves, AES-256-GCM, offline-reproducible)",
        "iterations_per_stage": iterations,
        "stages": stages,
        "fastapi_ui_http_path": http_api_bench,
        "live_kubo_probe": kubo_probe,
    }


# ==============================================================================
# 4. HIGH-CONTRAST PUBLICATION-GRADE BENCHMARK CHARTS (PILLOW PNG)
# ==============================================================================


def _load_font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for path_str in candidates:
        if Path(path_str).is_file():
            try:
                return ImageFont.truetype(path_str, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _draw_gas_chart(results: Mapping[str, Any], out_path: Path) -> None:
    local_ops = results["local_gas_benchmark"]["core_operations"]
    sepolia_ops = {
        row["operation"]: row
        for row in results.get("sepolia_receipt_benchmark", {}).get("core_smoke_operations", [])
        if row.get("receipt_verified_live") and row.get("gas_used")
    }
    sepolia_alias = {
        "depositLender": "depositLender",
        "depositCollateral (NFT)": "depositCollateral",
        "borrow": "borrow",
        "repay": "repay",
    }

    width, height = 1280, 760
    img = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(img)

    f_title = _load_font(26, bold=True)
    f_sub = _load_font(15, bold=False)
    f_label = _load_font(16, bold=True)
    f_val = _load_font(14, bold=True)
    f_axis = _load_font(13, bold=False)
    f_footer = _load_font(13, bold=False)

    # Header bar
    draw.rectangle([0, 0, width, 96], fill="#122B50")
    draw.text(
        (36, 18),
        "Hình 1: Benchmark Chi phí Gas (gasUsed) theo từng Nghiệp vụ Smart Contract",
        fill="#FFFFFF",
        font=f_title,
    )
    draw.text(
        (36, 58),
        "Đơn vị: gas | Nguồn: txReceipt thực tế trên Local Hardhat (31337, paris) & Ethereum Sepolia (11155111)",
        fill="#CBD5E1",
        font=f_sub,
    )

    # Legend
    leg_y = 114
    draw.rectangle([36, leg_y, 58, leg_y + 18], fill="#245BD6")
    draw.text((68, leg_y - 1), "Local Hardhat (Chain ID 31337, solc 0.8.24 / paris)", fill="#0F172A", font=f_sub)
    draw.rectangle([520, leg_y, 542, leg_y + 18], fill="#0F766E")
    draw.text((552, leg_y - 1), "Sepolia Testnet (Chain ID 11155111, live txReceipt)", fill="#0F172A", font=f_sub)

    chart_left = 290
    chart_right = 1140
    chart_top = 158
    chart_bottom = 682
    chart_w = chart_right - chart_left

    max_gas = max(
        [int(item["gas_used"]) for item in local_ops]
        + [int(row["gas_used"]) for row in sepolia_ops.values()]
        + [1]
    )
    # Round axis ceiling cleanly
    step = 250_000 if max_gas > 600_000 else 100_000
    axis_max = int(math.ceil(max_gas / step) * step)

    # Vertical grid lines
    ticks = 5
    for i in range(ticks + 1):
        val = int(axis_max * i / ticks)
        x = chart_left + int(chart_w * i / ticks)
        draw.line([(x, chart_top), (x, chart_bottom)], fill="#E2E8F0", width=1)
        tick_text = f"{val:,}"
        bbox = draw.textbbox((0, 0), tick_text, font=f_axis)
        tw = bbox[2] - bbox[0]
        draw.text((x - tw // 2, chart_bottom + 8), tick_text, fill="#475569", font=f_axis)

    draw.line([(chart_left, chart_top), (chart_left, chart_bottom)], fill="#334155", width=2)
    draw.line([(chart_left, chart_bottom), (chart_right, chart_bottom)], fill="#334155", width=2)

    n = len(local_ops)
    row_h = (chart_bottom - chart_top) / max(n, 1)

    for idx, item in enumerate(local_ops):
        op_name = item["operation"]
        local_gas = int(item["gas_used"])
        sep_key = sepolia_alias.get(op_name)
        sep_gas = int(sepolia_ops[sep_key]["gas_used"]) if sep_key and sep_key in sepolia_ops else None

        y_mid = int(chart_top + (idx + 0.5) * row_h)
        # Operation label
        lbl_bbox = draw.textbbox((0, 0), op_name, font=f_label)
        lbl_h = lbl_bbox[3] - lbl_bbox[1]
        draw.text((36, y_mid - lbl_h // 2), op_name, fill="#0F172A", font=f_label)

        if sep_gas is not None:
            bar_h = max(14, int(row_h * 0.30))
            # Local bar (top)
            w_loc = max(4, int((local_gas / axis_max) * chart_w))
            y1_loc = y_mid - bar_h - 2
            draw.rounded_rectangle(
                [chart_left, y1_loc, chart_left + w_loc, y1_loc + bar_h],
                radius=4,
                fill="#245BD6",
            )
            draw.text((chart_left + w_loc + 8, y1_loc - 1), f"{local_gas:,} gas", fill="#1E3A8A", font=f_val)

            # Sepolia bar (bottom)
            w_sep = max(4, int((sep_gas / axis_max) * chart_w))
            y1_sep = y_mid + 2
            draw.rounded_rectangle(
                [chart_left, y1_sep, chart_left + w_sep, y1_sep + bar_h],
                radius=4,
                fill="#0F766E",
            )
            draw.text((chart_left + w_sep + 8, y1_sep - 1), f"{sep_gas:,} gas", fill="#115E59", font=f_val)
        else:
            bar_h = max(18, int(row_h * 0.42))
            w_loc = max(4, int((local_gas / axis_max) * chart_w))
            y1 = y_mid - bar_h // 2
            draw.rounded_rectangle(
                [chart_left, y1, chart_left + w_loc, y1 + bar_h],
                radius=4,
                fill="#245BD6",
            )
            draw.text((chart_left + w_loc + 8, y1 + 1), f"{local_gas:,} gas", fill="#1E3A8A", font=f_val)

    draw.text(
        (36, height - 34),
        "IS355.R11 DeFi Lending DApp (H04 - Hùng) | Số liệu trích trực tiếp từ scripts/benchmark_h04.py (không dùng dữ liệu giả).",
        fill="#64748B",
        font=f_footer,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")


def _draw_ipfs_chart(results: Mapping[str, Any], out_path: Path) -> None:
    ipfs_res = results["ipfs_performance_benchmark"]
    stages = ipfs_res["stages"]
    http_res = ipfs_res.get("fastapi_ui_http_path", {})
    n_iter = ipfs_res["iterations_per_stage"]

    rows: list[tuple[str, float, float, str]] = [
        (
            "1. Tạo Loan Agreement PDF (ReportLab)",
            stages["pdf_generation_reportlab"]["avg_ms"],
            stages["pdf_generation_reportlab"]["p95_ms"],
            "#245BD6",
        ),
        (
            "2. Băm toàn vẹn SHA-256 (PDF)",
            stages["sha256_hashing"]["avg_ms"],
            stages["sha256_hashing"]["p95_ms"],
            "#0284C7",
        ),
        (
            "3. Mã hóa AES-256-GCM (HKDF + Nonce)",
            stages["aes_256_gcm_encrypt"]["avg_ms"],
            stages["aes_256_gcm_encrypt"]["p95_ms"],
            "#7C3AED",
        ),
        (
            "4. Đẩy lên IPFS Upload (CIDv1, PDF mã hóa)",
            stages["ipfs_upload_encrypted_pdf_only"]["avg_ms"],
            stages["ipfs_upload_encrypted_pdf_only"]["p95_ms"],
            "#0F766E",
        ),
        (
            "5. Trọn chu trình PDF → Hash → Mã hóa → CID",
            stages["end_to_end_pdf_sha256_encrypt_upload"]["avg_ms"],
            stages["end_to_end_pdf_sha256_encrypt_upload"]["p95_ms"],
            "#122B50",
        ),
        (
            "6. Gateway Retrieve + Giải mã + Xác minh PDF",
            stages["gateway_retrieve_decrypt_verify_pdf"]["avg_ms"],
            stages["gateway_retrieve_decrypt_verify_pdf"]["p95_ms"],
            "#0D9488",
        ),
        (
            "7. Credit Report JSON (Mã hóa + Upload)",
            stages["ipfs_upload_credit_report_encrypted"]["avg_ms"],
            stages["ipfs_upload_credit_report_encrypted"]["p95_ms"],
            "#D97706",
        ),
        (
            "8. Audit Logs JSON (Upload PUBLIC)",
            stages["ipfs_upload_audit_logs_public"]["avg_ms"],
            stages["ipfs_upload_audit_logs_public"]["p95_ms"],
            "#059669",
        ),
    ]
    if http_res.get("enabled"):
        rows.append(
            (
                "9. UI HTTP Retrieve PDF (Owner → HTTP 200)",
                http_res["retrieve_pdf_owner_http_200"]["avg_ms"],
                http_res["retrieve_pdf_owner_http_200"]["p95_ms"],
                "#1D4ED8",
            )
        )
        rows.append(
            (
                "10. UI HTTP Retrieve PDF (Lender → RBAC 403)",
                http_res["retrieve_pdf_unauthorized_lender_http_403"]["avg_ms"],
                http_res["retrieve_pdf_unauthorized_lender_http_403"]["p95_ms"],
                "#DC2626",
            )
        )

    width, height = 1280, 760
    img = Image.new("RGB", (width, height), "#FFFFFF")
    draw = ImageDraw.Draw(img)

    f_title = _load_font(25, bold=True)
    f_sub = _load_font(15, bold=False)
    f_label = _load_font(15, bold=True)
    f_val = _load_font(13, bold=True)
    f_axis = _load_font(13, bold=False)
    f_footer = _load_font(13, bold=False)

    draw.rectangle([0, 0, width, 96], fill="#122B50")
    draw.text(
        (36, 18),
        "Hình 2: Benchmark Độ trễ Pipeline IPFS Upload / Retrieve & RBAC (time.perf_counter)",
        fill="#FFFFFF",
        font=f_title,
    )
    draw.text(
        (36, 58),
        f"Đơn vị: mili-giây (ms) | Trung bình (Avg) & P95 trên N = {n_iter} vòng đo lặp thực tế (chế độ local_store + FastAPI)",
        fill="#CBD5E1",
        font=f_sub,
    )

    leg_y = 114
    draw.rectangle([36, leg_y, 58, leg_y + 18], fill="#245BD6")
    draw.text((68, leg_y - 1), "Độ trễ trung bình — Avg (ms)", fill="#0F172A", font=f_sub)
    draw.rectangle([340, leg_y, 362, leg_y + 18], fill="#94A3B8")
    draw.text((372, leg_y - 1), "Phân vị 95% — P95 (ms)", fill="#0F172A", font=f_sub)

    chart_left = 415
    chart_right = 1110
    chart_top = 158
    chart_bottom = 682
    chart_w = chart_right - chart_left

    max_ms = max(max(avg, p95) for _, avg, p95, _ in rows)
    axis_max = max(5.0, math.ceil(max_ms / 5.0) * 5.0)

    ticks = 5
    for i in range(ticks + 1):
        val = axis_max * i / ticks
        x = chart_left + int(chart_w * i / ticks)
        draw.line([(x, chart_top), (x, chart_bottom)], fill="#E2E8F0", width=1)
        tick_text = f"{val:.1f} ms"
        bbox = draw.textbbox((0, 0), tick_text, font=f_axis)
        tw = bbox[2] - bbox[0]
        draw.text((x - tw // 2, chart_bottom + 8), tick_text, fill="#475569", font=f_axis)

    draw.line([(chart_left, chart_top), (chart_left, chart_bottom)], fill="#334155", width=2)
    draw.line([(chart_left, chart_bottom), (chart_right, chart_bottom)], fill="#334155", width=2)

    row_h = (chart_bottom - chart_top) / len(rows)
    for idx, (label, avg_ms, p95_ms, color) in enumerate(rows):
        y_mid = int(chart_top + (idx + 0.5) * row_h)
        lbl_bbox = draw.textbbox((0, 0), label, font=f_label)
        lbl_h = lbl_bbox[3] - lbl_bbox[1]
        draw.text((32, y_mid - lbl_h // 2), label, fill="#0F172A", font=f_label)

        bar_h = max(14, int(row_h * 0.44))
        y1 = y_mid - bar_h // 2

        w_p95 = max(3, int((p95_ms / axis_max) * chart_w))
        w_avg = max(3, int((avg_ms / axis_max) * chart_w))

        # Background P95 bar
        draw.rounded_rectangle(
            [chart_left, y1, chart_left + w_p95, y1 + bar_h],
            radius=4,
            fill="#CBD5E1",
        )
        # Foreground Avg bar
        draw.rounded_rectangle(
            [chart_left, y1, chart_left + w_avg, y1 + bar_h],
            radius=4,
            fill=color,
        )
        draw.text(
            (chart_left + max(w_avg, w_p95) + 8, y1 + 2),
            f"avg {avg_ms:.2f} ms | p95 {p95_ms:.2f} ms",
            fill="#0F172A",
            font=f_val,
        )

    draw.text(
        (36, height - 34),
        "IS355.R11 DeFi Lending DApp (H04 - Hùng) | Đo bằng time.perf_counter() trên pipeline H03/Q03/Q04/Q05 thật.",
        fill="#64748B",
        font=f_footer,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")


def generate_benchmark_charts(results: Mapping[str, Any], charts_dir: Path) -> list[str]:
    """Generate both PNG benchmark charts and return their repo-relative POSIX paths."""
    charts_dir.mkdir(parents=True, exist_ok=True)
    gas_chart = charts_dir / "h04_gas_benchmark.png"
    ipfs_chart = charts_dir / "h04_ipfs_latency_benchmark.png"
    _draw_gas_chart(results, gas_chart)
    _draw_ipfs_chart(results, ipfs_chart)

    out_paths: list[str] = []
    for path in (gas_chart, ipfs_chart):
        try:
            out_paths.append(path.resolve().relative_to(PROJECT_ROOT.resolve()).as_posix())
        except ValueError:
            out_paths.append(path.name)
    return out_paths


# ==============================================================================
# 5. FULL ORCHESTRATOR & CLI ENTRY POINT
# ==============================================================================


def run_h04_benchmark(
    w3: Web3,
    *,
    iterations: int = 10,
    verify_sepolia_rpc: bool = False,
    sepolia_manifest_path: Path | None = None,
    sepolia_rpc_url: str | None = None,
    include_http_api: bool = True,
    charts_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute complete H04 Gas + Sepolia Receipt + IPFS Latency benchmarks."""
    local_gas = benchmark_local_gas(w3)
    sepolia_receipts = benchmark_sepolia_receipts(
        sepolia_manifest_path=sepolia_manifest_path,
        verify_live_rpc=verify_sepolia_rpc,
        sepolia_rpc_url=sepolia_rpc_url,
    )
    ipfs_perf = benchmark_ipfs_performance(
        w3=w3,
        iterations=iterations,
        include_http_api=include_http_api,
    )

    results: dict[str, Any] = {
        "task": "H04",
        "owner": "Hung",
        "executed_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "local_gas_benchmark": local_gas,
        "sepolia_receipt_benchmark": sepolia_receipts,
        "ipfs_performance_benchmark": ipfs_perf,
        "generated_charts": [],
    }
    if charts_dir is not None:
        results["generated_charts"] = generate_benchmark_charts(results, charts_dir)
    return results


def _print_summary(results: Mapping[str, Any]) -> None:
    print("=" * 80)
    print("H04 - BENCHMARK CHI PHI GAS SMART CONTRACT & HIEU NANG IPFS (HUNG - GD5)")
    print("=" * 80)
    local_gas = results["local_gas_benchmark"]
    print(f"[LOCAL HARDHAT 31337] Tong gas deploy 7 contracts: {local_gas['total_deployment_gas']:,} gas")
    for op in local_gas["core_operations"]:
        print(
            f"  - {op['operation']:<28} | gasUsed={op['gas_used']:>8,} "
            f"| @1Gwei={op['reference_fees_eth']['1_gwei_eth']} ETH "
            f"| tx={op['tx_hash'][:18]}..."
        )
    print(
        f"  => Tong gas 5 tx chinh kich ban 4 buoc: {local_gas['standard_4_step_core_gas_total']:,} gas"
    )

    sep = results["sepolia_receipt_benchmark"]
    if sep.get("available"):
        print(
            f"[SEPOLIA 11155111 - READ ONLY] connected={sep.get('live_connected')} | "
            f"block={sep.get('latest_block')} | "
            f"7/7 deploy receipts={sep.get('all_7_deploy_receipts_verified_live')} | "
            f"4/4 smoke receipts={sep.get('all_4_smoke_receipts_verified_live')}"
        )
        for op in sep.get("core_smoke_operations", []):
            if op.get("receipt_verified_live"):
                print(
                    f"  - {op['operation']:<20} | gasUsed={op['gas_used']:>10,} "
                    f"| gasPrice={op['effective_gas_price_gwei']:.6f} Gwei "
                    f"| fee={op['actual_tx_fee_eth']} ETH"
                )

    ipfs_res = results["ipfs_performance_benchmark"]
    stages = ipfs_res["stages"]
    print(f"[IPFS PIPELINE - N={ipfs_res['iterations_per_stage']} iterations (time.perf_counter)]")
    for key in (
        "pdf_generation_reportlab",
        "sha256_hashing",
        "aes_256_gcm_encrypt",
        "ipfs_upload_encrypted_pdf_only",
        "end_to_end_pdf_sha256_encrypt_upload",
        "gateway_retrieve_decrypt_verify_pdf",
    ):
        s = stages[key]
        print(f"  - {key:<40} | avg={s['avg_ms']:>7.3f} ms | p95={s['p95_ms']:>7.3f} ms")

    http_res = ipfs_res.get("fastapi_ui_http_path", {})
    if http_res.get("enabled"):
        print(
            f"  - UI HTTP Retrieve Owner (200)          | avg={http_res['retrieve_pdf_owner_http_200']['avg_ms']:>7.3f} ms "
            f"| p95={http_res['retrieve_pdf_owner_http_200']['p95_ms']:>7.3f} ms"
        )
        print(
            f"  - UI HTTP Retrieve Lender (403 RBAC)    | avg={http_res['retrieve_pdf_unauthorized_lender_http_403']['avg_ms']:>7.3f} ms "
            f"| p95={http_res['retrieve_pdf_unauthorized_lender_http_403']['p95_ms']:>7.3f} ms"
        )
    if results.get("generated_charts"):
        print(f"[CHARTS] Generated: {', '.join(results['generated_charts'])}")
    print("=" * 80)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")

    parser = argparse.ArgumentParser(
        description="H04 Smart Contract Gas & IPFS Performance Benchmark Runner."
    )
    parser.add_argument(
        "--rpc-url",
        default=None,
        help="Local Hardhat JSON-RPC URL (default: LOCAL_RPC_URL or http://127.0.0.1:8545).",
    )
    parser.add_argument(
        "--iterations",
        type=int,
        default=10,
        help="Number of timed iterations per IPFS stage (default: 10).",
    )
    parser.add_argument(
        "--verify-sepolia-rpc",
        action="store_true",
        help="Fetch live read-only Sepolia transaction receipts (gasUsed & effectiveGasPrice).",
    )
    parser.add_argument(
        "--skip-http-api",
        action="store_true",
        help="Skip FastAPI TestClient HTTP retrieve benchmark.",
    )
    parser.add_argument(
        "--output-json",
        default=None,
        help="Output path for JSON benchmark report.",
    )
    parser.add_argument(
        "--charts-dir",
        default=None,
        help="Optional directory to output PNG benchmark charts.",
    )
    args = parser.parse_args()

    load_dotenv(PROJECT_ROOT / ".env")
    rpc_url = (args.rpc_url or os.getenv("LOCAL_RPC_URL", "http://127.0.0.1:8545")).strip()
    w3 = Web3(HTTPProvider(rpc_url, request_kwargs={"timeout": 15}))
    if not w3.is_connected():
        print(
            f"[H04 ERROR] Khong ket noi duoc Hardhat local RPC tai {rpc_url}. "
            "Hay chay `npm run node` truoc khi chay benchmark.",
            file=sys.stderr,
        )
        return 1

    try:
        results = run_h04_benchmark(
            w3,
            iterations=args.iterations,
            verify_sepolia_rpc=args.verify_sepolia_rpc,
            include_http_api=not args.skip_http_api,
            charts_dir=Path(args.charts_dir) if args.charts_dir else None,
        )
    except Exception as exc:
        print(f"[H04 ERROR] {exc}", file=sys.stderr)
        return 1

    _print_summary(results)
    if args.output_json:
        out_path = Path(args.output_json)
        write_json_atomic(out_path, results)
        print(f"Da luu ket qua benchmark H04 tai: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
