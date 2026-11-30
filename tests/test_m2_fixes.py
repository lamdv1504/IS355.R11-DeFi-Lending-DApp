"""Regression tests for M2 audit fixes (chunked Sepolia eth_getLogs, PDF auth signature, Pillow dep)."""

from __future__ import annotations

import base64
import zlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from eth_account import Account
from eth_account.messages import encode_defunct

from backend.config.settings import settings
from backend.security.auth import WalletAuthManager
from backend.services.credit_and_audit_ipfs import build_monthly_rate_entries
from backend.services.web3_service import Web3Service
from src.documents.loan_agreement_template import render_loan_agreement_pdf
from src.documents.schemas import build_sample_loan_agreement


class _FakeRangeLimitedEvent:
    """Simulates a public Sepolia RPC enforcing a strict eth_getLogs block-window cap."""

    def __init__(self, max_allowed_span: int, logs: list[dict[str, Any]]) -> None:
        self.max_allowed_span = max_allowed_span
        self.logs = logs
        self.calls: list[tuple[int, int | str]] = []

    def __call__(self) -> "_FakeRangeLimitedEvent":
        return self

    def get_logs(
        self,
        *,
        from_block: int,
        to_block: int | str,
        argument_filters: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        del argument_filters
        self.calls.append((from_block, to_block))
        if isinstance(to_block, str):
            raise RuntimeError("RPC error -32005: max block range limit 10000 exceeded")
        span = to_block - from_block + 1
        if span > self.max_allowed_span:
            raise RuntimeError(
                f"RPC error -32602: block range limit exceeded ({span} > {self.max_allowed_span})"
            )
        return [
            item
            for item in self.logs
            if from_block <= int(item["blockNumber"]) <= to_block
        ]


def _make_sepolia_web3_service(latest_block: int) -> Web3Service:
    fake_w3 = SimpleNamespace(
        eth=SimpleNamespace(block_number=latest_block, chain_id=11155111),
        to_checksum_address=lambda addr: addr,
        is_address=lambda addr: isinstance(addr, str) and addr.startswith("0x") and len(addr) == 42,
    )
    return Web3Service(network_name="sepolia", w3=fake_w3, app_settings=settings)


def _extract_pdf_text_bytes(pdf_bytes: bytes) -> bytes:
    """Decompress ASCII85+FlateDecode or raw FlateDecode streams in a ReportLab PDF."""
    chunks = [pdf_bytes]
    cursor = 0
    while True:
        start = pdf_bytes.find(b"stream", cursor)
        if start == -1:
            break
        stream_start = start + len(b"stream")
        if pdf_bytes[stream_start : stream_start + 2] == b"\r\n":
            stream_start += 2
        elif pdf_bytes[stream_start : stream_start + 1] == b"\n":
            stream_start += 1
        end = pdf_bytes.find(b"endstream", stream_start)
        if end == -1:
            break
        raw = pdf_bytes[stream_start:end].strip(b"\r\n")
        decoded = raw
        if decoded.endswith(b"~>"):
            try:
                decoded = base64.a85decode(decoded, adobe=True)
            except ValueError:
                pass
        try:
            chunks.append(zlib.decompress(decoded))
        except zlib.error:
            pass
        cursor = end + len(b"endstream")
    return b"\n".join(chunks)


def test_fetch_event_logs_chunks_wide_sepolia_range_and_deduplicates() -> None:
    service = _make_sepolia_web3_service(latest_block=12_236_514)
    sample_logs = [
        {"blockNumber": 12_224_588, "logIndex": 1, "transactionHash": "0x" + "11" * 32, "args": {"id": 1}},
        {"blockNumber": 12_224_588, "logIndex": 1, "transactionHash": "0x" + "11" * 32, "args": {"id": 1}},
        {"blockNumber": 12_231_000, "logIndex": 0, "transactionHash": "0x" + "22" * 32, "args": {"id": 2}},
        {"blockNumber": 12_236_500, "logIndex": 2, "transactionHash": "0x" + "33" * 32, "args": {"id": 3}},
    ]
    event = _FakeRangeLimitedEvent(max_allowed_span=5_000, logs=sample_logs)

    logs = service.fetch_event_logs(event, from_block=12_224_514, to_block="latest")

    assert [item["args"]["id"] for item in logs] == [1, 2, 3]
    assert event.calls == [
        (12_224_514, 12_229_513),
        (12_229_514, 12_234_513),
        (12_234_514, 12_236_514),
    ]


def test_fetch_event_logs_adaptively_halves_chunk_when_rpc_cap_is_stricter() -> None:
    service = _make_sepolia_web3_service(latest_block=12_230_513)
    sample_logs = [
        {"blockNumber": 12_224_600, "logIndex": 0, "transactionHash": "0x" + "aa" * 32, "args": {"n": 1}},
        {"blockNumber": 12_229_900, "logIndex": 0, "transactionHash": "0x" + "bb" * 32, "args": {"n": 2}},
    ]
    event = _FakeRangeLimitedEvent(max_allowed_span=2_000, logs=sample_logs)

    logs = service.fetch_event_logs(
        event,
        from_block=12_224_514,
        to_block="latest",
        max_block_span=5_000,
    )

    assert [item["args"]["n"] for item in logs] == [1, 2]
    # First attempt at 5000 fails -> halves to 2500 (fails) -> halves to 1250 (succeeds).
    assert event.calls[0] == (12_224_514, 12_229_513)
    assert event.calls[1] == (12_224_514, 12_227_013)
    assert event.calls[2] == (12_224_514, 12_225_763)
    assert event.calls[-1][1] == 12_230_513


def test_fetch_event_logs_returns_empty_when_from_block_after_latest() -> None:
    service = _make_sepolia_web3_service(latest_block=12_224_000)
    event = _FakeRangeLimitedEvent(max_allowed_span=5_000, logs=[])

    logs = service.fetch_event_logs(event, from_block=12_224_514, to_block="latest")

    assert logs == []
    assert event.calls == []


def test_fetch_event_logs_skips_pruned_eip4444_chunks_and_keeps_recent_logs() -> None:
    service = _make_sepolia_web3_service(latest_block=12_240_514)

    class _PrunedEvent:
        def __init__(self) -> None:
            self.calls: list[tuple[int, int]] = []

        def get_logs(self, *, from_block: int, to_block: int, argument_filters: dict[str, Any] | None = None):
            del argument_filters
            self.calls.append((from_block, to_block))
            if from_block < 12_234_514:
                raise RuntimeError("{'code': 4444, 'message': 'pruned history unavailable'}")
            return [{"blockNumber": 12_239_000, "logIndex": 0, "transactionHash": "0x" + "ef" * 32, "args": {"ok": True}}]

    event = _PrunedEvent()
    logs = service.fetch_event_logs(event, from_block=12_224_514, to_block="latest")
    assert len(logs) == 1
    assert logs[0]["args"]["ok"] is True
    assert event.calls[0] == (12_224_514, 12_229_513)
    assert event.calls[-1][1] == 12_240_514


def test_build_monthly_rate_entries_uses_chunked_sepolia_event_logs() -> None:
    service = _make_sepolia_web3_service(latest_block=12_236_514)
    rate_event = _FakeRangeLimitedEvent(
        max_allowed_span=5_000,
        logs=[
            {
                "blockNumber": 12_224_611,
                "logIndex": 4,
                "transactionHash": "0x" + "cd" * 32,
                "args": {
                    "timestamp": 1_795_700_000,
                    "utilizationBps": 2000,
                    "borrowAprBps": 700,
                    "supplyAprBps": 140,
                    "totalSuppliedWad": 500 * 10**18,
                    "totalBorrowedWad": 100 * 10**18,
                },
            }
        ],
    )
    fake_pool = SimpleNamespace(events=SimpleNamespace(InterestRateUpdated=rate_event))
    service.get_contract = lambda name: fake_pool  # type: ignore[method-assign]
    service.get_pool_info = lambda: {  # type: ignore[method-assign]
        "total_supplied": {"wad": str(500 * 10**18), "display": "500.000000"},
        "total_borrowed": {"wad": "0", "display": "0.000000"},
    }
    service.get_interest_rate_snapshot = lambda: {  # type: ignore[method-assign]
        "timestamp": 1_795_900_000,
        "utilization": {"bps": 0, "percent": 0.0},
        "borrow_apr": {"bps": 500, "percent": 5.0},
        "supply_apr": {"bps": 0, "percent": 0.0},
        "borrow_apy_reference": {"bps": 512, "percent": 5.1267},
        "supply_apy_reference": {"bps": 0, "percent": 0.0},
    }
    service.get_available_liquidity = lambda: {  # type: ignore[method-assign]
        "wad": str(500 * 10**18),
        "display": "500.000000",
    }

    entries = build_monthly_rate_entries(
        service,
        from_block=12_224_514,
        to_block="latest",
        seed_simulated_months=2,
    )

    assert len(rate_event.calls) == 3
    assert any(entry.data_kind == "ON_CHAIN" for entry in entries)


def test_wallet_auth_session_carries_eip191_signature_into_pdf(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import src.documents.loan_agreement_template as pdf_template

    signer = Account.create("m2-pdf-auth-sig-test")
    manager = WalletAuthManager(
        "m2-test-hmac-secret-at-least-32-bytes-long",
        domain="localhost",
        allowed_chain_ids=(31337, 11155111),
    )
    challenge = manager.issue_nonce(signer.address, 31337, domain="localhost")
    signed = signer.sign_message(encode_defunct(text=str(challenge["message"])))
    sig_hex = signed.signature.hex()
    if not sig_hex.startswith("0x"):
        sig_hex = f"0x{sig_hex}"

    session = manager.verify_signature(
        signer.address,
        31337,
        str(challenge["nonce"]),
        sig_hex,
        domain="localhost",
    )
    context = manager.verify_session(str(session["access_token"]))
    assert context.authenticated is True
    assert context.wallet_auth_signature == sig_hex

    # Force standard Type1 Helvetica encoding in this test so rendered PDF text streams are directly inspectable.
    monkeypatch.setattr(
        pdf_template, "_select_fonts", lambda: ("Helvetica", "Helvetica-Bold", False)
    )
    payload_without_sig = build_sample_loan_agreement(borrower_wallet=signer.address).model_copy(
        update={"wallet_auth_signature": None}
    )
    payload_with_sig = payload_without_sig.model_copy(
        update={"wallet_auth_signature": context.wallet_auth_signature}
    )
    pdf_without = render_loan_agreement_pdf(payload_without_sig)
    pdf_with = render_loan_agreement_pdf(payload_with_sig)
    assert pdf_with != pdf_without
    pdf_text = _extract_pdf_text_bytes(pdf_with)
    assert sig_hex[:24].encode("ascii") in pdf_text
    assert b"PENDING_WALLET_SIGNATURE" not in pdf_text


def test_requirements_txt_declares_pillow_explicitly() -> None:
    req_path = Path(__file__).resolve().parents[1] / "requirements.txt"
    lines = [
        line.strip().lower()
        for line in req_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    assert any(line.startswith("pillow") for line in lines)


def test_fetch_event_logs_recovers_eip4444_pruned_history_via_cached_fallback_rpc() -> None:
    fallback_calls: list[dict[str, Any]] = []
    borrower_addr = "0x3bEda0f07bf14749B907707b6D48135f2B1a73E7"
    other_addr = "0x70997970C51812dc3A010C7d01b50e0d17dc79C8"

    def _fallback_get_logs(params: dict[str, Any]) -> list[dict[str, Any]]:
        fallback_calls.append(dict(params))
        return [
            {
                "blockNumber": 12_224_611,
                "logIndex": 2,
                "transactionHash": "0x" + "aa" * 32,
                "args": {"borrower": borrower_addr, "amountWad": 100 * 10**18},
            },
            {
                "blockNumber": 12_224_612,
                "logIndex": 3,
                "transactionHash": "0x" + "bb" * 32,
                "args": {"borrower": other_addr, "amountWad": 50 * 10**18},
            },
        ]

    fake_primary_w3 = SimpleNamespace(
        eth=SimpleNamespace(block_number=12_240_514, chain_id=11155111),
        to_checksum_address=lambda addr: addr,
        is_address=lambda addr: isinstance(addr, str) and addr.startswith("0x") and len(addr) == 42,
    )
    fake_fallback_w3 = SimpleNamespace(eth=SimpleNamespace(get_logs=_fallback_get_logs))
    service = Web3Service(
        network_name="sepolia",
        w3=fake_primary_w3,
        fallback_logs_w3=fake_fallback_w3,
        app_settings=settings,
    )
    assert service._historical_block_windows == [(12_224_586, 12_224_613)]

    class _PrunedEventWithDecoder:
        address = "0x2BC016744561Dca45a1398dF4309572ccB66a0c1"

        def get_logs(self, *, from_block: int, to_block: int, argument_filters: dict[str, Any] | None = None):
            del argument_filters
            if from_block < 12_234_514:
                raise RuntimeError("{'code': 4444, 'message': 'pruned history unavailable'}")
            return []

        def process_receipt(self, receipt: dict[str, Any], errors: Any = None) -> list[dict[str, Any]]:
            del errors
            return list(receipt["logs"])

    event = _PrunedEventWithDecoder()
    first = service.fetch_event_logs(
        event,
        from_block=12_224_514,
        to_block="latest",
        argument_filters={"borrower": borrower_addr.lower()},
    )
    second = service.fetch_event_logs(
        event,
        from_block=12_224_514,
        to_block="latest",
        argument_filters={"borrower": other_addr},
    )

    # Only 1 fallback RPC call made across both queries thanks to window raw-log caching.
    assert len(fallback_calls) == 1
    assert fallback_calls[0]["fromBlock"] == 12_224_586
    assert fallback_calls[0]["toBlock"] == 12_224_613
    assert len(first) == 1 and first[0]["args"]["borrower"] == borrower_addr
    assert len(second) == 1 and second[0]["args"]["borrower"] == other_addr


def test_cors_exposes_x_content_sha256_for_browser_pdf_verification() -> None:
    from fastapi.testclient import TestClient

    from backend.main import create_app

    app = create_app()
    with TestClient(app) as client:
        resp = client.get("/health", headers={"Origin": "http://127.0.0.1:3000"})
        assert resp.status_code == 200
        exposed = resp.headers.get("access-control-expose-headers", "")
        assert "X-Content-SHA256" in exposed
