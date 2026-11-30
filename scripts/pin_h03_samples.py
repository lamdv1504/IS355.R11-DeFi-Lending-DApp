"""Pin the 4 static H03 sample artifacts to Pinata Cloud or IPFS Kubo without changing CIDs.

Unlike `scripts/verify_h03_ipfs.py --generate-samples` (which re-encrypts private samples
with fresh random AES-256-GCM nonces and therefore generates new CIDs), this script pins
the exact existing ciphertext/public files in `ipfs_storage/samples/` so deterministic
`ipfs_cid` values referenced by `sample_cids_manifest.json` and `frontend/src/data/l04-samples.json`
remain 100% intact.

Usage:
    # Check local deterministic integrity of all 4 static samples:
    python scripts/pin_h03_samples.py --check-only

    # Pin all 4 static samples to Pinata Cloud (requires PINATA_JWT or PINATA_API_KEY + SECRET in .env):
    python scripts/pin_h03_samples.py --provider pinata

    # Pin all 4 static samples to a running local IPFS Kubo daemon:
    python scripts/pin_h03_samples.py --provider kubo
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.ipfs import (  # noqa: E402
    IPFSClient,
    IPFSConfig,
    compute_cid_v1,
    is_valid_cid,
    sha256_bytes,
)

DEFAULT_MANIFEST_PATH = PROJECT_ROOT / "ipfs_storage" / "samples" / "sample_cids_manifest.json"
DEFAULT_H03_REPORT_PATH = PROJECT_ROOT / "reports" / "Hung" / "h03_ipfs_verification.json"


def _payload_path_for_doc(doc: Dict[str, Any], project_root: Path = PROJECT_ROOT) -> Path:
    rel = doc.get("sample_encrypted_file") if doc.get("encrypted_on_ipfs") else doc.get("sample_plaintext_file")
    if not rel:
        raise ValueError(f"Missing sample payload file path for {doc.get('document_type')}")
    return project_root / str(rel)


def verify_static_samples_integrity(
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    project_root: Path = PROJECT_ROOT,
) -> List[Dict[str, Any]]:
    """Verify all 4 H03 sample files on disk match their manifest SHA-256 and CIDv1."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checked: List[Dict[str, Any]] = []
    for doc in manifest.get("documents", []):
        payload_path = _payload_path_for_doc(doc, project_root=project_root)
        if not payload_path.is_file():
            raise FileNotFoundError(f"Missing H03 sample payload file: {payload_path}")
        raw = payload_path.read_bytes()
        actual_sha = sha256_bytes(raw)
        actual_cid = compute_cid_v1(raw)
        expected_sha = doc["ipfs_payload_sha256"]
        expected_cid = doc["ipfs_cid"]
        if actual_sha != expected_sha:
            raise ValueError(
                f"SHA-256 mismatch for {doc['document_type']} ({payload_path.name}): "
                f"expected={expected_sha}, actual={actual_sha}"
            )
        if actual_cid != expected_cid:
            raise ValueError(
                f"CIDv1 mismatch for {doc['document_type']} ({payload_path.name}): "
                f"expected={expected_cid}, actual={actual_cid}"
            )
        checked.append(
            {
                "document_type": doc["document_type"],
                "file": str(payload_path.relative_to(project_root)).replace("\\", "/"),
                "size_bytes": len(raw),
                "sha256": actual_sha,
                "ipfs_cid": actual_cid,
                "integrity_ok": True,
            }
        )
    return checked


def pin_static_samples(
    *,
    provider: str = "pinata",
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    h03_report_path: Path | None = DEFAULT_H03_REPORT_PATH,
    client: IPFSClient | None = None,
    project_root: Path = PROJECT_ROOT,
    write_updates: bool = True,
) -> Dict[str, Any]:
    """Pin the 4 existing static H03 samples to Pinata Cloud or Kubo without changing CIDs."""
    verify_static_samples_integrity(manifest_path=manifest_path, project_root=project_root)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    if client is None:
        base_cfg = IPFSConfig.from_env()
        if provider == "pinata" and not base_cfg.has_pinata_credentials:
            raise RuntimeError(
                "Thiếu PINATA_JWT (hoặc PINATA_API_KEY + PINATA_SECRET_API_KEY) trong .env. "
                "Tạo JWT miễn phí tại https://app.pinata.cloud/developers/api-keys, điền vào .env "
                "rồi chạy lại: python scripts/pin_h03_samples.py --provider pinata"
            )
        resolved_provider = provider
        if provider == "auto":
            resolved_provider = "pinata" if base_cfg.has_pinata_credentials else "kubo"
        cfg = IPFSConfig(
            provider=resolved_provider,
            kubo_api_url=base_cfg.kubo_api_url,
            kubo_gateway_url=base_cfg.kubo_gateway_url,
            pinata_api_url=base_cfg.pinata_api_url,
            pinata_gateway_url=base_cfg.pinata_gateway_url,
            pinata_jwt=base_cfg.pinata_jwt,
            pinata_api_key=base_cfg.pinata_api_key,
            pinata_secret_api_key=base_cfg.pinata_secret_api_key,
            local_store_dir=base_cfg.local_store_dir,
            request_timeout_seconds=base_cfg.request_timeout_seconds,
            enable_local_fallback=False,
            mirror_pins_to_local_store=True,
        )
        client = IPFSClient(config=cfg)

    pinned_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pinned_records: List[Dict[str, Any]] = []

    for doc in manifest["documents"]:
        payload_path = _payload_path_for_doc(doc, project_root=project_root)
        raw = payload_path.read_bytes()
        expected_sha = doc["ipfs_payload_sha256"]
        expected_cid = doc["ipfs_cid"]

        upload = client.upload_bytes(
            raw,
            filename=payload_path.name,
            content_type="application/json",
            metadata={
                "task": "H03",
                "document_type": doc["document_type"],
                "visibility": doc["visibility"],
                "data_kind": doc.get("data_kind", "SIMULATED"),
                "deterministic_cid_v1": expected_cid,
            },
            pin=True,
            is_encrypted=bool(doc.get("encrypted_on_ipfs")),
        )
        if not is_valid_cid(upload.cid):
            raise ValueError(f"Provider returned invalid CID for {doc['document_type']}: {upload.cid}")
        if upload.sha256 != expected_sha:
            raise ValueError(f"Upload SHA-256 mismatch for {doc['document_type']}")
        if upload.provider_used == "kubo" and upload.cid != expected_cid:
            raise ValueError(
                f"Kubo CID mismatch for {doc['document_type']}: expected={expected_cid}, actual={upload.cid}"
            )

        doc["provider_used"] = upload.provider_used
        doc["gateway_url"] = upload.gateway_url
        if upload.provider_used == "pinata":
            doc["pinata_cid"] = upload.cid
            doc["pinata_gateway_url"] = upload.gateway_url
            doc["pinata_pinned_at_utc"] = pinned_at
        elif upload.provider_used == "kubo":
            doc["kubo_pinned_at_utc"] = pinned_at

        pinned_records.append(
            {
                "document_type": doc["document_type"],
                "file": payload_path.name,
                "provider_used": upload.provider_used,
                "deterministic_cid_v1": expected_cid,
                "pinned_cid": upload.cid,
                "sha256": upload.sha256,
                "gateway_url": upload.gateway_url,
            }
        )

    summary = {
        "pinned_at_utc": pinned_at,
        "provider_used": pinned_records[0]["provider_used"] if pinned_records else provider,
        "total_pinned": len(pinned_records),
        "records": pinned_records,
    }

    if write_updates:
        if summary["provider_used"] == "pinata":
            manifest["verification_status"] = "LIVE_PINATA_AND_KUBO_VERIFIED"
            manifest["live_pinata_proof"] = summary
        elif summary["provider_used"] == "kubo":
            manifest["verification_status"] = "LIVE_IPFS_PINNED_AND_VERIFIED"
            manifest["live_kubo_samples_proof"] = summary

        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        if h03_report_path and h03_report_path.is_file():
            report = json.loads(h03_report_path.read_text(encoding="utf-8"))
            report["verification_status"] = manifest["verification_status"]
            report["documents"] = manifest["documents"]
            if summary["provider_used"] == "pinata":
                report["live_pinata_proof"] = summary
            elif summary["provider_used"] == "kubo":
                report["live_kubo_samples_proof"] = summary
            h03_report_path.write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Pin the 4 existing H03 static samples to Pinata Cloud or Kubo without changing CIDs."
    )
    parser.add_argument(
        "--provider",
        choices=("pinata", "kubo", "auto"),
        default="pinata",
        help="Target live IPFS pinning provider (default: pinata).",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Only verify on-disk integrity (SHA-256 + CIDv1) of the 4 static sample files.",
    )
    args = parser.parse_args()

    if args.check_only:
        checked = verify_static_samples_integrity()
        print(f"[H03] Integrity verified for {len(checked)}/4 static sample files:")
        for item in checked:
            print(f"  - {item['document_type']:17s} | CID={item['ipfs_cid']} | {item['size_bytes']} bytes")
        return 0

    try:
        summary = pin_static_samples(provider=args.provider)
    except RuntimeError as exc:
        print(f"[H03-PIN] {exc}", file=sys.stderr)
        return 2

    print(f"[H03-PIN] Pinned {summary['total_pinned']}/4 samples via {summary['provider_used']}:")
    for rec in summary["records"]:
        print(f"  - {rec['document_type']:17s} | {rec['pinned_cid']} | {rec['gateway_url']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
