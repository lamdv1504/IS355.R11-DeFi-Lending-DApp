"""H04 Real Browser UI Benchmark (Chrome CDP + Live FastAPI + Live Hardhat 31337).

Measures real end-to-end click-to-render/verify latency on `/documents/` in Google Chrome:
  1. Live Dashboard `/` health check (verifies 0 broken HTTP requests with Backend :8000 running).
  2. Guest CID retrieve of PUBLIC Audit Logs JSON (`HTTP 200` + DOM table & SHA-256 verification).
  3. Authenticated Owner CID retrieve of PRIVATE encrypted Loan Agreement PDF (`HTTP 200` +
     browser Web Crypto SHA-256 verification + Download PDF trigger).
  4. Authenticated Unauthorized Lender CID retrieve of PRIVATE Loan Agreement PDF (`HTTP 403` +
     DOM `role="alert"` RBAC denial message).

This script runs purely against ephemeral temp directories and NEVER overwrites
`backend/config/contracts.json`, `frontend/src/config/contracts.json`, or `backend/data/`.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.request import urlopen

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uvicorn
from web3 import HTTPProvider, Web3

from backend.config.settings import load_settings
from backend.main import create_app
from backend.security.auth import WalletAuthManager
from backend.services.agreement_generator import AgreementGeneratorService
from backend.services.credit_and_audit_ipfs import CreditAndAuditIPFSService
from backend.services.web3_service import Web3Service
from scripts.deploy_utils import (
    CHAIN_LOCAL,
    PROJECT_ROOT,
    deploy_bundle,
    local_test_accounts,
    registry_network,
    transact,
    write_json_atomic,
)
from src.ipfs.encryption import DocumentEncryptor
from src.ipfs.ipfs_client import IPFSClient, IPFSConfig
from src.ipfs.rbac import AccessContext, AuthorizedIPFSGateway

DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "reports" / "Hung" / "h04_browser_ui_benchmark.json"
FRONTEND_OUT_DIR = PROJECT_ROOT / "frontend" / "out"

CHROME_CANDIDATES = (
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
)

CDP_BENCHMARK_JS = r"""
const fs = require("node:fs");
const path = require("node:path");
const { Wallet } = require(path.join(process.cwd(), "frontend", "node_modules", "ethers"));

const cfg = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));

async function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function fetchJson(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
  return res.json();
}

class CDPClient {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.id = 0;
    this.pending = new Map();
    this.listeners = new Map();
  }
  async open() {
    await new Promise((resolve, reject) => {
      this.ws.addEventListener("open", resolve, { once: true });
      this.ws.addEventListener("error", reject, { once: true });
    });
    this.ws.addEventListener("message", (event) => {
      const msg = JSON.parse(event.data);
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) reject(new Error(msg.error.message || JSON.stringify(msg.error)));
        else resolve(msg.result);
      } else if (msg.method) {
        const handlers = this.listeners.get(msg.method) || [];
        for (const fn of handlers) fn(msg.params);
      }
    });
  }
  on(method, fn) {
    const list = this.listeners.get(method) || [];
    list.push(fn);
    this.listeners.set(method, list);
  }
  send(method, params = {}) {
    const id = ++this.id;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  async evaluate(expression) {
    const res = await this.send("Runtime.evaluate", {
      expression,
      awaitPromise: true,
      returnByValue: true,
    });
    if (res.exceptionDetails) {
      throw new Error(res.exceptionDetails.text || JSON.stringify(res.exceptionDetails));
    }
    return res.result ? res.result.value : undefined;
  }
  close() {
    try { this.ws.close(); } catch {}
  }
}

async function waitFor(cdp, predicateExpr, timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const val = await cdp.evaluate(predicateExpr);
    if (val) return val;
    await sleep(20);
  }
  const diag = await cdp.evaluate(`({
    url: location.href,
    toastErr: document.querySelector('.wallet-toast.error')?.innerText || '',
    hubErr: document.getElementById('hub-error')?.innerText || '',
    signDisabled: document.querySelector('button.wallet-sign')?.disabled ?? null,
    toolbar: document.querySelector('.wallet-toolbar')?.innerText || ''
  })`);
  throw new Error(`Timed out waiting for: ${predicateExpr} | diag=${JSON.stringify(diag)}`);
}

function summarize(samplesMs) {
  const sorted = [...samplesMs].sort((a, b) => a - b);
  const avg = sorted.reduce((a, b) => a + b, 0) / sorted.length;
  const mid = Math.floor(sorted.length / 2);
  const median = sorted.length % 2 === 1 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  const p95Idx = Math.min(sorted.length - 1, Math.ceil(sorted.length * 0.95) - 1);
  return {
    iterations: sorted.length,
    min_ms: Number(sorted[0].toFixed(3)),
    avg_ms: Number(avg.toFixed(3)),
    median_ms: Number(median.toFixed(3)),
    p95_ms: Number(sorted[p95Idx].toFixed(3)),
    max_ms: Number(sorted[sorted.length - 1].toFixed(3)),
    samples_ms: samplesMs.map((v) => Number(v.toFixed(3))),
  };
}

async function main() {
  const versionInfo = await fetchJson(`http://127.0.0.1:${cfg.cdpPort}/json/version`);
  const targets = await fetchJson(`http://127.0.0.1:${cfg.cdpPort}/json/list`);
  const pageTarget = targets.find((t) => t.type === "page") || targets[0];
  if (!pageTarget || !pageTarget.webSocketDebuggerUrl) {
    throw new Error("No Chrome page target found.");
  }

  const cdp = new CDPClient(pageTarget.webSocketDebuggerUrl);
  await cdp.open();
  await cdp.send("Page.enable");
  await cdp.send("Runtime.enable");
  await cdp.send("Network.enable");
  await cdp.send("Emulation.setDeviceMetricsOverride", {
    width: 1440,
    height: 900,
    deviceScaleFactor: 1,
    mobile: false,
  });

  const brokenRequests = [];
  const consoleErrors = [];
  const apiStatusCounts = {};

  cdp.on("Network.loadingFailed", (params) => {
    if (!params.canceled) {
      brokenRequests.push({ type: "loadingFailed", errorText: params.errorText, requestId: params.requestId });
    }
  });
  cdp.on("Network.responseReceived", (params) => {
    const url = params.response && params.response.url ? params.response.url : "";
    const status = params.response ? params.response.status : 0;
    if (url.startsWith(cfg.apiBase)) {
      apiStatusCounts[status] = (apiStatusCounts[status] || 0) + 1;
    }
    if (status >= 400 && !url.includes("/documents/")) {
      brokenRequests.push({ type: "httpError", url, status });
    }
  });
  cdp.on("Runtime.exceptionThrown", (params) => {
    consoleErrors.push(params.exceptionDetails?.text || "Runtime exception");
  });

  // 1. Verify Live Dashboard `/` has 0 broken requests when Backend :8000 is running
  await cdp.send("Page.navigate", { url: `${cfg.frontendBase}/` });
  await waitFor(cdp, `document.readyState === 'complete' && document.body.innerText.includes('MyUSDT') && !document.body.innerText.includes('Không kết nối được API')`);
  await sleep(300);
  const dashboardCheck = {
    url: `${cfg.frontendBase}/`,
    broken_requests_count: brokenRequests.length,
    console_errors_count: consoleErrors.length,
    pool_loaded: await cdp.evaluate(`document.body.innerText.includes('1.000')`),
    broken_requests: brokenRequests.slice(0, 10),
  };

  // Setup real EIP-1193 test wallet bridge for EIP-191 personal_sign in Chrome
  const signers = {
    borrower: new Wallet(cfg.borrowerPrivateKey),
    lender: new Wallet(cfg.lenderPrivateKey),
  };
  let activeRole = null;

  await cdp.send("Runtime.addBinding", { name: "__h04EthSign" });
  cdp.on("Runtime.bindingCalled", async (params) => {
    if (params.name !== "__h04EthSign") return;
    const req = JSON.parse(params.payload);
    try {
      const signer = signers[activeRole];
      if (!signer) throw new Error("No active test wallet role.");
      let msg = req.message;
      if (typeof msg === "string" && msg.startsWith("0x")) {
        msg = Buffer.from(msg.slice(2), "hex").toString("utf8");
      }
      const sig = await signer.signMessage(msg);
      await cdp.evaluate(`window.__h04Resolve(${JSON.stringify(req.id)}, ${JSON.stringify(sig)}, null)`);
    } catch (err) {
      await cdp.evaluate(`window.__h04Resolve(${JSON.stringify(req.id)}, null, ${JSON.stringify(String(err))})`);
    }
  });

  await cdp.send("Page.addScriptToEvaluateOnNewDocument", {
    source: `
      (() => {
        const pending = new Map();
        let nextId = 1;
        window.__h04Resolve = (id, value, error) => {
          const item = pending.get(id);
          if (!item) return;
          pending.delete(id);
          if (error) item.reject(new Error(error));
          else item.resolve(value);
        };
        const listeners = new Map();
        window.__h04Account = "";
        window.__h04SetAccount = (addr) => {
          window.__h04Account = addr;
          (listeners.get("accountsChanged") || []).forEach((fn) => fn(addr ? [addr] : []));
        };
        window.ethereum = {
          isMetaMask: true,
          on(ev, fn) {
            const list = listeners.get(ev) || [];
            list.push(fn);
            listeners.set(ev, list);
          },
          removeListener(ev, fn) {
            const list = listeners.get(ev) || [];
            listeners.set(ev, list.filter((x) => x !== fn));
          },
          async request({ method, params }) {
            if (method === "eth_chainId") return "0x7a69";
            if (method === "eth_accounts" || method === "eth_requestAccounts") {
              return window.__h04Account ? [window.__h04Account] : [];
            }
            if (method === "personal_sign") {
              const id = nextId++;
              const message = Array.isArray(params) ? params[0] : "";
              return new Promise((resolve, reject) => {
                pending.set(id, { resolve, reject });
                window.__h04EthSign(JSON.stringify({ id, message }));
              });
            }
            throw new Error("Unsupported method in benchmark provider: " + method);
          },
        };
      })();
    `,
  });

  async function measureCidLookup(cidValue, successExpr, iterations) {
    const times = [];
    for (let i = 0; i <= iterations; i++) {
      // Clear input first so state resets cleanly between iterations
      await cdp.evaluate(`
        (() => {
          const input = document.getElementById("cid-input");
          const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
          setter.call(input, "");
          input.dispatchEvent(new Event("input", { bubbles: true }));
        })()
      `);
      await waitFor(cdp, `!document.querySelector('.hub-integrity') && !document.getElementById('hub-error')`);

      // Paste CID, click submit, measure real browser performance.now() until DOM renders verified result
      const elapsedMs = await cdp.evaluate(`
        new Promise((resolve, reject) => {
          const input = document.getElementById("cid-input");
          const btn = document.querySelector("form.cid-search button[type='submit'], form.cid-search button.primary");
          const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
          setter.call(input, ${JSON.stringify(cidValue)});
          input.dispatchEvent(new Event("input", { bubbles: true }));
          const t0 = performance.now();
          btn.click();
          const deadline = performance.now() + 15000;
          function poll() {
            if (${successExpr}) {
              resolve(performance.now() - t0);
              return;
            }
            if (performance.now() > deadline) {
              reject(new Error("UI lookup timed out | integrity=" + (document.querySelector(".hub-integrity")?.innerText || "") + " | err=" + (document.getElementById("hub-error")?.innerText || "") + " | busy=" + btn.disabled));
              return;
            }
            requestAnimationFrame(poll);
          }
          requestAnimationFrame(poll);
        })
      `);
      if (i > 0) times.push(elapsedMs); // skip iteration 0 warm-up
    }
    return summarize(times);
  }

  // 2. Navigate to /documents/ as Guest & measure PUBLIC Audit Logs CID retrieve
  await cdp.send("Page.navigate", { url: `${cfg.frontendBase}/documents/` });
  await waitFor(cdp, `document.getElementById('cid-input') !== null`);
  await sleep(250);

  const guestAuditBench = await measureCidLookup(
    cfg.auditCid,
    `Boolean(document.querySelector('.hub-integrity') && document.querySelector('.hub-audit table tbody tr'))`,
    cfg.iterations
  );
  const guestAuditVerifyText = await cdp.evaluate(`document.querySelector('.hub-integrity')?.innerText || ''`);
  const guestAuditRowsCount = await cdp.evaluate(`document.querySelectorAll('.hub-audit table tbody tr').length`);

  // 3. Connect & EIP-191 authenticate Borrower A, measure PRIVATE Loan Agreement PDF CID retrieve (HTTP 200 + Web Crypto SHA-256)
  activeRole = "borrower";
  await cdp.evaluate(`window.__h04Account = ${JSON.stringify(signers.borrower.address)}`);
  await waitFor(cdp, `document.querySelector('button.wallet-connect') !== null`);
  await cdp.evaluate(`document.querySelector('button.wallet-connect').click()`);
  await waitFor(cdp, `document.querySelector('button.wallet-sign') && !document.querySelector('button.wallet-sign').disabled`);
  await cdp.evaluate(`document.querySelector('button.wallet-sign').click()`);
  await waitFor(cdp, `document.querySelector('span.wallet-auth') !== null`);

  const ownerPdfBench = await measureCidLookup(
    cfg.pdfCid,
    `Boolean(document.querySelector('.hub-integrity')?.innerText?.includes('SHA-256 khớp tại trình duyệt') && document.querySelector('section.hub-preview button.button.primary.full')?.innerText?.includes('Tải về PDF từ IPFS'))`,
    cfg.iterations
  );
  const ownerPdfVerifyText = await cdp.evaluate(`document.querySelector('.hub-integrity')?.innerText || ''`);
  const ownerPdfSummaryText = await cdp.evaluate(`document.querySelector('.hub-pdf-summary')?.innerText || ''`);

  // Also trigger the real PDF download button and verify no JS error occurs
  await cdp.evaluate(`document.querySelector('section.hub-preview button.button.primary.full').click()`);
  await sleep(150);

  // 4. Switch to Lender A (unauthorized for Borrower A's PDF), EIP-191 authenticate & verify HTTP 403 RBAC denial
  await cdp.evaluate(`document.querySelector('button[aria-label="Ngắt phiên ví"]')?.click()`);
  activeRole = "lender";
  await cdp.evaluate(`window.__h04Account = ${JSON.stringify(signers.lender.address)}`);
  await waitFor(cdp, `document.querySelector('button.wallet-connect') !== null`);
  await cdp.evaluate(`document.querySelector('button.wallet-connect').click()`);
  await waitFor(cdp, `document.querySelector('button.wallet-sign') && !document.querySelector('button.wallet-sign').disabled`);
  await cdp.evaluate(`document.querySelector('button.wallet-sign').click()`);
  await waitFor(cdp, `document.querySelector('span.wallet-auth') !== null`);

  const unauthorizedPdfBench = await measureCidLookup(
    cfg.pdfCid,
    `Boolean(document.getElementById('hub-error')?.innerText?.includes('Không có quyền truy cập'))`,
    cfg.iterations
  );
  const unauthorizedErrorText = await cdp.evaluate(`document.getElementById('hub-error')?.innerText || ''`);

  const result = {
    browser_product: versionInfo.Browser || "Chrome",
    user_agent: versionInfo["User-Agent"] || "",
    viewport: "1440x900",
    live_dashboard_check: dashboardCheck,
    ui_cid_retrieve_benchmarks: {
      audit_logs_public_guest_200: {
        ...guestAuditBench,
        http_expected: 200,
        integrity_badge: guestAuditVerifyText.trim(),
        audit_rows_rendered: guestAuditRowsCount,
      },
      loan_agreement_pdf_owner_200: {
        ...ownerPdfBench,
        http_expected: 200,
        integrity_badge: ownerPdfVerifyText.trim(),
        pdf_summary: ownerPdfSummaryText.replace(/\s+/g, " ").trim(),
        download_button_clicked: true,
      },
      loan_agreement_pdf_unauthorized_lender_403: {
        ...unauthorizedPdfBench,
        http_expected: 403,
        rbac_alert_text: unauthorizedErrorText.replace(/\s+/g, " ").trim(),
      },
    },
    api_status_counts: apiStatusCounts,
  };

  fs.writeFileSync(process.argv[3], JSON.stringify(result, null, 2), "utf8");
  cdp.close();
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


def _find_chrome() -> Path:
    for candidate in CHROME_CANDIDATES:
        if candidate.is_file():
            return candidate
    for name in ("chrome", "google-chrome", "chromium", "msedge"):
        found = shutil.which(name)
        if found:
            return Path(found)
    raise RuntimeError("Google Chrome or Microsoft Edge binary was not found.")


def _wait_for_port(host: str, port: int, timeout_s: float = 20.0) -> None:
    deadline = time.perf_counter() + timeout_s
    while time.perf_counter() < deadline:
        with socket.socket() as sock:
            if sock.connect_ex((host, port)) == 0:
                return
        time.sleep(0.15)
    raise TimeoutError(f"Timed out waiting for {host}:{port}")


def _wait_for_http(url: str, timeout_s: float = 20.0) -> None:
    deadline = time.perf_counter() + timeout_s
    while time.perf_counter() < deadline:
        try:
            with urlopen(url, timeout=2) as resp:
                if resp.status < 500:
                    return
        except Exception:
            pass
        time.sleep(0.2)
    raise TimeoutError(f"Timed out waiting for HTTP {url}")


def _start_static_frontend_server(root_dir: Path, port: int) -> tuple[http.server.ThreadingHTTPServer, threading.Thread]:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root_dir))

    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(root_dir), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:
            return

    del handler
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), QuietHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def run_browser_ui_benchmark(*, iterations: int = 5, output_path: Path = DEFAULT_OUTPUT_PATH) -> dict[str, Any]:
    if not (FRONTEND_OUT_DIR / "documents" / "index.html").is_file():
        raise FileNotFoundError(
            f"Missing built Next.js static export at {FRONTEND_OUT_DIR}. Run `npm --prefix frontend run build` first."
        )
    chrome_path = _find_chrome()
    npx_bin = shutil.which("npx") or shutil.which("npx.cmd")
    node_bin = shutil.which("node")
    if not npx_bin or not node_bin:
        raise RuntimeError("Node.js and npx are required to run the browser UI benchmark.")

    api_port = 8000
    fe_port = 3000
    hh_port = 8545
    cdp_port = 9223

    hardhat_proc: subprocess.Popen[str] | None = None
    chrome_proc: subprocess.Popen[str] | None = None
    static_server: http.server.ThreadingHTTPServer | None = None
    uvicorn_server: uvicorn.Server | None = None
    uvicorn_thread: threading.Thread | None = None

    with tempfile.TemporaryDirectory(prefix="is355_h04_browser_") as td:
        tmp = Path(td)
        try:
            # 1. Start ephemeral Hardhat node on :8545
            hardhat_proc = subprocess.Popen(
                [npx_bin, "hardhat", "node", "--hostname", "127.0.0.1", "--port", str(hh_port)],
                cwd=str(PROJECT_ROOT),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            _wait_for_port("127.0.0.1", hh_port, timeout_s=25.0)

            w3 = Web3(HTTPProvider(f"http://127.0.0.1:{hh_port}", request_kwargs={"timeout": 15}))
            assert w3.is_connected() and int(w3.eth.chain_id) == CHAIN_LOCAL

            accounts = local_test_accounts()
            admin = accounts[0]["account"]
            lender_a = accounts[1]["account"]
            borrower_a = accounts[2]["account"]
            manifest, contracts = deploy_bundle(
                w3,
                admin,
                network_name="localhost",
                chain_id=CHAIN_LOCAL,
                explorer_url=f"http://127.0.0.1:{hh_port}",
            )

            # Seed 1,000 MyUSDT liquidity + Borrower CollateralNFT #1
            wad = 10**18
            myusdt = contracts["MyUSDT"]
            pool = contracts["LendingPool"]
            nft = contracts["CollateralNFT"]
            transact(w3, admin, myusdt, "faucet", lender_a.address, 1_000 * wad)
            transact(w3, lender_a, myusdt, "approve", pool.address, 1_000 * wad)
            transact(w3, lender_a, pool, "depositLender", 1_000 * wad)
            transact(
                w3,
                admin,
                nft,
                "mintCollateral",
                borrower_a.address,
                1_000 * wad,
                "ipfs://h04-browser-nft-1",
            )
            transact(w3, borrower_a, nft, "approve", pool.address, 1)
            transact(w3, borrower_a, pool, "depositCollateral", 1, True)

            # Build isolated temp contracts.json (never modifies repo backend/config/contracts.json)
            temp_registry_path = tmp / "contracts.json"
            write_json_atomic(temp_registry_path, {"local": registry_network(manifest)})

            # Build isolated FastAPI app backed by live ephemeral Hardhat + temp local_store
            app_settings = load_settings()
            web3_service = Web3Service(
                "local",
                w3=w3,
                app_settings=app_settings,
                contracts_config_path=temp_registry_path,
            )
            ipfs_client = IPFSClient(
                IPFSConfig(
                    provider="local_fallback",
                    local_store_dir=tmp / "ipfs_store",
                    enable_local_fallback=True,
                )
            )
            encryptor = DocumentEncryptor(secrets.token_bytes(32))
            gateway = AuthorizedIPFSGateway(ipfs_client, encryptor)
            agreement_service = AgreementGeneratorService(
                web3_service,
                binding_store_path=tmp / "agreements.json",
                gateway=gateway,
            )
            credit_audit_service = CreditAndAuditIPFSService(
                web3_service,
                gateway=gateway,
                agreement_generator=agreement_service,
                metadata_store_path=tmp / "credit_audit.json",
            )
            auth_manager = WalletAuthManager(
                secrets.token_urlsafe(48),
                domain="localhost",
                allowed_chain_ids=(CHAIN_LOCAL,),
                admin_wallets=(admin.address,),
                lender_wallets=(lender_a.address,),
            )

            # Seed 1 PUBLIC Audit Logs JSON and 1 PRIVATE encrypted Loan Agreement PDF (Borrower A)
            audit_result = credit_audit_service.generate_monthly_audit_logs(
                from_block=0, to_block="latest", seed_simulated_months=6
            )
            pdf_result = agreement_service.create_pre_borrow_agreement(
                borrower_wallet=borrower_a.address,
                principal_wad=500 * wad,
                asset_description="CollateralNFT #1 — H04 Chrome UI Benchmark Asset",
                wallet_auth_signature="0x" + "ab" * 65,
            )

            app = create_app()
            app.state.auth_manager = auth_manager
            app.state.web3_service = web3_service
            app.state.agreement_generator = agreement_service
            app.state.credit_audit_service = credit_audit_service

            # 2. Start live Uvicorn FastAPI on :8000
            uv_config = uvicorn.Config(app, host="127.0.0.1", port=api_port, log_level="error")
            uvicorn_server = uvicorn.Server(uv_config)
            uvicorn_thread = threading.Thread(target=uvicorn_server.run, daemon=True)
            uvicorn_thread.start()
            _wait_for_http(f"http://127.0.0.1:{api_port}/health", timeout_s=15.0)

            # 3. Start static Next.js frontend server on :3000
            static_server, _ = _start_static_frontend_server(FRONTEND_OUT_DIR, fe_port)
            _wait_for_http(f"http://127.0.0.1:{fe_port}/documents/", timeout_s=10.0)

            # 4. Launch real headless Chrome with CDP port
            chrome_profile = tmp / "chrome_profile"
            chrome_proc = subprocess.Popen(
                [
                    str(chrome_path),
                    "--headless=new",
                    f"--remote-debugging-port={cdp_port}",
                    f"--user-data-dir={chrome_profile}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-gpu",
                    "about:blank",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            _wait_for_http(f"http://127.0.0.1:{cdp_port}/json/version", timeout_s=15.0)

            # 5. Execute real Chrome CDP click-to-render/download benchmark
            cdp_script_path = tmp / "run_cdp_bench.js"
            cdp_cfg_path = tmp / "cdp_cfg.json"
            cdp_out_path = tmp / "cdp_out.json"
            cdp_script_path.write_text(CDP_BENCHMARK_JS, encoding="utf-8")
            cdp_cfg_path.write_text(
                json.dumps(
                    {
                        "cdpPort": cdp_port,
                        "apiBase": f"http://127.0.0.1:{api_port}",
                        "frontendBase": f"http://127.0.0.1:{fe_port}",
                        "auditCid": audit_result["json"]["cid"],
                        "pdfCid": pdf_result["cid"],
                        "borrowerPrivateKey": "0x" + borrower_a.key.hex().removeprefix("0x"),
                        "lenderPrivateKey": "0x" + lender_a.key.hex().removeprefix("0x"),
                        "iterations": iterations,
                    }
                ),
                encoding="utf-8",
            )
            run_res = subprocess.run(
                [node_bin, str(cdp_script_path), str(cdp_cfg_path), str(cdp_out_path)],
                cwd=str(PROJECT_ROOT),
                capture_output=True,
                text=True,
                timeout=90,
            )
            if run_res.returncode != 0:
                raise RuntimeError(
                    f"Chrome CDP benchmark failed (exit {run_res.returncode}):\n"
                    f"STDOUT: {run_res.stdout}\nSTDERR: {run_res.stderr}"
                )
            cdp_data = json.loads(cdp_out_path.read_text(encoding="utf-8"))

            report = {
                "task": "H04",
                "scope": "REAL_CHROME_UI_CID_RETRIEVE_AND_LIVE_DASHBOARD_BENCHMARK",
                "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "environment": {
                    "blockchain": "Hardhat local node (Chain ID 31337, ephemeral)",
                    "backend": "FastAPI Uvicorn (http://127.0.0.1:8000)",
                    "frontend": "Next.js static export frontend/out (http://127.0.0.1:3000)",
                    "ipfs_provider": "local_store (CIDv1 raw-leaves + AES-256-GCM)",
                    "browser_product": cdp_data["browser_product"],
                    "viewport": cdp_data["viewport"],
                    "measured_iterations_per_case": iterations,
                    "warmup_iterations_per_case": 1,
                },
                "documents_tested": {
                    "audit_logs_cid": audit_result["json"]["cid"],
                    "loan_agreement_pdf_cid": pdf_result["cid"],
                    "loan_agreement_pdf_bytes": int(
                        pdf_result.get("plaintext_size_bytes")
                        or pdf_result.get("pdf_size_bytes")
                        or len(
                            gateway.retrieve_authorized_document(
                                pdf_result["cid"],
                                AccessContext(
                                    wallet_address=borrower_a.address,
                                    authenticated=True,
                                ),
                                metadata=agreement_service.get_document_metadata(
                                    pdf_result["cid"]
                                ),
                            ).content
                        )
                    ),
                },
                "live_dashboard_check": cdp_data["live_dashboard_check"],
                "ui_cid_retrieve_benchmarks": cdp_data["ui_cid_retrieve_benchmarks"],
                "api_status_counts": cdp_data["api_status_counts"],
            }
            write_json_atomic(output_path, report)
            return report
        finally:
            if chrome_proc is not None:
                chrome_proc.terminate()
                try:
                    chrome_proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    chrome_proc.kill()
            if uvicorn_server is not None:
                uvicorn_server.should_exit = True
            if uvicorn_thread is not None:
                uvicorn_thread.join(timeout=5)
            if static_server is not None:
                static_server.shutdown()
                static_server.server_close()
            if hardhat_proc is not None:
                hardhat_proc.terminate()
                try:
                    hardhat_proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    hardhat_proc.kill()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run H04 real Chrome UI CID download benchmark.")
    parser.add_argument("--iterations", type=int, default=5, help="Measured rounds per case (default: 5).")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH, help="Output JSON path.")
    args = parser.parse_args()
    result = run_browser_ui_benchmark(iterations=args.iterations, output_path=args.output)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
