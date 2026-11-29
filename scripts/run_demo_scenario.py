"""HI06 Automated 4-Step Standard Demo & Extended Rubric Scenario Runner.

Executes the full on-chain DeFi Lending DApp demo scenario on Local Hardhat (Chain ID 31337):
  - Step 1: Lender A deposits 1,000 MyUSDT into LendingPool (mints LendingPositionNFT #1).
  - Step 2: Borrower A locks CollateralNFT #1 (1,000 MyUSDT valuation -> CollateralReceiptNFT #1),
            generates encrypted Loan Agreement PDF via Q03 -> SHA-256 -> IPFS CID,
            and borrows 500 MyUSDT (mints 500 DebtToken, binds CID <-> Loan <-> txHash, verifies RBAC).
  - Step 3: Fast-forwards local EVM time (default 60 days), verifies real timestamp interest accrual,
            and Borrower A repays principal + accrued interest -> unlocks CollateralNFT #1 & settles receipt.
  - Step 4: Lender A withdraws 1,000 MyUSDT principal + accrued interest from LendingPool.

Optionally (enabled by default) also verifies extended 9+ Rubric scenarios:
  - Security & access-control constraints (LTV > 70%, withdraw > available liquidity,
    unauthorized mint/burn/oracle updates, premature liquidation when HF >= 1.0).
  - LendingPositionNFT transfer (Lender A -> Lender B) moving principal + interest withdrawal rights.
  - Mock Oracle 40% price drop (HF < 1.0) followed by explicit Liquidator `liquidate()` recovery.

Strictly refuses to run demo mutations on non-local chains (such as Sepolia 11155111).
Sepolia testnet evidence is summarized separately from `deployments/sepolia.json` (and optional
read-only RPC verification via `--verify-sepolia-rpc`).
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping
from urllib.parse import urlparse

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv
from web3 import HTTPProvider, Web3
from web3.logs import DISCARD

from backend.config import constants
from backend.config.errors import DecodedContractError, decode_contract_error
from backend.config.settings import load_settings
from backend.services.agreement_generator import AgreementGeneratorService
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
from src.ipfs.cid_utils import sha256_bytes
from src.ipfs.encryption import DocumentEncryptor
from src.ipfs.ipfs_client import IPFSClient, IPFSConfig
from src.ipfs.rbac import AccessContext, AccessDeniedError, AuthorizedIPFSGateway, Role

WAD = constants.WAD
ONE_THOUSAND_WAD = 1_000 * WAD
FIVE_HUNDRED_WAD = 500 * WAD
REPAY_BUFFER_WAD = 250 * WAD


class DemoScenarioError(RuntimeError):
    """Raised when an expected positive demo step or invariant fails."""


def _wad_str(value: int) -> str:
    return constants.wad_to_decimal_str(int(value), precision=6)


def _record_tx(
    ledger: list[dict[str, Any]],
    *,
    step: str,
    action: str,
    receipt: Mapping[str, Any],
) -> dict[str, Any]:
    tx_hash = Web3.to_hex(receipt["transactionHash"])
    entry = {
        "step": step,
        "action": action,
        "tx_hash": tx_hash,
        "block_number": int(receipt["blockNumber"]),
        "gas_used": int(receipt["gasUsed"]),
        "status": int(receipt["status"]),
    }
    ledger.append(entry)
    return entry


def _expect_revert(
    label: str,
    expected_code: str,
    fn: Callable[[], Any],
) -> dict[str, Any]:
    """Execute a negative-path contract call and assert it reverts with the expected HI03 code."""
    try:
        fn()
    except Exception as exc:
        decoded: DecodedContractError = decode_contract_error(exc)
        if decoded.code != expected_code:
            raise DemoScenarioError(
                f"Negative check '{label}' reverted with {decoded.code!r}, expected {expected_code!r}: "
                f"{decoded.message_vi}"
            ) from exc
        return {
            "check": label,
            "expected_code": expected_code,
            "decoded_code": decoded.code,
            "selector": decoded.selector,
            "http_status": decoded.http_status,
            "message_vi": decoded.message_vi,
            "passed": True,
        }
    raise DemoScenarioError(
        f"Negative check '{label}' unexpectedly SUCCEEDED instead of reverting with {expected_code!r}."
    )


def _estimate_or_call_revert(
    w3: Web3,
    account: Any,
    contract: Any,
    function_name: str,
    *args: Any,
) -> None:
    """Invoke a write method via eth_call from `account` so expected reverts surface deterministically."""
    fn = getattr(contract.functions, function_name)(*args)
    fn.call({"from": account.address})
    # Fallback: if eth_call somehow did not revert, attempt real transaction so caller fails loudly.
    transact(w3, account, contract, function_name, *args)


def _resolve_ipfs_gateway(
    *,
    ipfs_mode: str,
    ipfs_store_dir: Path,
    aes_key_hex: str | None,
) -> AuthorizedIPFSGateway:
    raw_key = (aes_key_hex or os.getenv("DOCUMENT_AES_KEY_HEX", "")).strip()
    if raw_key:
        encryptor = DocumentEncryptor.from_hex_key(raw_key, key_id="hi06-env-key")
    else:
        # Ephemeral random AES-256 key strictly for local demo execution when .env omits one.
        encryptor = DocumentEncryptor.from_hex_key(
            secrets.token_hex(32), key_id="hi06-ephemeral-local"
        )

    if ipfs_mode == "local_store":
        cfg = IPFSConfig(
            provider="local_store",
            local_store_dir=ipfs_store_dir,
            enable_local_fallback=True,
            mirror_pins_to_local_store=True,
        )
    else:
        env_cfg = IPFSConfig.from_env(local_store_dir=ipfs_store_dir)
        cfg = env_cfg
    return AuthorizedIPFSGateway(IPFSClient(cfg), encryptor)


def load_sepolia_evidence(
    *,
    sepolia_manifest_path: Path | None = None,
    verify_live_rpc: bool = False,
    sepolia_rpc_url: str | None = None,
) -> dict[str, Any]:
    """Summarize checked-in Sepolia testnet deployment & smoke-test evidence (read-only)."""
    manifest_path = sepolia_manifest_path or (PROJECT_ROOT / "deployments" / "sepolia.json")
    if not manifest_path.exists():
        return {
            "environment": "SEPOLIA_TESTNET_EVIDENCE",
            "available": False,
            "reason": f"Manifest not found: {manifest_path}",
        }

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    contracts_map = manifest.get("contracts", {})
    contracts_summary: dict[str, dict[str, Any]] = {}
    for name in CONTRACT_NAMES:
        entry = contracts_map.get(name, {})
        contracts_summary[name] = {
            "address": entry.get("address"),
            "tx_hash": entry.get("txHash"),
            "block_number": entry.get("blockNumber"),
            "explorer_url": entry.get("explorerUrl"),
            "status": entry.get("status"),
        }

    smoke_txs = manifest.get("smokeTestTransactions", [])
    core_actions = ("depositLender", "depositCollateral", "borrow", "repay")
    core_smoke_map = {
        row["action"]: {
            "tx_hash": row["txHash"],
            "block_number": row["blockNumber"],
            "explorer_url": row["explorerUrl"],
            "status": row["status"],
        }
        for row in smoke_txs
        if row.get("action") in core_actions
    }

    screenshots_dir = PROJECT_ROOT / "reports" / "Quan" / "screenshots"
    sepolia_screenshots = sorted(
        p.name for p in screenshots_dir.glob("sepolia_*.png")
    ) if screenshots_dir.exists() else []

    evidence: dict[str, Any] = {
        "environment": "SEPOLIA_TESTNET_EVIDENCE",
        "available": True,
        "chain_id": int(manifest.get("chainId", CHAIN_SEPOLIA)),
        "explorer_url": manifest.get("explorerUrl", "https://sepolia.etherscan.io"),
        "deployed_at": manifest.get("deployedAt"),
        "deployer": manifest.get("deployer", {}).get("address"),
        "all_7_contracts_deployed": all(
            bool(contracts_summary[name]["address"] and contracts_summary[name]["tx_hash"])
            for name in CONTRACT_NAMES
        ),
        "contracts": contracts_summary,
        "core_smoke_transactions": core_smoke_map,
        "all_4_core_smoke_txs_succeeded": all(
            action in core_smoke_map and int(core_smoke_map[action]["status"]) == 1
            for action in core_actions
        ),
        "smoke_test_verified_state": manifest.get("smokeTestVerifiedState", {}),
        "etherscan_screenshots": sepolia_screenshots,
    }

    if verify_live_rpc:
        rpc_url = (
            sepolia_rpc_url
            or os.getenv("SEPOLIA_RPC_URL", "https://ethereum-sepolia-rpc.publicnode.com")
        ).strip()
        parsed_rpc = urlparse(rpc_url)
        rpc_host = f"{parsed_rpc.scheme}://{parsed_rpc.hostname}" if parsed_rpc.hostname else "redacted"
        if parsed_rpc.port is not None:
            rpc_host = f"{rpc_host}:{parsed_rpc.port}"
        sepolia_w3 = Web3(HTTPProvider(rpc_url, request_kwargs={"timeout": 15}))
        live_check: dict[str, Any] = {
            "rpc_host": rpc_host,
            "connected": False,
        }
        if sepolia_w3.is_connected():
            live_chain_id = int(sepolia_w3.eth.chain_id)
            bytecode_checks = {}
            for name in CONTRACT_NAMES:
                addr = contracts_summary[name]["address"]
                code = sepolia_w3.eth.get_code(Web3.to_checksum_address(addr))
                bytecode_checks[name] = len(code) > 0
            pool_addr = Web3.to_checksum_address(contracts_summary["LendingPool"]["address"])
            pool_abi = json.loads(
                (PROJECT_ROOT / "deployments" / "abi" / "LendingPool.json").read_text(
                    encoding="utf-8"
                )
            )["abi"]
            pool_contract = sepolia_w3.eth.contract(address=pool_addr, abi=pool_abi)
            pool_info = pool_contract.functions.getPoolInfo().call()
            avail_liq = int(pool_contract.functions.getAvailableLiquidity().call())
            smoke_receipt_checks: dict[str, Any] = {}
            receipt_clients: list[tuple[str, Web3]] = [(rpc_host, sepolia_w3)]
            fallback_receipt_url = "https://1rpc.io/sepolia"
            if rpc_url != fallback_receipt_url:
                receipt_clients.append(
                    (
                        "https://1rpc.io",
                        Web3(HTTPProvider(fallback_receipt_url, request_kwargs={"timeout": 15})),
                    )
                )
            for action in core_actions:
                row = core_smoke_map.get(action)
                if not row or not row.get("tx_hash"):
                    continue
                rcpt = None
                receipt_source_host = None
                for client_host, client_w3 in receipt_clients:
                    try:
                        rcpt = client_w3.eth.get_transaction_receipt(row["tx_hash"])
                        receipt_source_host = client_host
                        break
                    except Exception:
                        continue
                if rcpt is not None:
                    smoke_receipt_checks[action] = {
                        "tx_hash": row["tx_hash"],
                        "status": int(rcpt["status"]),
                        "block_number": int(rcpt["blockNumber"]),
                        "gas_used": int(rcpt["gasUsed"]),
                        "to": Web3.to_checksum_address(rcpt["to"]) if rcpt.get("to") else None,
                        "logs_count": len(rcpt.get("logs", [])),
                        "verified_via_rpc_host": receipt_source_host,
                    }
                else:
                    smoke_receipt_checks[action] = {
                        "tx_hash": row["tx_hash"],
                        "status": None,
                        "note": "Receipt not returned by configured read-only RPCs; verify on Sepolia Etherscan.",
                    }
            live_check.update(
                {
                    "connected": True,
                    "chain_id": live_chain_id,
                    "chain_id_matches": live_chain_id == CHAIN_SEPOLIA,
                    "latest_block": int(sepolia_w3.eth.block_number),
                    "all_7_contracts_have_bytecode": all(bytecode_checks.values()),
                    "bytecode_checks": bytecode_checks,
                    "all_4_core_smoke_receipts_verified": all(
                        action in smoke_receipt_checks
                        and smoke_receipt_checks[action].get("status") == 1
                        and smoke_receipt_checks[action].get("to") == pool_addr
                        for action in core_actions
                    ),
                    "smoke_receipt_checks": smoke_receipt_checks,
                    "live_pool_total_supplied_wad": str(int(pool_info[0])),
                    "live_pool_total_borrowed_wad": str(int(pool_info[1])),
                    "live_pool_available_liquidity_wad": str(avail_liq),
                }
            )
        evidence["live_rpc_read_verification"] = live_check

    return evidence


def run_demo_scenario(
    w3: Web3,
    *,
    fast_forward_days_count: int = 60,
    include_extended: bool = True,
    ipfs_store_dir: Path | None = None,
    binding_store_path: Path | None = None,
    ipfs_mode: str = "env",
    aes_key_hex: str | None = None,
    verify_sepolia_rpc: bool = False,
    sepolia_manifest_path: Path | None = None,
    sepolia_rpc_url: str | None = None,
) -> dict[str, Any]:
    """Run the 100% on-chain HI06 4-step standard demo + extended scenarios on local Hardhat."""
    # Strict local-only guard: fast-forward time & mock Oracle MUST never touch Sepolia/mainnet.
    chain_id = assert_local_demo_chain(w3)
    if (
        isinstance(fast_forward_days_count, bool)
        or not isinstance(fast_forward_days_count, int)
        or fast_forward_days_count <= 0
    ):
        raise ValueError("fast_forward_days_count must be a positive integer.")

    accounts = local_test_accounts()
    admin = accounts[0]["account"]
    lender_a = accounts[1]["account"]
    borrower_a = accounts[2]["account"]
    lender_b = accounts[3]["account"]
    liquidator = accounts[4]["account"]
    borrower_b = accounts[5]["account"]

    demo_tx_ledger: list[dict[str, Any]] = []
    unexpected_errors: list[str] = []

    with tempfile.TemporaryDirectory(prefix="hi06_demo_") as tmp_dir_str:
        tmp_dir = Path(tmp_dir_str)
        effective_ipfs_dir = ipfs_store_dir or (tmp_dir / "ipfs_store")
        effective_binding_path = binding_store_path or (tmp_dir / "agreement_bindings.json")

        # 0. Fresh isolated deployment of all 7 contracts on local Hardhat (does not dirty repo manifests).
        manifest, contracts = deploy_bundle(
            w3,
            admin,
            network_name="localhost",
            chain_id=CHAIN_LOCAL,
            explorer_url="http://127.0.0.1:8545",
        )
        registry_path = tmp_dir / "contracts.json"
        write_json_atomic(registry_path, {"local": registry_network(manifest)})

        app_settings = load_settings()
        web3_service = Web3Service(
            network_name="local",
            w3=w3,
            app_settings=app_settings,
            contracts_config_path=registry_path,
        )
        gateway = _resolve_ipfs_gateway(
            ipfs_mode=ipfs_mode,
            ipfs_store_dir=effective_ipfs_dir,
            aes_key_hex=aes_key_hex,
        )
        agreement_service = AgreementGeneratorService(
            web3_service,
            binding_store_path=effective_binding_path,
            gateway=gateway,
        )

        myusdt = contracts["MyUSDT"]
        collateral_nft = contracts["CollateralNFT"]
        receipt_nft = contracts["CollateralReceiptNFT"]
        debt_token = contracts["DebtToken"]
        position_nft = contracts["LendingPositionNFT"]
        pool = contracts["LendingPool"]
        oracle = contracts["PriceOracle"]

        # Pre-seed demo wallets (faucet MyUSDT + mint CollateralNFT #1 for Borrower A).
        _record_tx(
            demo_tx_ledger,
            step="setup",
            action="faucet_lender_a_1000",
            receipt=transact(w3, admin, myusdt, "faucet", lender_a.address, ONE_THOUSAND_WAD),
        )
        _record_tx(
            demo_tx_ledger,
            step="setup",
            action="faucet_borrower_a_interest_buffer",
            receipt=transact(w3, admin, myusdt, "faucet", borrower_a.address, REPAY_BUFFER_WAD),
        )
        _record_tx(
            demo_tx_ledger,
            step="setup",
            action="mint_collateral_nft_1_for_borrower_a",
            receipt=transact(
                w3,
                admin,
                collateral_nft,
                "mintCollateral",
                borrower_a.address,
                ONE_THOUSAND_WAD,
                "ipfs://hi06-demo-collateral-nft-1",
            ),
        )

        # ======================================================================
        # STEP 1: Lender A deposits 1,000 MyUSDT into Liquidity Pool
        # ======================================================================
        _record_tx(
            demo_tx_ledger,
            step="step_1_lender_deposit",
            action="approve_myusdt_lender_a",
            receipt=transact(w3, lender_a, myusdt, "approve", pool.address, ONE_THOUSAND_WAD),
        )
        deposit_lender_rcpt = transact(w3, lender_a, pool, "depositLender", ONE_THOUSAND_WAD)
        deposit_lender_tx = _record_tx(
            demo_tx_ledger,
            step="step_1_lender_deposit",
            action="depositLender_1000",
            receipt=deposit_lender_rcpt,
        )
        deposit_events = pool.events.LenderDeposited().process_receipt(
            deposit_lender_rcpt, errors=DISCARD
        )
        position_1_id = int(deposit_events[0]["args"]["positionId"])
        pos1_owner = Web3.to_checksum_address(call(position_nft, "ownerOf", position_1_id))
        pool_after_step1 = web3_service.get_pool_info()
        avail_after_step1 = web3_service.get_available_liquidity()
        if (
            position_1_id != 1
            or pos1_owner != Web3.to_checksum_address(lender_a.address)
            or int(pool_after_step1["total_supplied"]["wad"]) != ONE_THOUSAND_WAD
            or int(avail_after_step1["wad"]) != ONE_THOUSAND_WAD
        ):
            raise DemoScenarioError("Step 1 invariant failed: Lender A deposit / Position NFT mismatch.")

        step_1_summary = {
            "lender": lender_a.address,
            "deposit_amount_wad": str(ONE_THOUSAND_WAD),
            "deposit_amount_display": _wad_str(ONE_THOUSAND_WAD),
            "position_id": position_1_id,
            "position_nft_owner": pos1_owner,
            "pool_total_supplied_wad": pool_after_step1["total_supplied"]["wad"],
            "pool_available_liquidity_wad": avail_after_step1["wad"],
            "tx_hash": deposit_lender_tx["tx_hash"],
            "gas_used": deposit_lender_tx["gas_used"],
            "block_number": deposit_lender_tx["block_number"],
        }

        # ======================================================================
        # STEP 2: Borrower A locks CollateralNFT #1 (1,000 MyUSDT) & borrows 500 MyUSDT
        #         with real Q03 Loan Agreement PDF -> SHA-256 -> AES-256-GCM -> IPFS CID
        # ======================================================================
        _record_tx(
            demo_tx_ledger,
            step="step_2_collateral_and_borrow",
            action="approve_collateral_nft_1",
            receipt=transact(w3, borrower_a, collateral_nft, "approve", pool.address, 1),
        )
        deposit_col_rcpt = transact(w3, borrower_a, pool, "depositCollateral", 1, True)
        deposit_col_tx = _record_tx(
            demo_tx_ledger,
            step="step_2_collateral_and_borrow",
            action="depositCollateral_nft_1",
            receipt=deposit_col_rcpt,
        )
        col_events = pool.events.CollateralDeposited().process_receipt(
            deposit_col_rcpt, errors=DISCARD
        )
        receipt_1_id = int(col_events[0]["args"]["receiptTokenId"])
        max_borrow_wad = int(web3_service.get_max_borrowable(borrower_a.address)["wad"])
        if max_borrow_wad != 700 * WAD:
            raise DemoScenarioError(
                f"Expected maxBorrowable == 700 MyUSDT for 1,000 collateral, got {max_borrow_wad}."
            )

        # Generate encrypted pre-borrow PDF agreement on IPFS BEFORE signing borrow() (Q03 invariant)
        agreement_result = agreement_service.create_pre_borrow_agreement(
            borrower_a.address,
            FIVE_HUNDRED_WAD,
            asset_description="CollateralNFT #1 - Tai san so hoa dinh gia 1,000 MyUSDT (HI06 Standard Demo)",
        )
        agreement_cid = str(agreement_result["cid"])
        if agreement_result["tx_hash"] is not None or agreement_result["status"] != "PRE_BORROW_UNSIGNED":
            raise DemoScenarioError("Q03 invariant violated: pre-borrow agreement must not carry a txHash.")

        borrow_rcpt = transact(
            w3, borrower_a, pool, "borrow", FIVE_HUNDRED_WAD, agreement_cid
        )
        borrow_tx = _record_tx(
            demo_tx_ledger,
            step="step_2_collateral_and_borrow",
            action="borrow_500_with_ipfs_cid",
            receipt=borrow_rcpt,
        )

        # Bind confirmed borrow receipt <-> Agreement CID (Q03 post-confirm binding)
        binding_record = agreement_service.bind_loan_transaction(
            agreement_cid,
            loan_id=f"LOAN-LOCAL-{borrower_a.address[:10]}-{borrow_tx['block_number']}",
            borrower_wallet=borrower_a.address,
            transaction_receipt=borrow_rcpt,
            expected_chain_id=CHAIN_LOCAL,
        )

        # Verify RBAC & SHA-256 integrity on retrieved PDF from IPFS
        owner_ctx = AccessContext.for_wallet(
            borrower_a.address, [Role.BORROWER], chain_id=CHAIN_LOCAL
        )
        retrieved_pdf = agreement_service.retrieve_agreement_pdf(agreement_cid, owner_ctx)
        if not retrieved_pdf.startswith(b"%PDF-"):
            raise DemoScenarioError("Retrieved agreement payload is not a valid PDF document.")
        if sha256_bytes(retrieved_pdf) != agreement_result["pdf_plaintext_sha256"]:
            raise DemoScenarioError("Retrieved PDF SHA-256 does not match original pre-borrow hash.")

        other_ctx = AccessContext.for_wallet(
            lender_a.address, [Role.LENDER], chain_id=CHAIN_LOCAL
        )
        unauthorized_http_status = 0
        try:
            agreement_service.retrieve_agreement_pdf(agreement_cid, other_ctx)
        except AccessDeniedError as exc:
            unauthorized_http_status = exc.http_status
        if unauthorized_http_status != 403:
            raise DemoScenarioError(
                f"Expected HTTP 403 when Lender A retrieves Borrower A's private PDF, got {unauthorized_http_status}."
            )

        borrower_debt_after_borrow = int(call(debt_token, "balanceOf", borrower_a.address))
        borrower_risk_step2 = web3_service.get_borrower_risk(borrower_a.address)
        ltv_step2 = web3_service.get_current_ltv_bps(borrower_a.address)
        avail_after_step2 = web3_service.get_available_liquidity()
        loan_pos_step2 = web3_service.get_loan_position(borrower_a.address)

        if (
            borrower_debt_after_borrow != FIVE_HUNDRED_WAD
            or int(avail_after_step2["wad"]) != FIVE_HUNDRED_WAD
            or loan_pos_step2["ipfs_agreement_cid"] != agreement_cid
        ):
            raise DemoScenarioError("Step 2 invariant failed: DebtToken / Pool liquidity / on-chain CID mismatch.")

        step_2_summary = {
            "borrower": borrower_a.address,
            "collateral_nft_id": 1,
            "collateral_receipt_nft_id": receipt_1_id,
            "collateral_valuation_wad": str(ONE_THOUSAND_WAD),
            "max_borrowable_wad": str(max_borrow_wad),
            "borrow_amount_wad": str(FIVE_HUNDRED_WAD),
            "borrow_amount_display": _wad_str(FIVE_HUNDRED_WAD),
            "debt_token_balance_wad": str(borrower_debt_after_borrow),
            "ltv_bps": int(ltv_step2["bps"]),
            "ltv_percent": ltv_step2["percent"],
            "health_factor_wad": borrower_risk_step2["health_factor_wad"],
            "health_factor_display": (
                "INF"
                if borrower_risk_step2["is_infinite"]
                else f"{float(borrower_risk_step2['health_factor']):.4f}"
            ),
            "risk_status": borrower_risk_step2["status"],
            "pool_available_liquidity_wad": avail_after_step2["wad"],
            "agreement": {
                "agreement_id": agreement_result["agreement_id"],
                "cid": agreement_cid,
                "pdf_plaintext_sha256": agreement_result["pdf_plaintext_sha256"],
                "encrypted_ipfs_sha256": agreement_result["encrypted_ipfs_sha256"],
                "pre_borrow_tx_hash": agreement_result["tx_hash"],
                "bound_tx_hash": binding_record.tx_hash,
                "bound_loan_id": binding_record.loan_id,
                "owner_pdf_retrieve_verified": True,
                "unauthorized_lender_retrieve_http_status": unauthorized_http_status,
            },
            "deposit_collateral_tx_hash": deposit_col_tx["tx_hash"],
            "deposit_collateral_gas_used": deposit_col_tx["gas_used"],
            "borrow_tx_hash": borrow_tx["tx_hash"],
            "borrow_gas_used": borrow_tx["gas_used"],
        }

        # Check negative constraints right while Pool has 500 borrowed / 500 available!
        security_checks: list[dict[str, Any]] = []
        if include_extended:
            # (1) Borrowing additional 250 MyUSDT (total 750 > 700 max LTV 70%) MUST revert ExceedsMaxLTV.
            security_checks.append(
                _expect_revert(
                    "borrow_exceeds_70_percent_ltv",
                    "ExceedsMaxLTV",
                    lambda: _estimate_or_call_revert(
                        w3, borrower_a, pool, "borrow", 250 * WAD, agreement_cid
                    ),
                )
            )
            # (2) Lender A trying to withdraw 600 MyUSDT when availableLiquidity == 500 MUST revert.
            security_checks.append(
                _expect_revert(
                    "withdraw_exceeds_real_pool_liquidity",
                    "InsufficientPoolLiquidity",
                    lambda: _estimate_or_call_revert(
                        w3, lender_a, pool, "withdrawLender", position_1_id, 600 * WAD
                    ),
                )
            )
            # (3) Unauthorized non-pool wallet trying to mint DebtToken MUST revert UnauthorizedPool.
            security_checks.append(
                _expect_revert(
                    "unauthorized_debt_token_mint",
                    "UnauthorizedPool",
                    lambda: _estimate_or_call_revert(
                        w3, borrower_a, debt_token, "mint", borrower_a.address, 100 * WAD
                    ),
                )
            )
            # (4) Unauthorized non-pool wallet trying to mint CollateralReceiptNFT MUST revert UnauthorizedPool.
            security_checks.append(
                _expect_revert(
                    "unauthorized_receipt_nft_mint",
                    "UnauthorizedPool",
                    lambda: _estimate_or_call_revert(
                        w3, borrower_a, receipt_nft, "mintReceipt", borrower_a.address, True, 99
                    ),
                )
            )
            # (5) Unauthorized non-owner wallet trying to alter PriceOracle MUST revert OwnableUnauthorizedAccount.
            security_checks.append(
                _expect_revert(
                    "unauthorized_oracle_price_update",
                    "OwnableUnauthorizedAccount",
                    lambda: _estimate_or_call_revert(
                        w3, borrower_a, oracle, "setPriceMultiplierBps", 6000
                    ),
                )
            )
            # (6) Liquidator trying to liquidate safe Borrower A (HF = 1.60 >= 1.0) MUST revert HealthFactorSafe.
            security_checks.append(
                _expect_revert(
                    "premature_liquidation_when_hf_safe",
                    "HealthFactorSafe",
                    lambda: _estimate_or_call_revert(
                        w3, liquidator, pool, "liquidate", borrower_a.address
                    ),
                )
            )

        # ======================================================================
        # STEP 3: Fast-forward time (default 60 days) -> Borrower A repays 500 + interest
        #         -> DebtToken burned to 0, CollateralNFT #1 returned, Receipt settled
        # ======================================================================
        ff_result = fast_forward_days(w3, fast_forward_days_count)
        accrued_before_repay_wad = int(
            web3_service.calculate_accrued_interest(borrower_a.address)["wad"]
        )
        risk_before_repay = web3_service.get_borrower_risk(borrower_a.address)
        total_debt_before_repay = int(risk_before_repay["total_debt"]["wad"])
        if accrued_before_repay_wad <= 0 or total_debt_before_repay <= FIVE_HUNDRED_WAD:
            raise DemoScenarioError("Step 3 invariant failed: no interest accrued after fast-forward.")

        repay_approval_amount = total_debt_before_repay + 50 * WAD
        _record_tx(
            demo_tx_ledger,
            step="step_3_time_travel_and_repay",
            action="approve_myusdt_repay_borrower_a",
            receipt=transact(
                w3, borrower_a, myusdt, "approve", pool.address, repay_approval_amount
            ),
        )
        repay_rcpt = transact(w3, borrower_a, pool, "repay", repay_approval_amount)
        repay_tx = _record_tx(
            demo_tx_ledger,
            step="step_3_time_travel_and_repay",
            action="repay_full_principal_and_interest",
            receipt=repay_rcpt,
        )
        repay_events = pool.events.LoanRepaid().process_receipt(repay_rcpt, errors=DISCARD)
        repay_args = repay_events[0]["args"]
        actual_payment_wad = int(repay_args["amountPaidWad"])
        interest_paid_wad = int(repay_args["interestPaidWad"])
        principal_paid_wad = int(repay_args["principalPaidWad"])
        remaining_debt_wad = int(repay_args["remainingDebtWad"])

        debt_after_repay = int(call(debt_token, "balanceOf", borrower_a.address))
        nft_owner_after_repay = Web3.to_checksum_address(call(collateral_nft, "ownerOf", 1))
        active_receipt_after_repay = int(call(receipt_nft, "activeReceiptOf", borrower_a.address))
        if (
            remaining_debt_wad != 0
            or principal_paid_wad != FIVE_HUNDRED_WAD
            or interest_paid_wad <= 0
            or debt_after_repay != 0
            or nft_owner_after_repay != Web3.to_checksum_address(borrower_a.address)
            or active_receipt_after_repay != 0
        ):
            raise DemoScenarioError("Step 3 invariant failed: full repayment / collateral unlock mismatch.")

        step_3_summary = {
            "fast_forward": ff_result.to_dict(),
            "accrued_interest_preview_wad": str(accrued_before_repay_wad),
            "accrued_interest_preview_display": _wad_str(accrued_before_repay_wad),
            "actual_payment_wad": str(actual_payment_wad),
            "actual_payment_display": _wad_str(actual_payment_wad),
            "principal_paid_wad": str(principal_paid_wad),
            "interest_paid_wad": str(interest_paid_wad),
            "interest_paid_display": _wad_str(interest_paid_wad),
            "remaining_debt_wad": str(remaining_debt_wad),
            "debt_token_balance_after_wad": str(debt_after_repay),
            "collateral_nft_owner_after": nft_owner_after_repay,
            "active_receipt_id_after": active_receipt_after_repay,
            "tx_hash": repay_tx["tx_hash"],
            "gas_used": repay_tx["gas_used"],
        }

        # ======================================================================
        # STEP 4: Lender A withdraws 1,000 MyUSDT principal + accrued interest
        # ======================================================================
        lender_bal_before_withdraw = int(call(myusdt, "balanceOf", lender_a.address))
        claimable_wad = int(web3_service.get_lender_claimable_balance(position_1_id)["wad"])
        earned_interest_wad = int(web3_service.get_lender_earned_interest(position_1_id)["wad"])
        if claimable_wad <= ONE_THOUSAND_WAD or earned_interest_wad <= 0:
            raise DemoScenarioError(
                f"Step 4 invariant failed: Lender claimable ({claimable_wad}) must exceed 1,000 MyUSDT."
            )

        withdraw_rcpt = transact(
            w3, lender_a, pool, "withdrawLender", position_1_id, claimable_wad
        )
        withdraw_tx = _record_tx(
            demo_tx_ledger,
            step="step_4_lender_withdraw",
            action="withdrawLender_principal_and_interest",
            receipt=withdraw_rcpt,
        )
        wd_events = pool.events.LenderWithdrawn().process_receipt(withdraw_rcpt, errors=DISCARD)
        wd_args = wd_events[0]["args"]
        principal_withdrawn_wad = int(wd_args["principalWithdrawnWad"])
        interest_withdrawn_wad = int(wd_args["interestWithdrawnWad"])
        lender_final_bal = int(call(myusdt, "balanceOf", lender_a.address))
        pos1_after = web3_service.get_lender_position(position_1_id)

        if (
            principal_withdrawn_wad != ONE_THOUSAND_WAD
            or interest_withdrawn_wad <= 0
            or lender_final_bal != lender_bal_before_withdraw + claimable_wad
            or lender_final_bal <= ONE_THOUSAND_WAD
            or pos1_after["active"]
        ):
            raise DemoScenarioError("Step 4 invariant failed: Lender withdrawal accounting mismatch.")

        step_4_summary = {
            "lender": lender_a.address,
            "position_id": position_1_id,
            "claimable_wad": str(claimable_wad),
            "claimable_display": _wad_str(claimable_wad),
            "principal_withdrawn_wad": str(principal_withdrawn_wad),
            "interest_withdrawn_wad": str(interest_withdrawn_wad),
            "interest_withdrawn_display": _wad_str(interest_withdrawn_wad),
            "lender_final_myusdt_wad": str(lender_final_bal),
            "lender_final_myusdt_display": _wad_str(lender_final_bal),
            "position_active_after": bool(pos1_after["active"]),
            "tx_hash": withdraw_tx["tx_hash"],
            "gas_used": withdraw_tx["gas_used"],
        }

        # ======================================================================
        # EXTENDED RUBRIC 9+ SCENARIOS (NFT Position Transfer + Oracle Liquidation)
        # ======================================================================
        extended_summary: dict[str, Any] = {}
        if include_extended:
            # --- Extended B: Transfer LendingPositionNFT (Lender A -> Lender B) ---
            _record_tx(
                demo_tx_ledger,
                step="extended_nft_transfer",
                action="approve_myusdt_lender_a_pos2",
                receipt=transact(w3, lender_a, myusdt, "approve", pool.address, ONE_THOUSAND_WAD),
            )
            dep2_rcpt = transact(w3, lender_a, pool, "depositLender", ONE_THOUSAND_WAD)
            dep2_tx = _record_tx(
                demo_tx_ledger,
                step="extended_nft_transfer",
                action="depositLender_pos2_1000",
                receipt=dep2_rcpt,
            )
            pos2_id = int(
                pool.events.LenderDeposited().process_receipt(dep2_rcpt, errors=DISCARD)[0]["args"]["positionId"]
            )

            # Transfer LendingPositionNFT #2 from Lender A -> Lender B
            transfer_rcpt = transact(
                w3,
                lender_a,
                position_nft,
                "safeTransferFrom",
                lender_a.address,
                lender_b.address,
                pos2_id,
            )
            transfer_tx = _record_tx(
                demo_tx_ledger,
                step="extended_nft_transfer",
                action="transfer_lending_position_nft_a_to_b",
                receipt=transfer_rcpt,
            )
            new_owner_pos2 = Web3.to_checksum_address(call(position_nft, "ownerOf", pos2_id))
            if new_owner_pos2 != Web3.to_checksum_address(lender_b.address):
                raise DemoScenarioError("Extended NFT transfer failed: ownerOf did not update to Lender B.")

            # Former owner (Lender A) MUST be blocked from withdrawing Position #2.
            security_checks.append(
                _expect_revert(
                    "former_lender_blocked_after_position_nft_transfer",
                    "NotPositionOwner",
                    lambda: _estimate_or_call_revert(
                        w3, lender_a, pool, "withdrawLender", pos2_id, 100 * WAD
                    ),
                )
            )

            # New owner (Lender B) withdraws full Position #2 cleanly.
            lender_b_bal_before = int(call(myusdt, "balanceOf", lender_b.address))
            pos2_claimable = int(web3_service.get_lender_claimable_balance(pos2_id)["wad"])
            wd2_rcpt = transact(w3, lender_b, pool, "withdrawLender", pos2_id, pos2_claimable)
            wd2_tx = _record_tx(
                demo_tx_ledger,
                step="extended_nft_transfer",
                action="lender_b_withdraws_transferred_position",
                receipt=wd2_rcpt,
            )
            lender_b_bal_after = int(call(myusdt, "balanceOf", lender_b.address))
            if lender_b_bal_after != lender_b_bal_before + pos2_claimable:
                raise DemoScenarioError("Lender B did not receive full transferred position balance.")

            extended_summary["nft_position_transfer"] = {
                "position_id": pos2_id,
                "from_lender": lender_a.address,
                "to_lender": lender_b.address,
                "owner_after_transfer": new_owner_pos2,
                "former_owner_blocked_code": "NotPositionOwner",
                "lender_b_withdrawn_wad": str(pos2_claimable),
                "lender_b_withdrawn_display": _wad_str(pos2_claimable),
                "deposit_tx_hash": dep2_tx["tx_hash"],
                "transfer_tx_hash": transfer_tx["tx_hash"],
                "transfer_gas_used": transfer_tx["gas_used"],
                "withdraw_tx_hash": wd2_tx["tx_hash"],
            }

            # --- Extended C: Oracle 40% Price Drop (HF < 1.0) & Liquidator liquidate() ---
            # Seed Lender B -> Pool (1,000), Borrower B -> CollateralNFT #2 (1,000), Liquidator -> 1,000 MyUSDT
            _record_tx(
                demo_tx_ledger,
                step="extended_liquidation",
                action="approve_lender_b_pos3",
                receipt=transact(w3, lender_b, myusdt, "approve", pool.address, ONE_THOUSAND_WAD),
            )
            dep3_rcpt = transact(w3, lender_b, pool, "depositLender", ONE_THOUSAND_WAD)
            _record_tx(
                demo_tx_ledger,
                step="extended_liquidation",
                action="depositLender_pos3_1000",
                receipt=dep3_rcpt,
            )
            pos3_id = int(
                pool.events.LenderDeposited().process_receipt(dep3_rcpt, errors=DISCARD)[0]["args"]["positionId"]
            )

            _record_tx(
                demo_tx_ledger,
                step="extended_liquidation",
                action="faucet_liquidator_1000",
                receipt=transact(w3, admin, myusdt, "faucet", liquidator.address, ONE_THOUSAND_WAD),
            )
            _record_tx(
                demo_tx_ledger,
                step="extended_liquidation",
                action="mint_collateral_nft_2_for_borrower_b",
                receipt=transact(
                    w3,
                    admin,
                    collateral_nft,
                    "mintCollateral",
                    borrower_b.address,
                    ONE_THOUSAND_WAD,
                    "ipfs://hi06-demo-collateral-nft-2",
                ),
            )
            _record_tx(
                demo_tx_ledger,
                step="extended_liquidation",
                action="approve_collateral_nft_2",
                receipt=transact(w3, borrower_b, collateral_nft, "approve", pool.address, 2),
            )
            _record_tx(
                demo_tx_ledger,
                step="extended_liquidation",
                action="depositCollateral_nft_2_borrower_b",
                receipt=transact(w3, borrower_b, pool, "depositCollateral", 2, True),
            )
            _record_tx(
                demo_tx_ledger,
                step="extended_liquidation",
                action="borrow_500_borrower_b",
                receipt=transact(
                    w3,
                    borrower_b,
                    pool,
                    "borrow",
                    FIVE_HUNDRED_WAD,
                    "bafkreihi06demoliquidationcidplaceholder0000000000000000000000",
                ),
            )

            risk_before_drop = web3_service.get_borrower_risk(borrower_b.address)
            # Admin simulates 40% market crash via local mock PriceOracle (10000 -> 6000 BPS)
            drop_rcpt = transact(w3, admin, oracle, "setPriceMultiplierBps", 6000)
            drop_tx = _record_tx(
                demo_tx_ledger,
                step="extended_liquidation",
                action="oracle_price_drop_40_percent",
                receipt=drop_rcpt,
            )
            risk_after_drop = web3_service.get_borrower_risk(borrower_b.address)
            loan_after_drop = web3_service.get_loan_position(borrower_b.address)
            if not risk_after_drop["liquidatable"] or not loan_after_drop["active"]:
                raise DemoScenarioError(
                    "Liquidation invariant failed: loan must become liquidatable AND stay active until liquidate() tx."
                )

            # Liquidator explicitly submits liquidate(borrower_b)
            debt_to_cover = int(risk_after_drop["total_debt"]["wad"]) + 10 * WAD
            _record_tx(
                demo_tx_ledger,
                step="extended_liquidation",
                action="approve_myusdt_liquidator",
                receipt=transact(w3, liquidator, myusdt, "approve", pool.address, debt_to_cover),
            )
            liq_rcpt = transact(w3, liquidator, pool, "liquidate", borrower_b.address)
            liq_tx = _record_tx(
                demo_tx_ledger,
                step="extended_liquidation",
                action="liquidate_borrower_b",
                receipt=liq_rcpt,
            )
            liq_events = pool.events.LoanLiquidated().process_receipt(liq_rcpt, errors=DISCARD)
            liq_args = liq_events[0]["args"]
            nft2_owner_after = Web3.to_checksum_address(call(collateral_nft, "ownerOf", 2))
            borrower_b_debt_after = int(call(debt_token, "balanceOf", borrower_b.address))

            # Pool liquidity is recovered; Lender B can withdraw full Position #3
            pos3_claimable = int(web3_service.get_lender_claimable_balance(pos3_id)["wad"])
            wd3_rcpt = transact(w3, lender_b, pool, "withdrawLender", pos3_id, pos3_claimable)
            wd3_tx = _record_tx(
                demo_tx_ledger,
                step="extended_liquidation",
                action="lender_b_withdraws_recovered_pool_liquidity",
                receipt=wd3_rcpt,
            )

            if (
                nft2_owner_after != Web3.to_checksum_address(liquidator.address)
                or borrower_b_debt_after != 0
                or pos3_claimable < ONE_THOUSAND_WAD
            ):
                raise DemoScenarioError("Extended liquidation verification failed.")

            extended_summary["security_constraints"] = security_checks
            extended_summary["oracle_price_drop_and_liquidation"] = {
                "borrower": borrower_b.address,
                "liquidator": liquidator.address,
                "collateral_nft_id": 2,
                "hf_before_drop_display": (
                    "INF"
                    if risk_before_drop["is_infinite"]
                    else f"{float(risk_before_drop['health_factor']):.4f}"
                ),
                "hf_after_40_percent_drop_display": (
                    "INF"
                    if risk_after_drop["is_infinite"]
                    else f"{float(risk_after_drop['health_factor']):.4f}"
                ),
                "status_after_drop": risk_after_drop["status"],
                "remained_active_before_liquidate_tx": True,
                "debt_covered_wad": str(int(liq_args["debtCoveredWad"])),
                "debt_covered_display": _wad_str(int(liq_args["debtCoveredWad"])),
                "collateral_seized_wad": str(int(liq_args["collateralSeizedWad"])),
                "collateral_nft_owner_after": nft2_owner_after,
                "borrower_debt_token_after_wad": str(borrower_b_debt_after),
                "lender_b_recovered_wad": str(pos3_claimable),
                "lender_b_recovered_display": _wad_str(pos3_claimable),
                "oracle_drop_tx_hash": drop_tx["tx_hash"],
                "liquidate_tx_hash": liq_tx["tx_hash"],
                "liquidate_gas_used": liq_tx["gas_used"],
                "pool_recovery_withdraw_tx_hash": wd3_tx["tx_hash"],
            }

    total_txs = len(demo_tx_ledger)
    succeeded_txs = sum(1 for item in demo_tx_ledger if item["status"] == 1)
    failed_txs = total_txs - succeeded_txs + len(unexpected_errors)

    sepolia_evidence = load_sepolia_evidence(
        sepolia_manifest_path=sepolia_manifest_path,
        verify_live_rpc=verify_sepolia_rpc,
        sepolia_rpc_url=sepolia_rpc_url,
    )

    return {
        "task": "HI06",
        "owner": "Hieu",
        "executed_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "environment": "LOCAL_HARDHAT_DEMO",
        "chain_id": chain_id,
        "contracts": {name: manifest["contracts"][name]["address"] for name in CONTRACT_NAMES},
        "accounts": {
            "admin": admin.address,
            "lender_a": lender_a.address,
            "borrower_a": borrower_a.address,
            "lender_b": lender_b.address,
            "liquidator": liquidator.address,
            "borrower_b": borrower_b.address,
        },
        "standard_4_step": {
            "step_1_lender_deposit": step_1_summary,
            "step_2_collateral_and_borrow": step_2_summary,
            "step_3_time_travel_and_repay": step_3_summary,
            "step_4_lender_withdraw": step_4_summary,
        },
        "extended_scenarios": extended_summary,
        "demo_transaction_metrics": {
            "total_demo_transactions": total_txs,
            "successful_demo_transactions": succeeded_txs,
            "unexpected_demo_errors": failed_txs,
            "rubric_max_errors_allowed": 1,
            "rubric_error_budget_passed": failed_txs <= 1,
            "transactions": demo_tx_ledger,
        },
        "sepolia_evidence": sepolia_evidence,
    }


def _print_console_report(report: Mapping[str, Any]) -> None:
    s4 = report["standard_4_step"]
    s1 = s4["step_1_lender_deposit"]
    s2 = s4["step_2_collateral_and_borrow"]
    s3 = s4["step_3_time_travel_and_repay"]
    s4_wd = s4["step_4_lender_withdraw"]
    metrics = report["demo_transaction_metrics"]

    print("=" * 78)
    print("HI06 - KICH BAN DEMO TU DONG 4 BUOC CHUAN + MO RONG (LOCAL HARDHAT 31337)")
    print("=" * 78)
    print(f"LendingPool : {report['contracts']['LendingPool']}")
    print(f"PriceOracle : {report['contracts']['PriceOracle']}")
    print(
        f"[BUOC 1] Lender A gui {s1['deposit_amount_display']} MyUSDT -> "
        f"Position NFT #{s1['position_id']} | Pool avail={_wad_str(int(s1['pool_available_liquidity_wad']))} "
        f"| tx={s1['tx_hash']} | gas={s1['gas_used']}"
    )
    print(
        f"[BUOC 2] Borrower A khoa CollateralNFT #{s2['collateral_nft_id']} "
        f"(Receipt #{s2['collateral_receipt_nft_id']}) & vay {s2['borrow_amount_display']} MyUSDT "
        f"| LTV={s2['ltv_percent']}% | HF={s2['health_factor_display']} ({s2['risk_status']})"
    )
    print(
        f"         PDF IPFS CID={s2['agreement']['cid']} | SHA256={s2['agreement']['pdf_plaintext_sha256'][:16]}... "
        f"| Owner PDF OK={s2['agreement']['owner_pdf_retrieve_verified']} "
        f"| Lender HTTP={s2['agreement']['unauthorized_lender_retrieve_http_status']} "
        f"| tx={s2['borrow_tx_hash']} | gas={s2['borrow_gas_used']}"
    )
    print(
        f"[BUOC 3] Tua {s3['fast_forward']['days_elapsed']} ngay -> Borrower A tra "
        f"{s3['actual_payment_display']} MyUSDT (goc 500 + lai {s3['interest_paid_display']}) "
        f"| DebtToken={s3['debt_token_balance_after_wad']} | NFT tra ve Borrower A "
        f"| tx={s3['tx_hash']} | gas={s3['gas_used']}"
    )
    print(
        f"[BUOC 4] Lender A rut {s4_wd['claimable_display']} MyUSDT "
        f"(goc 1000 + lai {s4_wd['interest_withdrawn_display']}) "
        f"| So du cuoi={s4_wd['lender_final_myusdt_display']} MyUSDT "
        f"| tx={s4_wd['tx_hash']} | gas={s4_wd['gas_used']}"
    )

    ext = report.get("extended_scenarios", {})
    if ext:
        checks = ext.get("security_constraints", [])
        print(f"[MO RONG A] Rang buoc bao mat & phan quyen: {len(checks)}/{len(checks)} PASS")
        nft_tr = ext["nft_position_transfer"]
        print(
            f"[MO RONG B] Transfer LendingPositionNFT #{nft_tr['position_id']} A -> B | "
            f"Lender A bi chan ({nft_tr['former_owner_blocked_code']}) | "
            f"Lender B rut {nft_tr['lender_b_withdrawn_display']} MyUSDT "
            f"| tx={nft_tr['transfer_tx_hash']}"
        )
        liq = ext["oracle_price_drop_and_liquidation"]
        print(
            f"[MO RONG C] Giam gia Oracle -40%: HF {liq['hf_before_drop_display']} -> "
            f"{liq['hf_after_40_percent_drop_display']} ({liq['status_after_drop']}) | "
            f"Liquidator liquidate() tra {liq['debt_covered_display']} MyUSDT, thu giu NFT #{liq['collateral_nft_id']} | "
            f"Pool thu hoi {liq['lender_b_recovered_display']} MyUSDT | tx={liq['liquidate_tx_hash']}"
        )

    print("-" * 78)
    print(
        f"TONG KET LOI GIAO DICH DEMO: {metrics['successful_demo_transactions']}/{metrics['total_demo_transactions']} "
        f"thanh cong | unexpected_errors={metrics['unexpected_demo_errors']} "
        f"(nguong Rubric <= {metrics['rubric_max_errors_allowed']}) -> "
        f"{'PASS' if metrics['rubric_error_budget_passed'] else 'FAIL'}"
    )
    sep = report.get("sepolia_evidence", {})
    if sep.get("available"):
        print(
            f"BANG CHUNG SEPOLIA (TACH RIENG): 7/7 contracts={sep['all_7_contracts_deployed']} | "
            f"4/4 core smoke tx={sep['all_4_core_smoke_txs_succeeded']} | "
            f"screenshots={len(sep.get('etherscan_screenshots', []))}"
        )
        live = sep.get("live_rpc_read_verification")
        if isinstance(live, Mapping):
            print(
                f"  Live Sepolia RPC read: connected={live.get('connected')} | "
                f"block={live.get('latest_block')} | 7/7 bytecode={live.get('all_7_contracts_have_bytecode')} | "
                f"4/4 receipts={live.get('all_4_core_smoke_receipts_verified')}"
            )
    print("=" * 78)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")

    parser = argparse.ArgumentParser(
        description="HI06 Automated 4-Step DeFi Lending Demo & Extended Scenario Runner (Local Hardhat 31337)."
    )
    parser.add_argument(
        "--rpc-url",
        default=None,
        help="Local Hardhat JSON-RPC URL (default: LOCAL_RPC_URL or http://127.0.0.1:8545).",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=60,
        help="Number of days to fast-forward in Step 3 (default: 60).",
    )
    parser.add_argument(
        "--skip-extended",
        action="store_true",
        help="Run only the 4-step standard demo without extended scenarios.",
    )
    parser.add_argument(
        "--ipfs-mode",
        choices=("env", "local_store"),
        default="env",
        help="IPFS client mode for Q03 PDF agreement upload (default: env).",
    )
    parser.add_argument(
        "--verify-sepolia-rpc",
        action="store_true",
        help="Also run read-only bytecode/state verification against Sepolia RPC (no tx sent).",
    )
    parser.add_argument(
        "--output-json",
        default=None,
        help="Optional output path to save full JSON execution log.",
    )
    args = parser.parse_args()

    load_dotenv(PROJECT_ROOT / ".env")
    rpc_url = (args.rpc_url or os.getenv("LOCAL_RPC_URL", "http://127.0.0.1:8545")).strip()
    w3 = Web3(HTTPProvider(rpc_url, request_kwargs={"timeout": 15}))
    if not w3.is_connected():
        print(
            f"[HI06 ERROR] Khong ket noi duoc Hardhat local RPC tai {rpc_url}. "
            "Hay bat `npm run node` truoc khi chay script.",
            file=sys.stderr,
        )
        return 1

    try:
        report = run_demo_scenario(
            w3,
            fast_forward_days_count=args.days,
            include_extended=not args.skip_extended,
            ipfs_mode=args.ipfs_mode,
            verify_sepolia_rpc=args.verify_sepolia_rpc,
        )
    except Exception as exc:
        print(f"[HI06 ERROR] {exc}", file=sys.stderr)
        return 1

    _print_console_report(report)

    if args.output_json:
        out_path = Path(args.output_json)
        write_json_atomic(out_path, report)
        print(f"Da luu log JSON HI06 tai: {out_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
