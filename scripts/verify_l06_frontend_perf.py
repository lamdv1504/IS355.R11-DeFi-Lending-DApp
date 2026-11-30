"""Measure live 4-route frontend performance & health in real headless Chrome (CDP).

Verifies all 4 routes (`/`, `/borrow/`, `/documents/`, `/analytics/`) at Desktop (1440x900)
and Mobile (390x844) against live ephemeral Hardhat (:8545) + FastAPI (:8000) + static
`frontend/out` (:3000):
  - `broken_requests == 0` and `console_errors == 0` across all 4 routes
  - Exact JS parsed KiB (initial HTML-referenced JS vs total JS after lazy-loaded charts)
  - Proves `/analytics/` initial JS budget is well under 900 KiB after lazy-loading Recharts
  - Measures total transfer KiB, CLS, FCP, DOM node count, and zero horizontal overflow.

Writes evidence to `reports/Lam/l06_frontend_perf_followup.json`.
"""

from __future__ import annotations

import argparse
import json
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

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
from scripts.benchmark_h04_browser_ui import (
    FRONTEND_OUT_DIR,
    _find_chrome,
    _start_static_frontend_server,
    _wait_for_http,
    _wait_for_port,
)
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
from src.ipfs.rbac import AuthorizedIPFSGateway

DEFAULT_OUTPUT_PATH = PROJECT_ROOT / "reports" / "Lam" / "l06_frontend_perf_followup.json"

CDP_PERF_JS = r"""
const fs = require("node:fs");
const cfg = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));

function sleep(ms) {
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
        for (const fn of this.listeners.get(msg.method) || []) fn(msg.params);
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

async function measureRoute(cdpBase, routeUrl, viewport) {
  const targetResp = await fetch(`${cdpBase}/json/new?about:blank`, { method: "PUT" });
  const target = await targetResp.json();
  const cdp = new CDPClient(target.webSocketDebuggerUrl);
  await cdp.open();

  const requests = new Map();
  const broken = [];
  const consoleErrors = [];

  try {
    await cdp.send("Page.enable");
    await cdp.send("Network.enable");
    await cdp.send("Network.setCacheDisabled", { cacheDisabled: true });
    await cdp.send("Runtime.enable");
    await cdp.send("Log.enable");
    await cdp.send("Emulation.setDeviceMetricsOverride", {
      width: viewport.width,
      height: viewport.height,
      deviceScaleFactor: 1,
      mobile: viewport.width <= 480,
    });

    cdp.on("Network.requestWillBeSent", (p) => {
      requests.set(p.requestId, { url: p.request.url, type: p.type, status: null, transfer: 0 });
    });
    cdp.on("Network.responseReceived", (p) => {
      const rec = requests.get(p.requestId) || { url: p.response.url, type: p.type, transfer: 0 };
      rec.status = p.response.status;
      rec.mimeType = p.response.mimeType;
      rec.type = p.type || rec.type;
      requests.set(p.requestId, rec);
      if (p.response.status >= 400) {
        broken.push({ url: p.response.url, status: p.response.status });
      }
    });
    cdp.on("Network.loadingFinished", (p) => {
      const rec = requests.get(p.requestId);
      if (rec) rec.transfer = p.encodedDataLength || 0;
    });
    cdp.on("Network.loadingFailed", (p) => {
      if (!p.canceled) {
        const rec = requests.get(p.requestId);
        broken.push({ url: rec ? rec.url : p.requestId, errorText: p.errorText });
      }
    });
    cdp.on("Runtime.exceptionThrown", (p) => {
      consoleErrors.push(p.exceptionDetails.text || "Runtime exception");
    });
    cdp.on("Log.entryAdded", (p) => {
      if (p.entry && p.entry.level === "error") consoleErrors.push(p.entry.text);
    });

    await cdp.send("Page.addScriptToEvaluateOnNewDocument", {
      source: `
        window.__cls = 0;
        try {
          new PerformanceObserver((list) => {
            for (const entry of list.getEntries()) {
              if (!entry.hadRecentInput) window.__cls += entry.value;
            }
          }).observe({ type: "layout-shift", buffered: true });
        } catch {}
      `,
    });

    await cdp.send("Page.navigate", { url: routeUrl });
    await sleep(3200);

    const domMetrics = await cdp.evaluate(`(() => {
      const scriptsInHtml = Array.from(document.querySelectorAll('script[src]')).map((s) => new URL(s.src, location.href).href);
      const resources = performance.getEntriesByType('resource');
      let jsParsedTotal = 0;
      let jsParsedInitial = 0;
      let jsTransferTotal = 0;
      let jsFilesTotal = 0;
      let jsFilesInitial = 0;
      let totalTransfer = 0;
      const htmlSet = new Set(scriptsInHtml);
      for (const r of resources) {
        totalTransfer += r.transferSize || 0;
        const isJs = r.initiatorType === 'script' || r.name.endsWith('.js');
        if (isJs) {
          jsFilesTotal += 1;
          jsParsedTotal += r.decodedBodySize || 0;
          jsTransferTotal += r.transferSize || 0;
          if (htmlSet.has(r.name)) {
            jsFilesInitial += 1;
            jsParsedInitial += r.decodedBodySize || 0;
          }
        }
      }
      const nav = performance.getEntriesByType('navigation')[0];
      if (nav) totalTransfer += nav.transferSize || 0;
      const fcpEntry = performance.getEntriesByName('first-contentful-paint')[0];
      const hasOverflow = document.documentElement.scrollWidth > document.documentElement.clientWidth + 1;
      return {
        title: document.title,
        h1: document.querySelector('h1')?.textContent?.trim() || '',
        domNodes: document.querySelectorAll('*').length,
        hasHorizontalOverflow: hasOverflow,
        scrollWidth: document.documentElement.scrollWidth,
        clientWidth: document.documentElement.clientWidth,
        cls: Number((window.__cls || 0).toFixed(4)),
        fcpMs: fcpEntry ? Math.round(fcpEntry.startTime) : null,
        totalTransferKib: Number((totalTransfer / 1024).toFixed(1)),
        jsParsedTotalKib: Number((jsParsedTotal / 1024).toFixed(1)),
        jsParsedInitialKib: Number((jsParsedInitial / 1024).toFixed(1)),
        jsTransferTotalKib: Number((jsTransferTotal / 1024).toFixed(1)),
        jsFilesTotal,
        jsFilesInitial,
      };
    })()`);

    return {
      route: new URL(routeUrl).pathname,
      viewport: `${viewport.width}x${viewport.height}`,
      requestsCount: requests.size,
      brokenRequestsCount: broken.length,
      brokenRequests: broken,
      consoleErrorsCount: consoleErrors.length,
      consoleErrors,
      ...domMetrics,
    };
  } finally {
    cdp.close();
    try { await fetch(`${cdpBase}/json/close/${target.id}`); } catch {}
  }
}

async function main() {
  const cdpBase = `http://127.0.0.1:${cfg.cdpPort}`;
  const version = await fetchJson(`${cdpBase}/json/version`);
  const viewports = [
    { width: 1440, height: 900 },
    { width: 390, height: 844 },
  ];
  const results = [];
  for (const route of cfg.routes) {
    const url = `${cfg.frontendBase}${route}`;
    for (const vp of viewports) {
      results.push(await measureRoute(cdpBase, url, vp));
    }
  }
  const out = {
    browser_product: version.Browser,
    routes: results,
  };
  fs.writeFileSync(process.argv[3], JSON.stringify(out, null, 2), "utf8");
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
"""


def measure_frontend_static_initial_js() -> dict[str, dict[str, float | int]]:
    """Parse exported HTML in `frontend/out` to compute exact initial-load JS KiB per route."""
    import re

    routes = {
        "/": FRONTEND_OUT_DIR / "index.html",
        "/borrow/": FRONTEND_OUT_DIR / "borrow" / "index.html",
        "/documents/": FRONTEND_OUT_DIR / "documents" / "index.html",
        "/analytics/": FRONTEND_OUT_DIR / "analytics" / "index.html",
    }
    summary: dict[str, dict[str, float | int]] = {}
    for route, html_path in routes.items():
        html = html_path.read_text(encoding="utf-8")
        srcs = sorted(set(re.findall(r'src="(/_next/static/chunks/[^"]+\.js)"', html)))
        total_bytes = 0
        for rel in srcs:
            chunk = FRONTEND_OUT_DIR / rel.lstrip("/")
            if chunk.is_file():
                total_bytes += chunk.stat().st_size
        summary[route] = {
            "initial_js_chunks": len(srcs),
            "initial_js_parsed_kib": round(total_bytes / 1024, 1),
            "under_900_kib_budget": total_bytes / 1024 < 900.0,
        }
    return summary


def run_perf_followup(output_path: Path = DEFAULT_OUTPUT_PATH) -> dict:
    chrome_path = _find_chrome()
    npx_bin = shutil.which("npx.cmd") or shutil.which("npx")
    node_bin = shutil.which("node.exe") or shutil.which("node")
    if not npx_bin or not node_bin:
        raise RuntimeError("Node.js / npx not found on PATH.")
    if not (FRONTEND_OUT_DIR / "analytics" / "index.html").is_file():
        raise FileNotFoundError("frontend/out missing — run `npm --prefix frontend run build` first.")

    static_budget = measure_frontend_static_initial_js()

    api_port = 8000
    fe_port = 3000
    hh_port = 8545
    cdp_port = 9224

    hardhat_proc = None
    chrome_proc = None
    static_server = None
    uvicorn_server = None
    uvicorn_thread = None

    with tempfile.TemporaryDirectory(prefix="is355_l06_perf_") as td:
        tmp = Path(td)
        try:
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
            manifest, contracts = deploy_bundle(
                w3,
                admin,
                network_name="localhost",
                chain_id=CHAIN_LOCAL,
                explorer_url=f"http://127.0.0.1:{hh_port}",
            )
            wad = 10**18
            transact(w3, admin, contracts["MyUSDT"], "faucet", lender_a.address, 1_000 * wad)
            transact(w3, lender_a, contracts["MyUSDT"], "approve", contracts["LendingPool"].address, 1_000 * wad)
            transact(w3, lender_a, contracts["LendingPool"], "depositLender", 1_000 * wad)

            temp_registry_path = tmp / "contracts.json"
            write_json_atomic(temp_registry_path, {"local": registry_network(manifest)})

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
            credit_audit_service.generate_monthly_audit_logs(
                from_block=0, to_block="latest", seed_simulated_months=6
            )
            auth_manager = WalletAuthManager(
                secrets.token_urlsafe(48),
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

            uv_config = uvicorn.Config(app, host="127.0.0.1", port=api_port, log_level="error")
            uvicorn_server = uvicorn.Server(uv_config)
            uvicorn_thread = threading.Thread(target=uvicorn_server.run, daemon=True)
            uvicorn_thread.start()
            _wait_for_http(f"http://127.0.0.1:{api_port}/health", timeout_s=15.0)

            static_server, _ = _start_static_frontend_server(FRONTEND_OUT_DIR, fe_port)
            _wait_for_http(f"http://127.0.0.1:{fe_port}/analytics/", timeout_s=10.0)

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

            cdp_script_path = tmp / "run_perf.js"
            cdp_cfg_path = tmp / "perf_cfg.json"
            cdp_out_path = tmp / "perf_out.json"
            cdp_script_path.write_text(CDP_PERF_JS, encoding="utf-8")
            cdp_cfg_path.write_text(
                json.dumps(
                    {
                        "cdpPort": cdp_port,
                        "frontendBase": f"http://127.0.0.1:{fe_port}",
                        "routes": ["/", "/borrow/", "/documents/", "/analytics/"],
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
                    f"Chrome perf check failed (exit {run_res.returncode}):\n"
                    f"STDOUT: {run_res.stdout}\nSTDERR: {run_res.stderr}"
                )
            cdp_data = json.loads(cdp_out_path.read_text(encoding="utf-8"))

            total_broken = sum(r["brokenRequestsCount"] for r in cdp_data["routes"])
            total_console_errors = sum(r["consoleErrorsCount"] for r in cdp_data["routes"])
            any_overflow = any(r["hasHorizontalOverflow"] for r in cdp_data["routes"])

            report = {
                "scope": "POST_L06_4_ROUTE_LIVE_PERFORMANCE_AND_HEALTH_FOLLOWUP",
                "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "browser_product": cdp_data["browser_product"],
                "environment": {
                    "blockchain": "Hardhat 31337 (ephemeral)",
                    "backend": f"FastAPI Uvicorn http://127.0.0.1:{api_port}",
                    "frontend": f"Next.js static export http://127.0.0.1:{fe_port}",
                },
                "summary": {
                    "routes_checked": 4,
                    "viewports_per_route": 2,
                    "total_runs": len(cdp_data["routes"]),
                    "total_broken_requests": total_broken,
                    "total_console_errors": total_console_errors,
                    "any_horizontal_overflow": any_overflow,
                    "all_routes_initial_js_under_900_kib": all(
                        v["under_900_kib_budget"] for v in static_budget.values()
                    ),
                },
                "static_initial_js_budget": static_budget,
                "live_chrome_measurements": cdp_data["routes"],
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
    parser = argparse.ArgumentParser(description="Verify live 4-route frontend perf & 0 broken requests.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    args = parser.parse_args()
    result = run_perf_followup(output_path=args.output)
    print(json.dumps(result["summary"], indent=2))
    print(json.dumps(result["static_initial_js_budget"], indent=2))


if __name__ == "__main__":
    main()
