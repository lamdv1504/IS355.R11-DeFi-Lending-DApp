"""Q07 Automated Security, Exception Handling, RBAC, Sepolia Guard & IPFS Fallback Tests.

Verifies all mandatory Q07 security and exception requirements against a real
ephemeral Hardhat local node (Chain ID 31337), the compiled 7-contract MVP bundle,
the real FastAPI app (`create_app()`), real EIP-191 auth & RBAC, real AES-256-GCM
encryption, Sepolia testnet demo guards, and IPFS local/offline fallback behavior.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import socket
import subprocess
import time
from dataclasses import replace
from pathlib import Path
from typing import Any, Iterator

import pytest
import requests
from eth_account import Account
from eth_account.messages import encode_defunct
from fastapi.testclient import TestClient
from web3 import HTTPProvider, Web3
from web3.exceptions import Web3RPCError

from backend.config import constants
from backend.config.settings import NetworkSettings, load_settings
from backend.main import create_app
from backend.security.auth import WalletAuthManager
from backend.services.agreement_generator import AgreementGeneratorService
from backend.services.credit_and_audit_ipfs import CreditAndAuditIPFSService
from backend.services.web3_service import Web3Service
from scripts.deploy_utils import (
    CHAIN_LOCAL,
    CHAIN_SEPOLIA,
    CONTRACT_NAMES,
    PROJECT_ROOT,
    deploy_bundle,
    local_test_accounts,
    registry_network,
    transact,
    write_json_atomic,
)
from src.ipfs.cid_utils import compute_cid_v1, sha256_bytes
from src.ipfs.encryption import DecryptionError, DocumentEncryptor, EncryptionError
from src.ipfs.ipfs_client import IPFSClient, IPFSConfig, IPFSNotFoundError
from src.ipfs.rbac import AuthorizedIPFSGateway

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
def hardhat_node() -> Iterator[tuple[Web3, str]]:
    """Launch an isolated ephemeral Hardhat local node for real EVM Q07 tests."""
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
    ready = False
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            stderr = (
                (proc.stderr.read() or b"").decode("utf-8", errors="replace")
                if proc.stderr
                else ""
            )
            pytest.fail(f"Hardhat node exited prematurely ({proc.returncode}): {stderr}")
        try:
            if w3.is_connected() and int(w3.eth.chain_id) == CHAIN_LOCAL:
                ready = True
                break
        except Exception:
            pass
        time.sleep(0.25)

    if not ready:
        proc.terminate()
        pytest.fail("Timed out waiting for ephemeral Hardhat node.")

    try:
        yield w3, rpc_url
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


@pytest.fixture()
def live_q07_stack(hardhat_node: tuple[Web3, str], tmp_path: Path) -> dict[str, Any]:
    """Deploy a fresh 7-contract stack on Hardhat and wire it into the real FastAPI app."""
    w3, rpc_url = hardhat_node
    snapshot_id = w3.provider.make_request("evm_snapshot", [])["result"]

    raw_accounts = local_test_accounts()
    deployer = raw_accounts[0]["account"]
    lender_a = raw_accounts[1]["account"]
    borrower_a = raw_accounts[2]["account"]
    lender_b = raw_accounts[3]["account"]
    liquidator = raw_accounts[4]["account"]
    borrower_b = raw_accounts[5]["account"]

    deployed_manifest, contracts = deploy_bundle(
        w3,
        deployer,
        network_name="localhost",
        chain_id=CHAIN_LOCAL,
        explorer_url="http://127.0.0.1:8545",
    )

    # Standard starting state:
    # - Lender A deposits 1,000 MyUSDT -> LendingPositionNFT #1
    # - Borrower A owns & locks CollateralNFT #1 (1,000 MyUSDT valuation)
    # - Liquidator holds 2,000 MyUSDT
    transact(w3, deployer, contracts["MyUSDT"], "transfer", lender_a.address, 2_000 * WAD)
    transact(w3, deployer, contracts["MyUSDT"], "transfer", liquidator.address, 2_000 * WAD)
    transact(w3, lender_a, contracts["MyUSDT"], "approve", contracts["LendingPool"].address, 1_000 * WAD)
    transact(w3, lender_a, contracts["LendingPool"], "depositLender", 1_000 * WAD)

    transact(
        w3,
        deployer,
        contracts["CollateralNFT"],
        "mintCollateral",
        borrower_a.address,
        1_000 * WAD,
        "ipfs://q07-collateral-nft-1",
    )
    transact(w3, borrower_a, contracts["CollateralNFT"], "approve", contracts["LendingPool"].address, 1)
    transact(w3, borrower_a, contracts["LendingPool"], "depositCollateral", 1, True)

    sepolia_manifest = json.loads(
        (PROJECT_ROOT / "deployments" / "sepolia.json").read_text(encoding="utf-8")
    )
    registry_path = tmp_path / "contracts.json"
    registry_payload = {
        "local": registry_network(deployed_manifest),
        "sepolia": registry_network(sepolia_manifest),
    }
    write_json_atomic(registry_path, registry_payload)

    local_cfg = replace(
        load_settings(),
        active_network="local",
        local_network=NetworkSettings(
            name="local",
            rpc_url=rpc_url,
            chain_id=CHAIN_LOCAL,
            explorer_url="http://127.0.0.1:8545",
            is_local=True,
        ),
        sepolia_network=NetworkSettings(
            name="sepolia",
            rpc_url="http://127.0.0.1:1",  # deliberately offline dummy RPC for guard tests
            chain_id=CHAIN_SEPOLIA,
            explorer_url="https://sepolia.etherscan.io",
            is_local=False,
        ),
        contracts_config_path=registry_path,
    )
    web3_local = Web3Service(
        "local",
        app_settings=local_cfg,
        contracts_config_path=registry_path,
        w3=w3,
    )
    web3_sepolia = Web3Service(
        "sepolia",
        app_settings=local_cfg,
        contracts_config_path=registry_path,
        w3=Web3(HTTPProvider("http://127.0.0.1:1", request_kwargs={"timeout": 1})),
    )

    clock_state = {"now": float(int(time.time()))}
    auth_manager = WalletAuthManager(
        secret="q07-ephemeral-session-secret-at-least-32-bytes-long",
        domain="localhost",
        allowed_chain_ids=(CHAIN_LOCAL, CHAIN_SEPOLIA),
        admin_wallets=(deployer.address,),
        lender_wallets=(lender_a.address, lender_b.address),
        nonce_ttl_seconds=120,
        session_ttl_seconds=900,
        clock=lambda: clock_state["now"],
    )

    ipfs_dir = tmp_path / "ipfs_store"
    ipfs_client = IPFSClient(
        IPFSConfig(
            provider="local_store",
            local_store_dir=ipfs_dir,
            enable_local_fallback=True,
            mirror_pins_to_local_store=True,
        )
    )
    aes_key_hex = secrets.token_hex(32)
    encryptor = DocumentEncryptor.from_hex_key(aes_key_hex, key_id="q07-ephemeral-aes256")
    gateway = AuthorizedIPFSGateway(ipfs_client, encryptor)

    agreement_service = AgreementGeneratorService(
        web3_service=web3_local,
        gateway=gateway,
        binding_store_path=tmp_path / "agreements_index.json",
    )
    credit_audit_service = CreditAndAuditIPFSService(
        web3_service=web3_local,
        gateway=gateway,
        agreement_generator=agreement_service,
        metadata_store_path=tmp_path / "credit_audit_index.json",
    )

    app = create_app()
    app.state.auth_manager = auth_manager
    app.state.web3_service = web3_local
    app.state.web3_services = {"local": web3_local, "sepolia": web3_sepolia}
    app.state.agreement_generator = agreement_service
    app.state.credit_audit_service = credit_audit_service

    client = TestClient(app)

    def sign_in(account: Any, *, chain_id: int = CHAIN_LOCAL, domain: str = "localhost") -> dict[str, str]:
        nonce_resp = client.post(
            "/api/auth/nonce",
            json={
                "wallet_address": account.address,
                "chain_id": chain_id,
                "domain": domain,
            },
        )
        assert nonce_resp.status_code == 200, nonce_resp.text
        challenge = nonce_resp.json()
        sig = Account.sign_message(
            encode_defunct(text=challenge["message"]),
            private_key=account.key,
        ).signature.hex()
        if not sig.startswith("0x"):
            sig = "0x" + sig
        verify_resp = client.post(
            "/api/auth/verify",
            json={
                "wallet_address": account.address,
                "chain_id": chain_id,
                "nonce": challenge["nonce"],
                "signature": sig,
                "domain": domain,
            },
        )
        assert verify_resp.status_code == 200, verify_resp.text
        token = verify_resp.json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    try:
        yield {
            "w3": w3,
            "client": client,
            "app": app,
            "contracts": contracts,
            "web3_local": web3_local,
            "auth_manager": auth_manager,
            "clock": clock_state,
            "ipfs_client": ipfs_client,
            "encryptor": encryptor,
            "agreement_service": agreement_service,
            "credit_audit_service": credit_audit_service,
            "sign_in": sign_in,
            "accounts": {
                "admin": deployer,
                "lender": lender_a,
                "lender_b": lender_b,
                "borrower_a": borrower_a,
                "borrower_b": borrower_b,
                "liquidator": liquidator,
            },
        }
    finally:
        client.close()
        w3.provider.make_request("evm_revert", [snapshot_id])


# ---------------------------------------------------------------------------
# 1. On-Chain Business & Exception Guards (75% LTV, Liquidity, Balance, HF>=1)
# ---------------------------------------------------------------------------


def test_q07_blocks_75_percent_ltv_borrow_with_clean_vietnamese_error(live_q07_stack: dict[str, Any]) -> None:
    """Borrower with 1,000 MyUSDT CollateralNFT attempting 750 MyUSDT (75% LTV > 70%) is blocked at API & EVM."""
    client: TestClient = live_q07_stack["client"]
    borrower_a = live_q07_stack["accounts"]["borrower_a"]
    headers = live_q07_stack["sign_in"](borrower_a)

    # Layer 1: create-agreement rejects 750 > 700 max borrowable (70% LTV) before IPFS upload
    ag_75 = client.post(
        "/api/ipfs/create-agreement",
        headers=headers,
        json={"principal_wad": str(750 * WAD), "asset_description": "CollateralNFT #1"},
    )
    assert ag_75.status_code == 400, ag_75.text
    assert "ltv" in ag_75.json()["detail"].lower() or "70" in ag_75.json()["detail"]

    # Layer 2: Even if a valid pre-borrow CID (500 MyUSDT) is reused to prepare 750 MyUSDT borrow (75% LTV),
    # EVM estimate_gas reverts ExceedsMaxLTV and FastAPI decodes clean Vietnamese JSON (HTTP 400).
    ag_ok = client.post(
        "/api/ipfs/create-agreement",
        headers=headers,
        json={"principal_wad": str(500 * WAD), "asset_description": "CollateralNFT #1"},
    )
    assert ag_ok.status_code == 200
    cid = ag_ok.json()["cid"]

    prep_resp = client.post(
        "/api/transactions/prepare",
        headers=headers,
        json={
            "action": "BORROW",
            "wallet_address": borrower_a.address,
            "amount_wad": str(750 * WAD),
            "agreement_cid": cid,
        },
    )
    assert prep_resp.status_code == 400, prep_resp.text
    payload = prep_resp.json()
    assert payload["code"] == "ExceedsMaxLTV"
    assert "70% LTV" in payload["message_vi"]
    assert "700" in payload["message_vi"]
    assert "750" in payload["message_vi"]


def test_q07_blocks_lender_withdraw_exceeding_pool_liquidity(live_q07_stack: dict[str, Any]) -> None:
    """Lender withdrawing 800 MyUSDT when only 500 MyUSDT is idle in Pool receives HTTP 409 InsufficientPoolLiquidity."""
    w3: Web3 = live_q07_stack["w3"]
    client: TestClient = live_q07_stack["client"]
    contracts = live_q07_stack["contracts"]
    lender = live_q07_stack["accounts"]["lender"]
    borrower_a = live_q07_stack["accounts"]["borrower_a"]

    transact(w3, borrower_a, contracts["LendingPool"], "borrow", 500 * WAD, "bafkreiq07liquiditycheck")

    lender_headers = live_q07_stack["sign_in"](lender)
    prep_resp = client.post(
        "/api/transactions/prepare",
        headers=lender_headers,
        json={
            "action": "WITHDRAW_LENDER",
            "wallet_address": lender.address,
            "position_id": 1,
            "amount_wad": str(800 * WAD),
        },
    )
    assert prep_resp.status_code == 409, prep_resp.text
    payload = prep_resp.json()
    assert payload["code"] == "InsufficientPoolLiquidity"
    assert "500" in payload["message_vi"]
    assert "800" in payload["message_vi"]


def test_q07_blocks_repay_with_insufficient_myusdt_balance(live_q07_stack: dict[str, Any]) -> None:
    """Borrower with allowance approved but only 200 MyUSDT trying to repay 500 receives ERC20InsufficientBalance."""
    w3: Web3 = live_q07_stack["w3"]
    client: TestClient = live_q07_stack["client"]
    contracts = live_q07_stack["contracts"]
    borrower_a = live_q07_stack["accounts"]["borrower_a"]
    borrower_b = live_q07_stack["accounts"]["borrower_b"]

    transact(w3, borrower_a, contracts["LendingPool"], "borrow", 500 * WAD, "bafkreiq07repaybalance")
    transact(w3, borrower_a, contracts["MyUSDT"], "transfer", borrower_b.address, 300 * WAD)

    headers = live_q07_stack["sign_in"](borrower_a)
    # Without approval first -> prepares PENDING_APPROVAL cleanly without crash
    pending_resp = client.post(
        "/api/transactions/prepare",
        headers=headers,
        json={
            "action": "REPAY",
            "wallet_address": borrower_a.address,
            "amount_wad": str(500 * WAD),
        },
    )
    assert pending_resp.status_code == 200
    assert pending_resp.json()["allowance"]["approval_required"] is True
    assert pending_resp.json()["gas_quote"]["estimation_status"] == "PENDING_APPROVAL"

    # Once approved for 500 MyUSDT -> EVM simulation catches 200 < 500 balance gap cleanly
    transact(w3, borrower_a, contracts["MyUSDT"], "approve", contracts["LendingPool"].address, 500 * WAD)
    prep_resp = client.post(
        "/api/transactions/prepare",
        headers=headers,
        json={
            "action": "REPAY",
            "wallet_address": borrower_a.address,
            "amount_wad": str(500 * WAD),
        },
    )
    assert prep_resp.status_code == 400, prep_resp.text
    payload = prep_resp.json()
    assert payload["code"] == "ERC20InsufficientBalance"
    assert "200" in payload["message_vi"]
    assert "500" in payload["message_vi"]


def test_q07_blocks_liquidation_when_hf_safe_and_unauthorized_oracle(live_q07_stack: dict[str, Any]) -> None:
    """Liquidation is blocked at HF=1.60 and HF>=1.00 boundary; non-owner Oracle price updates revert."""
    w3: Web3 = live_q07_stack["w3"]
    client: TestClient = live_q07_stack["client"]
    contracts = live_q07_stack["contracts"]
    admin = live_q07_stack["accounts"]["admin"]
    borrower_a = live_q07_stack["accounts"]["borrower_a"]
    liquidator = live_q07_stack["accounts"]["liquidator"]

    transact(w3, borrower_a, contracts["LendingPool"], "borrow", 500 * WAD, "bafkreiq07hfboundary")
    transact(w3, liquidator, contracts["MyUSDT"], "approve", contracts["LendingPool"].address, 1_000 * WAD)

    liq_headers = live_q07_stack["sign_in"](liquidator)

    # Case A: HF = 1.60 -> blocked with HealthFactorSafe
    resp_safe = client.post(
        "/api/transactions/prepare",
        headers=liq_headers,
        json={
            "action": "LIQUIDATE",
            "wallet_address": liquidator.address,
            "borrower_address": borrower_a.address,
        },
    )
    assert resp_safe.status_code == 400, resp_safe.text
    assert resp_safe.json()["code"] == "HealthFactorSafe"

    # Case B: Drop multiplier near exact threshold so HF >= 1.00 (6251 bps -> ~625.1 USD on ~500 USD debt)
    transact(w3, admin, contracts["PriceOracle"], "setPriceMultiplierBps", 6251)
    risk = live_q07_stack["web3_local"].get_borrower_risk(borrower_a.address)
    assert float(risk["health_factor"]) >= 1.0

    resp_boundary = client.post(
        "/api/transactions/prepare",
        headers=liq_headers,
        json={
            "action": "LIQUIDATE",
            "wallet_address": liquidator.address,
            "borrower_address": borrower_a.address,
        },
    )
    assert resp_boundary.status_code == 400, resp_boundary.text
    assert resp_boundary.json()["code"] == "HealthFactorSafe"

    # Case C: Non-admin cannot invoke MOCK_ORACLE_MULTIPLIER via API (403)
    borrower_headers = live_q07_stack["sign_in"](borrower_a)
    r_oracle_forbid = client.post(
        "/api/transactions/prepare",
        headers=borrower_headers,
        json={
            "action": "MOCK_ORACLE_MULTIPLIER",
            "wallet_address": borrower_a.address,
            "multiplier_bps": 5000,
        },
    )
    assert r_oracle_forbid.status_code == 403


def test_q07_position_nft_transfer_guards_and_ownership_enforcement(live_q07_stack: dict[str, Any]) -> None:
    """Non-owner cannot transfer/withdraw PositionNFT #1; after A->B transfer, A is blocked and B succeeds."""
    w3: Web3 = live_q07_stack["w3"]
    client: TestClient = live_q07_stack["client"]
    contracts = live_q07_stack["contracts"]
    lender_a = live_q07_stack["accounts"]["lender"]
    lender_b = live_q07_stack["accounts"]["lender_b"]
    borrower_b = live_q07_stack["accounts"]["borrower_b"]

    # Non-owner attempting TRANSFER_LENDING_POSITION_NFT is blocked cleanly on estimate_gas
    h_borrower_b = live_q07_stack["sign_in"](borrower_b)
    forged_transfer = client.post(
        "/api/transactions/prepare",
        headers=h_borrower_b,
        json={
            "action": "TRANSFER_LENDING_POSITION_NFT",
            "wallet_address": borrower_b.address,
            "position_id": 1,
            "recipient_address": borrower_b.address,
        },
    )
    assert forged_transfer.status_code in (400, 403, 503), forged_transfer.text

    # Genuine Lender A transfers PositionNFT #1 -> Lender B via prepare -> sign -> confirm
    h_lender_a = live_q07_stack["sign_in"](lender_a)
    prep_tr = client.post(
        "/api/transactions/prepare",
        headers=h_lender_a,
        json={
            "action": "TRANSFER_LENDING_POSITION_NFT",
            "wallet_address": lender_a.address,
            "position_id": 1,
            "recipient_address": lender_b.address,
        },
    )
    assert prep_tr.status_code == 200, prep_tr.text
    utx = dict(prep_tr.json()["unsignedTransaction"])
    tx_to_sign = {
        "from": lender_a.address,
        "to": utx["to"],
        "data": utx["data"],
        "value": int(utx.get("value", 0)),
        "nonce": w3.eth.get_transaction_count(lender_a.address),
        "chainId": CHAIN_LOCAL,
        "gas": int(utx["gas"]),
        "gasPrice": int(utx["gasPrice"]),
    }
    signed = lender_a.sign_transaction(tx_to_sign)
    tr_hash = Web3.to_hex(w3.eth.send_raw_transaction(signed.raw_transaction))
    w3.eth.wait_for_transaction_receipt(tr_hash)

    conf_tr = client.post(
        "/api/transactions/confirm",
        headers=h_lender_a,
        json={"intent_id": prep_tr.json()["intent_id"], "tx_hash": tr_hash},
    )
    assert conf_tr.status_code == 200
    assert contracts["LendingPositionNFT"].functions.ownerOf(1).call().lower() == lender_b.address.lower()

    # Now Lender A trying to withdraw Position #1 is rejected with NotPositionOwner (HTTP 403),
    # while Lender B prepares withdrawal cleanly (HTTP 200).
    old_owner_wd = client.post(
        "/api/transactions/prepare",
        headers=h_lender_a,
        json={
            "action": "WITHDRAW_LENDER",
            "wallet_address": lender_a.address,
            "position_id": 1,
            "amount_wad": str(100 * WAD),
        },
    )
    assert old_owner_wd.status_code == 403
    assert old_owner_wd.json()["code"] == "NotPositionOwner"

    h_lender_b = live_q07_stack["sign_in"](lender_b)
    new_owner_wd = client.post(
        "/api/transactions/prepare",
        headers=h_lender_b,
        json={
            "action": "WITHDRAW_LENDER",
            "wallet_address": lender_b.address,
            "position_id": 1,
            "amount_wad": str(100 * WAD),
        },
    )
    assert new_owner_wd.status_code == 200
    assert new_owner_wd.json()["gas_quote"]["estimated_gas"] > 0


def test_q07_metamask_reject_and_reverted_or_out_of_gas_tx_never_confirm_or_bind(
    live_q07_stack: dict[str, Any],
) -> None:
    """MetaMask Reject, out-of-gas reverted tx, or mismatched txHash never confirm or bind agreement CID."""
    w3: Web3 = live_q07_stack["w3"]
    client: TestClient = live_q07_stack["client"]
    contracts = live_q07_stack["contracts"]
    borrower_a = live_q07_stack["accounts"]["borrower_a"]
    headers = live_q07_stack["sign_in"](borrower_a)

    ag_resp = client.post(
        "/api/ipfs/create-agreement",
        headers=headers,
        json={"principal_wad": str(500 * WAD), "asset_description": "CollateralNFT #1"},
    )
    assert ag_resp.status_code == 200
    cid = ag_resp.json()["cid"]

    prep_resp = client.post(
        "/api/transactions/prepare",
        headers=headers,
        json={
            "action": "BORROW",
            "wallet_address": borrower_a.address,
            "amount_wad": str(500 * WAD),
            "agreement_cid": cid,
        },
    )
    assert prep_resp.status_code == 200, prep_resp.text
    prep = prep_resp.json()
    intent_id = prep["intent_id"]
    assert prep["signing"] == "client_wallet"
    assert prep["gas_quote"]["estimated_gas"] > 0

    def _bindings_for(target_cid: str) -> list[dict[str, Any]]:
        return [
            row
            for row in live_q07_stack["agreement_service"]._load_index()["loan_tx_bindings"]
            if row.get("agreement_cid") == target_cid
        ]

    # 1. MetaMask Reject (no broadcast -> fake/absent hash returns 404, debt stays 0, CID unbound)
    unmined_hash = "0x" + "ab" * 32
    reject_confirm = client.post(
        "/api/transactions/confirm",
        headers=headers,
        json={"intent_id": intent_id, "tx_hash": unmined_hash},
    )
    assert reject_confirm.status_code == 404
    assert _bindings_for(cid) == []
    assert contracts["DebtToken"].functions.balanceOf(borrower_a.address).call() == 0

    # 2. Out-of-gas reverted transaction (50,000 gas < ~345k needed -> status=0 on EVM)
    unsigned_tx = dict(prep["unsignedTransaction"])
    tx_to_sign = {
        "from": borrower_a.address,
        "to": unsigned_tx["to"],
        "data": unsigned_tx["data"],
        "value": int(unsigned_tx.get("value", 0)),
        "nonce": w3.eth.get_transaction_count(borrower_a.address),
        "chainId": CHAIN_LOCAL,
        "gas": 50_000,
        "gasPrice": w3.eth.gas_price,
    }
    signed_oog = borrower_a.sign_transaction(tx_to_sign)
    try:
        oog_hash = Web3.to_hex(w3.eth.send_raw_transaction(signed_oog.raw_transaction))
    except Web3RPCError as exc:
        err_data = (exc.rpc_response or {}).get("error", {}).get("data", {})
        oog_hash = str(err_data.get("txHash", ""))
        assert oog_hash.startswith("0x"), f"Expected out-of-gas txHash in RPC error: {exc}"
    oog_receipt = w3.eth.wait_for_transaction_receipt(oog_hash)
    assert int(oog_receipt["status"]) == 0

    oog_confirm = client.post(
        "/api/transactions/confirm",
        headers=headers,
        json={"intent_id": intent_id, "tx_hash": oog_hash},
    )
    assert oog_confirm.status_code == 400
    assert "not successful" in oog_confirm.json()["detail"].lower()
    assert _bindings_for(cid) == []
    assert contracts["DebtToken"].functions.balanceOf(borrower_a.address).call() == 0

    # 3. Unrelated successful transaction (faucet) cannot confirm BORROW intent
    other_receipt = transact(w3, borrower_a, contracts["MyUSDT"], "faucet", borrower_a.address, 10 * WAD)
    other_hash = Web3.to_hex(other_receipt["transactionHash"])
    hijack_confirm = client.post(
        "/api/transactions/confirm",
        headers=headers,
        json={"intent_id": intent_id, "tx_hash": other_hash},
    )
    assert hijack_confirm.status_code == 400
    assert "does not match" in hijack_confirm.json()["detail"].lower()
    assert _bindings_for(cid) == []


# ---------------------------------------------------------------------------
# 2. Auth Security (No Login, Expired/Replayed Nonce, Forged Signature, Non-Custodial)
# ---------------------------------------------------------------------------


def test_q07_auth_blocks_expired_replayed_forged_and_tampered_credentials(
    live_q07_stack: dict[str, Any],
) -> None:
    """Blocks unauthenticated access, expired/replayed nonces, forged signatures, and tampered tokens."""
    client: TestClient = live_q07_stack["client"]
    borrower_a = live_q07_stack["accounts"]["borrower_a"]
    borrower_b = live_q07_stack["accounts"]["borrower_b"]
    clock = live_q07_stack["clock"]

    # Phishing domain / unsupported chainId -> 400
    assert (
        client.post(
            "/api/auth/nonce",
            json={"wallet_address": borrower_a.address, "chain_id": CHAIN_LOCAL, "domain": "evil.example"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/auth/nonce",
            json={"wallet_address": borrower_a.address, "chain_id": 999999, "domain": "localhost"},
        ).status_code
        == 400
    )

    # Forged signature (signed by wrong wallet or over tampered text) -> 401
    ch1 = client.post(
        "/api/auth/nonce",
        json={"wallet_address": borrower_a.address, "chain_id": CHAIN_LOCAL, "domain": "localhost"},
    ).json()
    forged_wrong_signer = Account.sign_message(
        encode_defunct(text=ch1["message"]), private_key=borrower_b.key
    ).signature.hex()
    if not forged_wrong_signer.startswith("0x"):
        forged_wrong_signer = "0x" + forged_wrong_signer
    assert (
        client.post(
            "/api/auth/verify",
            json={
                "wallet_address": borrower_a.address,
                "chain_id": CHAIN_LOCAL,
                "nonce": ch1["nonce"],
                "signature": forged_wrong_signer,
                "domain": "localhost",
            },
        ).status_code
        == 401
    )
    forged_wrong_msg = Account.sign_message(
        encode_defunct(text="Tampered message"), private_key=borrower_a.key
    ).signature.hex()
    if not forged_wrong_msg.startswith("0x"):
        forged_wrong_msg = "0x" + forged_wrong_msg
    assert (
        client.post(
            "/api/auth/verify",
            json={
                "wallet_address": borrower_a.address,
                "chain_id": CHAIN_LOCAL,
                "nonce": ch1["nonce"],
                "signature": forged_wrong_msg,
                "domain": "localhost",
            },
        ).status_code
        == 401
    )

    # Valid signature succeeds once -> nonce REPLAY returns 401
    valid_sig = Account.sign_message(
        encode_defunct(text=ch1["message"]), private_key=borrower_a.key
    ).signature.hex()
    if not valid_sig.startswith("0x"):
        valid_sig = "0x" + valid_sig
    ok_resp = client.post(
        "/api/auth/verify",
        json={
            "wallet_address": borrower_a.address,
            "chain_id": CHAIN_LOCAL,
            "nonce": ch1["nonce"],
            "signature": valid_sig,
            "domain": "localhost",
        },
    )
    assert ok_resp.status_code == 200
    token = ok_resp.json()["access_token"]

    assert (
        client.post(
            "/api/auth/verify",
            json={
                "wallet_address": borrower_a.address,
                "chain_id": CHAIN_LOCAL,
                "nonce": ch1["nonce"],
                "signature": valid_sig,
                "domain": "localhost",
            },
        ).status_code
        == 401
    )

    # Expired nonce -> 401
    ch2 = client.post(
        "/api/auth/nonce",
        json={"wallet_address": borrower_a.address, "chain_id": CHAIN_LOCAL, "domain": "localhost"},
    ).json()
    sig2 = Account.sign_message(encode_defunct(text=ch2["message"]), private_key=borrower_a.key).signature.hex()
    if not sig2.startswith("0x"):
        sig2 = "0x" + sig2
    clock["now"] += 180.0
    assert (
        client.post(
            "/api/auth/verify",
            json={
                "wallet_address": borrower_a.address,
                "chain_id": CHAIN_LOCAL,
                "nonce": ch2["nonce"],
                "signature": sig2,
                "domain": "localhost",
            },
        ).status_code
        == 401
    )

    # Tampered bearer token & missing session -> 401
    tampered_token = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
    assert (
        client.post(
            "/api/ipfs/create-agreement",
            headers={"Authorization": f"Bearer {tampered_token}"},
            json={"principal_wad": str(100 * WAD)},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/ipfs/create-agreement",
            json={"principal_wad": str(100 * WAD)},
        ).status_code
        == 401
    )

    # Non-custodial guarantee: no server endpoint accepts private keys / mnemonics
    health = client.get("/health").json()
    assert health["custodial_wallet_keys_stored"] is False
    openapi_text = json.dumps(client.get("/openapi.json").json()).lower()
    for forbidden in ("private_key", "seed_phrase", "mnemonic"):
        assert forbidden not in openapi_text


# ---------------------------------------------------------------------------
# 3. Full RBAC Matrix & AES-256-GCM Ciphertext-Only Verification via CID
# ---------------------------------------------------------------------------


def test_q07_rbac_matrix_and_aes256_ciphertext_confidentiality(live_q07_stack: dict[str, Any]) -> None:
    """Validates complete 4-role RBAC matrix and confirms direct CID bytes leak zero plaintext."""
    client: TestClient = live_q07_stack["client"]
    admin = live_q07_stack["accounts"]["admin"]
    lender = live_q07_stack["accounts"]["lender"]
    borrower_a = live_q07_stack["accounts"]["borrower_a"]
    borrower_b = live_q07_stack["accounts"]["borrower_b"]

    h_admin = live_q07_stack["sign_in"](admin)
    h_lender = live_q07_stack["sign_in"](lender)
    h_borrower_a = live_q07_stack["sign_in"](borrower_a)
    h_borrower_b = live_q07_stack["sign_in"](borrower_b)

    # Create all 3 Rubric document types:
    # 1) Loan Agreement PDF (PRIVATE, owned by Borrower A)
    ag_resp = client.post(
        "/api/ipfs/create-agreement",
        headers=h_borrower_a,
        json={"principal_wad": str(500 * WAD), "asset_description": "CollateralNFT #1"},
    )
    assert ag_resp.status_code == 200
    ag_cid = ag_resp.json()["cid"]
    ag_sha256 = ag_resp.json()["pdf_plaintext_sha256"]

    # 2) Credit Report JSON (PRIVATE, owned by Borrower A)
    cr_resp = client.post(
        f"/api/ipfs/credit-report/{borrower_a.address}",
        headers=h_borrower_a,
        json={},
    )
    assert cr_resp.status_code == 200
    cr_cid = cr_resp.json()["cid"]

    # 3) Audit Logs JSON (PUBLIC, created by Admin)
    al_resp = client.post(
        "/api/ipfs/audit-logs",
        headers=h_admin,
        json={"seed_simulated_months": True},
    )
    assert al_resp.status_code == 200
    al_cid = al_resp.json()["json"]["cid"]

    # Write RBAC guards (401 unauthenticated / 403 unauthorized role or non-owner)
    assert client.post(f"/api/ipfs/credit-report/{borrower_a.address}", headers=h_borrower_b, json={}).status_code == 403
    assert client.post(f"/api/ipfs/credit-report/{borrower_a.address}", headers=h_lender, json={}).status_code == 403
    assert client.post(f"/api/ipfs/credit-report/{borrower_a.address}", json={}).status_code == 401
    assert client.post("/api/ipfs/audit-logs", headers=h_borrower_a, json={}).status_code == 403
    assert client.post("/api/ipfs/audit-logs", headers=h_lender, json={}).status_code == 403
    assert client.post("/api/ipfs/audit-logs", json={}).status_code == 401
    assert client.post("/api/demo/time", headers=h_borrower_a, json={"seconds": 3600}).status_code == 403
    assert client.post("/api/demo/time", headers=h_lender, json={"seconds": 3600}).status_code == 403
    assert client.post("/api/demo/time", json={"seconds": 3600}).status_code == 401
    assert (
        client.post(
            "/api/transactions/prepare",
            headers=h_borrower_b,
            json={"action": "FAUCET_MYUSDT", "wallet_address": borrower_a.address, "amount_wad": str(10 * WAD)},
        ).status_code
        == 403
    )

    # Retrieve RBAC matrix across Guest / Borrower A / Borrower B / Lender / Admin
    assert client.get(f"/api/ipfs/documents/{ag_cid}/retrieve").status_code == 401
    assert client.get(f"/api/ipfs/documents/{ag_cid}/retrieve", headers=h_borrower_b).status_code == 403
    assert client.get(f"/api/ipfs/documents/{ag_cid}/retrieve", headers=h_lender).status_code == 403
    ok_pdf = client.get(f"/api/ipfs/documents/{ag_cid}/retrieve", headers=h_borrower_a)
    assert ok_pdf.status_code == 200
    assert ok_pdf.content.startswith(b"%PDF-")
    assert sha256_bytes(ok_pdf.content) == ag_sha256
    assert ok_pdf.headers.get("X-Content-SHA256") == ag_sha256
    assert client.get(f"/api/ipfs/documents/{ag_cid}/retrieve", headers=h_admin).status_code == 200

    assert client.get(f"/api/ipfs/documents/{cr_cid}/retrieve").status_code == 401
    assert client.get(f"/api/ipfs/documents/{cr_cid}/retrieve", headers=h_borrower_b).status_code == 403
    assert client.get(f"/api/ipfs/documents/{cr_cid}/retrieve", headers=h_lender).status_code == 403
    ok_cr = client.get(f"/api/ipfs/documents/{cr_cid}/retrieve", headers=h_borrower_a)
    assert ok_cr.status_code == 200
    assert ok_cr.json()["content"]["wallet_address"].lower() == borrower_a.address.lower()
    assert client.get(f"/api/ipfs/documents/{cr_cid}/retrieve", headers=h_admin).status_code == 200

    for hdrs in (None, h_borrower_a, h_borrower_b, h_lender, h_admin):
        r = client.get(f"/api/ipfs/documents/{al_cid}/retrieve", headers=hdrs or {})
        assert r.status_code == 200
        assert r.json()["content"]["contains_pii"] is False

    guest_cids = {d["cid"] for d in client.get("/api/ipfs/documents").json()["documents"]}
    assert al_cid in guest_cids and ag_cid not in guest_cids and cr_cid not in guest_cids
    borrower_b_cids = {
        d["cid"] for d in client.get("/api/ipfs/documents", headers=h_borrower_b).json()["documents"]
    }
    assert ag_cid not in borrower_b_cids and cr_cid not in borrower_b_cids

    # Direct raw IPFS CID confidentiality check (zero plaintext, zero keys, AAD & key enforced)
    ipfs_client: IPFSClient = live_q07_stack["ipfs_client"]
    raw_pdf = ipfs_client.retrieve_bytes(ag_cid).content
    raw_cr = ipfs_client.retrieve_bytes(cr_cid).content
    assert not raw_pdf.startswith(b"%PDF-")
    assert b"DEFI LOAN AGREEMENT" not in raw_pdf
    assert b"credit_score" not in raw_cr
    assert b"total_loans" not in raw_cr
    assert b"risk_tier" not in raw_cr

    envelope_pdf = json.loads(raw_pdf.decode("utf-8"))
    envelope_cr = json.loads(raw_cr.decode("utf-8"))
    for env in (envelope_pdf, envelope_cr):
        assert env["algorithm"] == "AES-256-GCM"
        assert env["kdf"] == "HKDF-SHA256"
        assert "nonce_b64" in env and "ciphertext_b64" in env
        assert "aes_key" not in env and "key" not in env

    wrong_encryptor = DocumentEncryptor.from_hex_key(secrets.token_hex(32), key_id="attacker-key")
    with pytest.raises((EncryptionError, DecryptionError)):
        wrong_encryptor.decrypt_envelope(
            envelope_cr,
            expected_owner_wallet=borrower_a.address,
            expected_document_type="CREDIT_REPORT",
        )
    with pytest.raises((EncryptionError, DecryptionError)):
        live_q07_stack["encryptor"].decrypt_envelope(
            envelope_cr,
            expected_owner_wallet=borrower_b.address,
            expected_document_type="CREDIT_REPORT",
        )


# ---------------------------------------------------------------------------
# 4. Sepolia Environment Guards (Block Local-Only Demo Endpoints & Cross-Chain)
# ---------------------------------------------------------------------------


def test_q07_sepolia_blocks_demo_time_oracle_and_cross_chain_calls(
    live_q07_stack: dict[str, Any],
) -> None:
    """Admin on Sepolia (11155111) is blocked from time-travel, mock Oracle, cross-chain, and unmapped draft routes."""
    client: TestClient = live_q07_stack["client"]
    admin = live_q07_stack["accounts"]["admin"]

    h_admin_sepolia = live_q07_stack["sign_in"](admin, chain_id=CHAIN_SEPOLIA)
    h_admin_local = live_q07_stack["sign_in"](admin, chain_id=CHAIN_LOCAL)

    # 1. Admin authenticated on Sepolia CANNOT call POST /api/demo/time
    r_time = client.post(
        "/api/demo/time",
        headers=h_admin_sepolia,
        json={"seconds": 86400, "network": "sepolia", "chain_id": CHAIN_SEPOLIA},
    )
    assert r_time.status_code == 403
    assert "local" in r_time.json()["detail"].lower()

    # 2. Admin authenticated on Sepolia CANNOT prepare MOCK_ORACLE_MULTIPLIER
    r_oracle = client.post(
        "/api/transactions/prepare",
        headers=h_admin_sepolia,
        json={
            "action": "MOCK_ORACLE_MULTIPLIER",
            "wallet_address": admin.address,
            "multiplier_bps": 6000,
            "network": "sepolia",
            "chain_id": CHAIN_SEPOLIA,
        },
    )
    assert r_oracle.status_code == 403
    assert "local" in r_oracle.json()["detail"].lower()

    # 3. Cross-chain session mismatch -> 403
    assert (
        client.post(
            "/api/demo/time?network=local",
            headers=h_admin_sepolia,
            json={"seconds": 3600},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/transactions/prepare?network=sepolia",
            headers=h_admin_local,
            json={
                "action": "FAUCET_MYUSDT",
                "wallet_address": admin.address,
                "amount_wad": str(100 * WAD),
            },
        ).status_code
        == 403
    )

    # 4. Legacy draft routes from early Excel (/api/demo/oracle-price, /api/demo/faucet) do not exist (404)
    # because oracle mock & faucet follow canonical L01 /api/transactions/prepare actions instead.
    assert client.post("/api/demo/oracle-price", headers=h_admin_sepolia, json={"bps": 6000}).status_code == 404
    assert client.post("/api/demo/faucet", headers=h_admin_sepolia, json={"amount_wad": str(100 * WAD)}).status_code == 404

    # 5. Checked-in Sepolia manifest contains all 7 deployed contracts & 4 verified smoke txHashes
    sepolia_manifest = json.loads(
        (PROJECT_ROOT / "deployments" / "sepolia.json").read_text(encoding="utf-8")
    )
    assert int(sepolia_manifest["chainId"]) == CHAIN_SEPOLIA
    for contract_name in CONTRACT_NAMES:
        entry = sepolia_manifest["contracts"][contract_name]
        assert Web3.is_address(entry["address"])
        assert str(entry["txHash"]).startswith("0x")
    smoke_by_action = {
        row["action"]: row
        for row in sepolia_manifest.get("smokeTestTransactions", [])
        if isinstance(row, dict) and "action" in row
    }
    for action_key in ("depositLender", "depositCollateral", "borrow", "repay"):
        assert action_key in smoke_by_action
        assert str(smoke_by_action[action_key]["txHash"]).startswith("0x")
        assert int(smoke_by_action[action_key]["status"]) == 1


# ---------------------------------------------------------------------------
# 5. IPFS Local Fallback & Offline Pinned-Content Verification
# ---------------------------------------------------------------------------


def test_q07_ipfs_pinata_outage_falls_back_to_kubo_and_offline_pinned_store(
    tmp_path: Path,
) -> None:
    """Pinata outage falls back to Kubo local node and offline pinned cache; unpinned CIDs fail honestly."""
    payload = b"Q07 IPFS offline fallback verification payload - Loan Agreement PDF bytes"
    expected_sha = sha256_bytes(payload)
    expected_cid = compute_cid_v1(payload)

    class _PinataDownKuboUpSession(requests.Session):
        def post(self, url: str, *args: Any, **kwargs: Any) -> requests.Response:
            if "pinata" in url:
                raise requests.ConnectionError("Simulated Pinata outage")
            if "/api/v0/add" in url:
                resp = requests.Response()
                resp.status_code = 200
                resp._content = json.dumps({"Name": "agreement.pdf", "Hash": expected_cid}).encode("utf-8")
                return resp
            if "/api/v0/cat" in url:
                resp = requests.Response()
                resp.status_code = 200
                resp._content = payload
                return resp
            raise AssertionError(f"Unexpected POST url: {url}")

        def get(self, url: str, *args: Any, **kwargs: Any) -> requests.Response:
            if "pinata" in url:
                raise requests.ConnectionError("Simulated Pinata gateway unreachable")
            if "127.0.0.1:8088" in url and expected_cid in url:
                resp = requests.Response()
                resp.status_code = 200
                resp._content = payload
                return resp
            resp = requests.Response()
            resp.status_code = 404
            return resp

    cfg_pinata_fallback = IPFSConfig(
        provider="pinata",
        pinata_jwt="dummy-jwt-for-outage-test",
        pinata_api_url="https://api.pinata.cloud",
        pinata_gateway_url="https://gateway.pinata.cloud/ipfs",
        kubo_api_url="http://127.0.0.1:5001",
        kubo_gateway_url="http://127.0.0.1:8088/ipfs",
        local_store_dir=tmp_path / "pinned_mirror",
        enable_local_fallback=True,
        mirror_pins_to_local_store=True,
    )
    client_kubo = IPFSClient(cfg_pinata_fallback, session=_PinataDownKuboUpSession())
    up = client_kubo.upload_bytes(payload, filename="agreement.pdf", content_type="application/pdf")
    assert up.provider_used == "kubo"
    assert up.cid == expected_cid
    assert up.sha256 == expected_sha

    ret_kubo = client_kubo.retrieve_bytes(expected_cid, expected_sha256=expected_sha)
    assert ret_kubo.provider_used == "kubo_gateway"
    assert ret_kubo.integrity_verified is True
    assert ret_kubo.cid_verified is True
    assert ret_kubo.content == payload

    class _TotallyOfflineSession(requests.Session):
        def post(self, url: str, *args: Any, **kwargs: Any) -> requests.Response:
            raise requests.ConnectionError("Offline mode")

        def get(self, url: str, *args: Any, **kwargs: Any) -> requests.Response:
            raise requests.ConnectionError("Offline mode")

    offline_client = IPFSClient(cfg_pinata_fallback, session=_TotallyOfflineSession())
    ret_offline = offline_client.retrieve_bytes(expected_cid, expected_sha256=expected_sha)
    assert ret_offline.provider_used == "local_store"
    assert ret_offline.integrity_verified is True
    assert ret_offline.cid_verified is True
    assert ret_offline.content == payload

    # Honest offline boundary: unpinned CID MUST fail cleanly with IPFSNotFoundError
    unpinned_cid = compute_cid_v1(b"this content was never pinned locally")
    with pytest.raises(IPFSNotFoundError):
        offline_client.retrieve_bytes(unpinned_cid)

    # Phase C: In "local_fallback" mode, already-pinned local_store CIDs must resolve
    # WITHOUT stalling on remote pinata_gateway HTTP timeouts.
    pinata_calls = {"count": 0}

    class _CountingLocalFallbackSession(requests.Session):
        def post(self, url: str, *args: Any, **kwargs: Any) -> requests.Response:
            raise requests.ConnectionError("Kubo RPC down")

        def get(self, url: str, *args: Any, **kwargs: Any) -> requests.Response:
            if "pinata" in url:
                pinata_calls["count"] += 1
                raise AssertionError("pinata_gateway must not be queried before local_store in local_fallback mode")
            raise requests.ConnectionError("Kubo gateway down")

    local_fb_client = IPFSClient(
        IPFSConfig(
            provider="local_fallback",
            pinata_gateway_url="https://gateway.pinata.cloud/ipfs",
            kubo_api_url="http://127.0.0.1:1",
            kubo_gateway_url="http://127.0.0.1:1/ipfs",
            local_store_dir=tmp_path / "pinned_mirror",
            enable_local_fallback=True,
        ),
        session=_CountingLocalFallbackSession(),
    )
    fast_local = local_fb_client.retrieve_bytes(expected_cid, expected_sha256=expected_sha)
    assert fast_local.provider_used == "local_store"
    assert pinata_calls["count"] == 0
