"""L06 Full End-to-End Browser Walkthrough & Screenshot Capture (Chrome CDP + Live Full-Stack).

Executes the complete IS355.R11 DeFi Lending E2E scenario through the real Next.js UI
(`http://127.0.0.1:3000`) connected to real FastAPI Uvicorn (`http://127.0.0.1:8000`) and a
fresh ephemeral Hardhat 31337 node (`http://127.0.0.1:8545`), capturing 12 high-contrast
1440x900 PNG screenshots into `reports/Lam/screenshots/` and a structured JSON log into
`reports/Lam/l06_e2e_rehearsal_results.json`:

  Core 4-Step Demo (GĐ4 / L06):
    - Step 1: Lender A deposits 1,000 MyUSDT -> LendingPositionNFT #1, Pool TVL = 1,000.
    - Step 2: Borrower A locks CollateralNFT #1 (1,000 MyUSDT) -> borrows 500 MyUSDT
      (LTV = 50% <= 70%), auto-generates encrypted Loan Agreement PDF on IPFS -> DebtToken = 500,
      CollateralReceiptNFT #1, HF = 1.60 (Green banner) + Pre-signing Gas USD modal screenshot.
    - RBAC Check on /documents/: Borrower A retrieves Loan Agreement PDF (HTTP 200 + browser
      Web Crypto SHA-256 match); unauthorized Lender A gets HTTP 403 "Không có quyền truy cập".
    - Step 3: Admin opens /analytics/ (DemoToolbar + 2 Recharts charts) and advances +60 days ->
      accrued interest increases -> Borrower A repays full 500 principal + interest -> DebtToken = 0
      and CollateralNFT #1 returns to Borrower A.
    - Step 4: Lender A withdraws 1,000 MyUSDT principal + earned interest (~1,008.22 MyUSDT).

  Extended Scenarios (9+ Score):
    - Ext 1: Lender A deposits 1,000 MyUSDT (PositionNFT #2) and transfers NFT #2 to Lender B;
      Lender B signs in and owns NFT #2 with full withdrawal rights.
    - Ext 2: Borrower B locks CollateralNFT #2 (1,000 MyUSDT), borrows 500 MyUSDT -> Admin drops
      PriceOracle to 75% (7500 BPS) -> Yellow Warning Banner (HF = 1.20) -> Admin drops PriceOracle
      to 60% (6000 BPS, -40%) -> Red Danger Banner (HF = 0.96 < 1.0) -> Liquidator signs
      `liquidate(Borrower B)` on UI -> debt cleared & CollateralNFT #2 seized by Liquidator.
"""

from __future__ import annotations

import http.server
import json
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
from src.ipfs.rbac import AuthorizedIPFSGateway

FRONTEND_OUT_DIR = PROJECT_ROOT / "frontend" / "out"
SCREENSHOT_DIR = PROJECT_ROOT / "reports" / "Lam" / "screenshots"
OUTPUT_JSON_PATH = PROJECT_ROOT / "reports" / "Lam" / "l06_e2e_rehearsal_results.json"

CHROME_CANDIDATES = (
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
)

CDP_L06_E2E_JS = r"""
const fs = require("node:fs");
const path = require("node:path");
const { JsonRpcProvider, Wallet } = require(
  path.join(process.cwd(), "frontend", "node_modules", "ethers")
);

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
  async screenshot(filename, { fullPage = false } = {}) {
    await sleep(300);
    const params = { format: "png" };
    if (fullPage) params.captureBeyondViewport = true;
    const res = await this.send("Page.captureScreenshot", params);
    const target = path.join(cfg.screenshotDir, filename);
    fs.writeFileSync(target, Buffer.from(res.data, "base64"));
    return filename;
  }
  close() {
    try { this.ws.close(); } catch {}
  }
}

async function waitFor(cdp, predicateExpr, timeoutMs = 20000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const val = await cdp.evaluate(predicateExpr);
    if (val) return val;
    await sleep(50);
  }
  const diag = await cdp.evaluate(`({
    url: location.href,
    toastErr: document.querySelector('.wallet-toast.error')?.innerText || '',
    formErr: document.querySelector('.form-error')?.innerText || '',
    hubErr: document.getElementById('hub-error')?.innerText || '',
    dialogOpen: Boolean(document.querySelector('dialog.wallet-review[open]')),
    dialogText: document.querySelector('dialog.wallet-review[open]')?.innerText?.slice(0, 260) || '',
    toolbar: document.querySelector('.wallet-toolbar')?.innerText || ''
  })`);
  throw new Error(`Timed out waiting for: ${predicateExpr} | diag=${JSON.stringify(diag)}`);
}

async function setInput(cdp, selector, value) {
  await cdp.evaluate(`
    (() => {
      const el = document.querySelector(${JSON.stringify(selector)});
      if (!el) throw new Error("Missing element: " + ${JSON.stringify(selector)});
      const proto = el.tagName === "SELECT" ? HTMLSelectElement.prototype : HTMLInputElement.prototype;
      const setter = Object.getOwnPropertyDescriptor(proto, "value").set;
      setter.call(el, ${JSON.stringify(String(value))});
      el.dispatchEvent(new Event(el.tagName === "SELECT" ? "change" : "input", { bubbles: true }));
    })()
  `);
}

async function clickButtonByText(cdp, text, containerSelector = "body") {
  const clicked = await cdp.evaluate(`
    (() => {
      const root = document.querySelector(${JSON.stringify(containerSelector)}) || document.body;
      const buttons = Array.from(root.querySelectorAll("button"));
      const btn = buttons.find((b) => !b.disabled && b.innerText.trim().includes(${JSON.stringify(text)}));
      if (!btn) return false;
      btn.scrollIntoView({ block: "center", behavior: "instant" });
      btn.click();
      return true;
    })()
  `);
  if (!clicked) {
    throw new Error(`Could not find enabled button matching "${text}" in "${containerSelector}"`);
  }
}

async function main() {
  const rpc = new JsonRpcProvider(cfg.rpcUrl);
  const versionInfo = await fetchJson(`http://127.0.0.1:${cfg.cdpPort}/json/version`);
  const targets = await fetchJson(`http://127.0.0.1:${cfg.cdpPort}/json/list`);
  const pageTarget = targets.find((t) => t.type === "page") || targets[0];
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

  const wallets = {};
  for (const [role, privKey] of Object.entries(cfg.privateKeys)) {
    wallets[role] = new Wallet(privKey, rpc);
  }
  let activeRole = null;
  const txLedger = [];
  const unexpectedErrors = [];
  const screenshots = [];

  cdp.on("Runtime.exceptionThrown", (params) => {
    unexpectedErrors.push({ type: "runtimeException", detail: params.exceptionDetails?.text || "unknown" });
  });

  await cdp.send("Runtime.addBinding", { name: "__l06WalletRpc" });
  cdp.on("Runtime.bindingCalled", async (params) => {
    if (params.name !== "__l06WalletRpc") return;
    const req = JSON.parse(params.payload);
    try {
      const signer = wallets[activeRole];
      if (!signer) throw new Error("No active signer for role: " + activeRole);
      let result;
      if (req.method === "personal_sign") {
        let msg = Array.isArray(req.params) ? req.params[0] : "";
        if (typeof msg === "string" && msg.startsWith("0x")) {
          msg = Buffer.from(msg.slice(2), "hex").toString("utf8");
        }
        result = await signer.signMessage(msg);
      } else if (req.method === "eth_sendTransaction") {
        const txReq = req.params[0] || {};
        const sent = await signer.sendTransaction({
          to: txReq.to,
          data: txReq.data || "0x",
          value: txReq.value ? BigInt(txReq.value) : 0n,
          gasLimit: txReq.gas ? BigInt(txReq.gas) : undefined,
          gasPrice: txReq.gasPrice ? BigInt(txReq.gasPrice) : undefined,
        });
        const rcpt = await sent.wait();
        txLedger.push({
          role: activeRole,
          from: signer.address,
          to: txReq.to,
          hash: sent.hash,
          blockNumber: Number(rcpt.blockNumber),
          gasUsed: Number(rcpt.gasUsed),
          status: Number(rcpt.status),
        });
        result = sent.hash;
      } else if (req.method === "eth_getTransactionReceipt") {
        const hash = req.params[0];
        result = await rpc.send("eth_getTransactionReceipt", [hash]);
      } else {
        result = await rpc.send(req.method, req.params || []);
      }
      await cdp.evaluate(`window.__l06Resolve(${JSON.stringify(req.id)}, ${JSON.stringify(result)}, null)`);
    } catch (err) {
      await cdp.evaluate(`window.__l06Resolve(${JSON.stringify(req.id)}, null, ${JSON.stringify(String(err))})`);
    }
  });

  await cdp.send("Page.addScriptToEvaluateOnNewDocument", {
    source: `
      (() => {
        const pending = new Map();
        let nextId = 1;
        window.__l06Resolve = (id, value, error) => {
          const item = pending.get(id);
          if (!item) return;
          pending.delete(id);
          if (error) item.reject(new Error(error));
          else item.resolve(value);
        };
        const listeners = new Map();
        window.__l06Account = "";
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
              return window.__l06Account ? [window.__l06Account] : [];
            }
            const id = nextId++;
            return new Promise((resolve, reject) => {
              pending.set(id, { resolve, reject });
              window.__l06WalletRpc(JSON.stringify({ id, method, params: params || [] }));
            });
          },
        };
      })();
    `,
  });

  async function gotoAndAuth(route, role) {
    activeRole = role;
    await cdp.send("Page.navigate", { url: `${cfg.frontendBase}${route}` });
    await waitFor(cdp, `document.readyState === 'complete' && document.querySelector('.wallet-toolbar') !== null`);
    await sleep(200);
    await cdp.evaluate(`window.__l06Account = ${JSON.stringify(wallets[role].address)}`);
    await waitFor(cdp, `document.querySelector('button.wallet-connect') !== null`);
    await cdp.evaluate(`document.querySelector('button.wallet-connect').click()`);
    await waitFor(cdp, `document.querySelector('button.wallet-sign') && !document.querySelector('button.wallet-sign').disabled`);
    await cdp.evaluate(`document.querySelector('button.wallet-sign').click()`);
    await waitFor(cdp, `document.querySelector('span.wallet-auth') !== null`);
    await sleep(300);
  }

  async function confirmPreparedTx({ rePrepareFn, screenshotModalName } = {}) {
    await waitFor(cdp, `Boolean(document.querySelector('dialog.wallet-review[open]'))`);
    const needsApproval = await cdp.evaluate(`
      Boolean(Array.from(document.querySelectorAll('dialog.wallet-review[open] button')).find((b) => b.innerText.includes('Chuẩn bị cấp quyền')))
    `);
    if (needsApproval) {
      await clickButtonByText(cdp, "Chuẩn bị cấp quyền", "dialog.wallet-review[open]");
      await waitFor(cdp, `Boolean(Array.from(document.querySelectorAll('dialog.wallet-review[open] button')).find((b) => !b.disabled && b.innerText.includes('Mở MetaMask để ký')))`);
      await clickButtonByText(cdp, "Mở MetaMask để ký", "dialog.wallet-review[open]");
      await waitFor(cdp, `!document.querySelector('dialog.wallet-review[open]') && !document.querySelector('.wallet-spinner')`);
      await sleep(350);
      if (rePrepareFn) await rePrepareFn();
      await waitFor(cdp, `Boolean(document.querySelector('dialog.wallet-review[open]'))`);
    }
    await waitFor(cdp, `Boolean(Array.from(document.querySelectorAll('dialog.wallet-review[open] button')).find((b) => !b.disabled && b.innerText.includes('Mở MetaMask để ký')))`);
    if (screenshotModalName) {
      screenshots.push(await cdp.screenshot(screenshotModalName));
    }
    await clickButtonByText(cdp, "Mở MetaMask để ký", "dialog.wallet-review[open]");
    await waitFor(cdp, `!document.querySelector('dialog.wallet-review[open]') && !document.querySelector('.wallet-spinner')`);
    await sleep(450);
    const toastErr = await cdp.evaluate(`document.querySelector('.wallet-toast.error')?.innerText || ''`);
    if (toastErr) {
      throw new Error("Transaction confirmation error toast: " + toastErr);
    }
  }

  // =========================================================================
  // STEP 1: Lender A deposits 1,000 MyUSDT on `/`
  // =========================================================================
  await gotoAndAuth("/", "lender_a");
  await waitFor(cdp, `document.getElementById('live-lend-amount') !== null`);
  const submitSupply1000 = async () => {
    await setInput(cdp, "#live-lend-amount", "1000");
    await clickButtonByText(cdp, "Xem trước giao dịch", "form#lending-operation");
  };
  await submitSupply1000();
  await confirmPreparedTx({ rePrepareFn: submitSupply1000 });
  await waitFor(cdp, `document.body.innerText.includes('#1') && document.body.innerText.includes('1.000')`);
  await cdp.evaluate(`window.scrollTo(0, 0)`);
  screenshots.push(await cdp.screenshot("l06_01_step1_lender_deposit_1000.png"));

  // =========================================================================
  // STEP 2: Borrower A locks CollateralNFT #1 & borrows 500 MyUSDT on `/borrow/`
  // =========================================================================
  await gotoAndAuth("/borrow/", "borrower_a");
  const submitCollateral = async () => {
    await clickButtonByText(cdp, "Thế chấp", ".live-tabs");
    await waitFor(cdp, `document.querySelector('#live-collateral-nft option[value="1"]') !== null`);
    await setInput(cdp, "#live-collateral-nft", "1");
    await clickButtonByText(cdp, "Xem trước giao dịch", "#collateral");
  };
  await submitCollateral();
  await confirmPreparedTx({ rePrepareFn: submitCollateral });
  await waitFor(cdp, `document.body.innerText.includes('Receipt #1')`);

  // Borrow 500 MyUSDT -> auto-generates encrypted Loan Agreement PDF on IPFS + Gas USD review modal
  await clickButtonByText(cdp, "Vay", ".live-tabs");
  await waitFor(cdp, `document.getElementById('live-asset-description') !== null && !document.querySelector('#collateral button.button.primary')?.disabled`);
  await setInput(cdp, "#live-borrow-amount", "500");
  await setInput(cdp, "#live-asset-description", "CollateralNFT #1 — Tài sản thực số hóa định giá 1.000 MyUSDT (L06 E2E)");
  await clickButtonByText(cdp, "Xem trước giao dịch", "#collateral");
  await confirmPreparedTx({ screenshotModalName: "l06_02_gas_usd_review_modal.png" });
  await waitFor(cdp, `document.body.innerText.includes('Khoản vay đang an toàn') && document.body.innerText.includes('500')`);
  const loanAgreementCid = await cdp.evaluate(`
    (() => {
      const code = document.querySelector('.live-health .live-cid code') || document.querySelector('.live-cid code');
      return code ? code.innerText.trim() : '';
    })()
  `);
  if (!loanAgreementCid) throw new Error("Missing on-chain loanAgreementCid after borrow!");
  await cdp.evaluate(`window.scrollTo(0, 0)`);
  screenshots.push(await cdp.screenshot("l06_03_step2_borrower_borrow_500.png"));

  // =========================================================================
  // RBAC ON `/documents/`: Owner PDF 200 (Web Crypto SHA-256) vs Unauthorized Lender 403
  // =========================================================================
  await gotoAndAuth("/documents/", "borrower_a");
  await waitFor(cdp, `document.getElementById('cid-input') !== null`);
  await setInput(cdp, "#cid-input", loanAgreementCid);
  await clickButtonByText(cdp, "Tra cứu hồ sơ", "form.cid-search");
  await waitFor(cdp, `document.querySelector('.hub-integrity')?.innerText?.includes('SHA-256 khớp tại trình duyệt')`);
  await cdp.evaluate(`window.scrollTo(0, 260)`);
  screenshots.push(await cdp.screenshot("l06_04_ipfs_pdf_owner_200.png"));

  await gotoAndAuth("/documents/", "lender_a");
  await waitFor(cdp, `document.getElementById('cid-input') !== null`);
  await setInput(cdp, "#cid-input", loanAgreementCid);
  await clickButtonByText(cdp, "Tra cứu hồ sơ", "form.cid-search");
  await waitFor(cdp, `document.getElementById('hub-error')?.innerText?.includes('Không có quyền truy cập')`);
  await cdp.evaluate(`window.scrollTo(0, 120)`);
  screenshots.push(await cdp.screenshot("l06_05_ipfs_pdf_unauthorized_403.png"));

  // =========================================================================
  // STEP 3: Admin opens `/analytics/` (charts + DemoToolbar) & advances +60 days
  // =========================================================================
  await gotoAndAuth("/analytics/", "admin");
  await waitFor(cdp, `document.body.innerText.includes('Tua 60 ngày')`);
  await sleep(500);
  await cdp.evaluate(`window.scrollTo(0, 380)`);
  screenshots.push(await cdp.screenshot("l06_06_analytics_demo_toolbar.png"));
  await clickButtonByText(cdp, "Tua 60 ngày", ".live-demo");
  await waitFor(cdp, `!document.querySelector('.wallet-spinner') && document.body.innerText.includes('60 ngày')`);
  await sleep(400);

  // Borrower A repays full 500 principal + 60-day interest on `/borrow/` -> unlocks CollateralNFT #1
  await gotoAndAuth("/borrow/", "borrower_a");
  await waitFor(cdp, `document.body.innerText.includes('508,')`);
  const debtAfter60d = await cdp.evaluate(`document.querySelectorAll('.kpi-card .kpi-value')[1]?.innerText || ''`);
  const submitRepayAll = async () => {
    await clickButtonByText(cdp, "Trả nợ", ".live-tabs");
    await waitFor(cdp, `!document.querySelector('#collateral button.button.primary')?.disabled`);
    await clickButtonByText(cdp, "Xem trước giao dịch", "#collateral");
  };
  await submitRepayAll();
  await confirmPreparedTx({ rePrepareFn: submitRepayAll });
  await waitFor(cdp, `document.body.innerText.includes('Không có dư nợ')`);
  await cdp.evaluate(`window.scrollTo(0, 0)`);
  screenshots.push(await cdp.screenshot("l06_07_step3_after_60d_repay_unlocked.png"));

  // =========================================================================
  // STEP 4: Lender A withdraws 1,000 MyUSDT principal + earned interest on `/`
  // =========================================================================
  await gotoAndAuth("/", "lender_a");
  await waitFor(cdp, `document.body.innerText.includes('#1')`);
  await clickButtonByText(cdp, "Rút", ".live-tabs");
  await waitFor(cdp, `document.body.innerText.includes('Dùng mức tối đa')`);
  await clickButtonByText(cdp, "Dùng mức tối đa", "form#lending-operation");
  const withdrawAmountText = await cdp.evaluate(`document.getElementById('live-lend-amount').value`);
  await clickButtonByText(cdp, "Xem trước giao dịch", "form#lending-operation");
  await confirmPreparedTx();
  await waitFor(cdp, `document.body.innerText.includes('Backend đã xác nhận')`);
  await cdp.evaluate(`window.scrollTo(0, 0)`);
  screenshots.push(await cdp.screenshot("l06_08_step4_lender_withdraw_profit.png"));

  // =========================================================================
  // EXTENDED 1: Transfer LendingPositionNFT #2 from Lender A -> Lender B
  // =========================================================================
  await clickButtonByText(cdp, "Gửi", ".live-tabs");
  const submitSupplySecond = async () => {
    await setInput(cdp, "#live-lend-amount", "1000");
    await clickButtonByText(cdp, "Xem trước giao dịch", "form#lending-operation");
  };
  await submitSupplySecond();
  await confirmPreparedTx({ rePrepareFn: submitSupplySecond });
  await waitFor(cdp, `document.body.innerText.includes('#2')`);

  await clickButtonByText(cdp, "Chuyển NFT", ".live-tabs");
  await waitFor(cdp, `document.querySelector('#live-position option[value="2"]') !== null`);
  await setInput(cdp, "#live-position", "2");
  await setInput(cdp, "#live-recipient", wallets.lender_b.address);
  await clickButtonByText(cdp, "Xem trước giao dịch", "form#lending-operation");
  await confirmPreparedTx();
  await waitFor(cdp, `!document.querySelector('#positions tbody tr') || !document.querySelector('#positions').innerText.includes('#2')`);

  // Lender B logs in and sees NFT #2 belonging to Lender B
  await gotoAndAuth("/", "lender_b");
  await waitFor(cdp, `document.querySelector('#positions')?.innerText?.includes('#2')`);
  await cdp.evaluate(`window.scrollTo(0, 320)`);
  screenshots.push(await cdp.screenshot("l06_09_ext_nft_transfer_owner_b.png"));

  // =========================================================================
  // EXTENDED 2: Borrower B borrows 500 -> Yellow Banner (HF 1.20) -> Red Banner (HF 0.96) -> Liquidate
  // =========================================================================
  await gotoAndAuth("/borrow/", "borrower_b");
  const submitCollateralB = async () => {
    await clickButtonByText(cdp, "Thế chấp", ".live-tabs");
    await waitFor(cdp, `document.querySelector('#live-collateral-nft option[value="2"]') !== null`);
    await setInput(cdp, "#live-collateral-nft", "2");
    await clickButtonByText(cdp, "Xem trước giao dịch", "#collateral");
  };
  await submitCollateralB();
  await confirmPreparedTx({ rePrepareFn: submitCollateralB });
  await waitFor(cdp, `document.body.innerText.includes('Receipt #2')`);

  await clickButtonByText(cdp, "Vay", ".live-tabs");
  await waitFor(cdp, `document.getElementById('live-asset-description') !== null && !document.querySelector('#collateral button.button.primary')?.disabled`);
  await setInput(cdp, "#live-borrow-amount", "500");
  await setInput(cdp, "#live-asset-description", "CollateralNFT #2 — Kịch bản kiểm thử Health Factor & Thanh lý (L06)");
  await clickButtonByText(cdp, "Xem trước giao dịch", "#collateral");
  await confirmPreparedTx();
  await waitFor(cdp, `document.body.innerText.includes('Khoản vay đang an toàn')`);

  // Drop Oracle multiplier to 7500 BPS (75%) via Admin on-chain tx -> HF = 1.20 (Yellow Warning Banner)
  const oracleDrop75 = await wallets.admin.sendTransaction({
    to: cfg.oracleAddress,
    data: cfg.oracleDrop75Calldata,
  });
  await oracleDrop75.wait();

  await gotoAndAuth("/borrow/", "borrower_b");
  await waitFor(cdp, `Boolean(document.querySelector('.risk-banner.risk-warning'))`);
  await cdp.evaluate(`window.scrollTo(0, 0)`);
  screenshots.push(await cdp.screenshot("l06_10_ext_hf_warning_yellow.png"));

  // Drop Oracle multiplier to 6000 BPS (60%, -40%) via Admin DemoToolbar on UI -> HF = 0.96 (Red Danger Banner)
  await gotoAndAuth("/borrow/", "admin");
  await clickButtonByText(cdp, "Giá Oracle về 60%", ".live-demo");
  await confirmPreparedTx();

  await gotoAndAuth("/borrow/", "borrower_b");
  await waitFor(cdp, `Boolean(document.querySelector('.risk-banner.risk-danger'))`);
  await cdp.evaluate(`window.scrollTo(0, 0)`);
  screenshots.push(await cdp.screenshot("l06_11_ext_hf_danger_liquidate.png"));

  // Liquidator logs in on `/borrow/`, enters Borrower B address, signs liquidate() on UI
  await gotoAndAuth("/borrow/", "liquidator");
  const submitLiquidate = async () => {
    await setInput(cdp, "#live-liquidation-target", wallets.borrower_b.address);
    await waitFor(cdp, `document.body.innerText.includes('HF dưới 1, có thể chuẩn bị thanh lý')`);
    await clickButtonByText(cdp, "Xem trước thanh lý", ".live-liquidation");
  };
  await submitLiquidate();
  await confirmPreparedTx({ rePrepareFn: submitLiquidate });
  await waitFor(cdp, `document.body.innerText.includes('Backend đã xác nhận')`);
  await cdp.evaluate(`window.scrollTo(0, 760)`);
  screenshots.push(await cdp.screenshot("l06_12_ext_liquidated_confirmed.png"));

  const output = {
    browser_product: versionInfo.Browser || "Chrome",
    viewport: "1440x900",
    loan_agreement_cid: loanAgreementCid,
    borrower_a_debt_after_60d_ui: debtAfter60d,
    lender_a_withdraw_amount_ui: withdrawAmountText,
    total_ui_transactions_signed: txLedger.length,
    succeeded_transactions: txLedger.filter((t) => t.status === 1).length,
    failed_transactions: txLedger.filter((t) => t.status !== 1).length,
    unexpected_errors_count: unexpectedErrors.length,
    unexpected_errors: unexpectedErrors,
    screenshots,
    transactions: txLedger,
  };
  fs.writeFileSync(process.argv[3], JSON.stringify(output, null, 2), "utf8");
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


def _wait_for_port(host: str, port: int, timeout_s: float = 25.0) -> None:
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
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(root_dir), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), QuietHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def run_l06_e2e() -> dict[str, Any]:
    if not (FRONTEND_OUT_DIR / "index.html").is_file():
        raise FileNotFoundError(
            f"Missing built frontend at {FRONTEND_OUT_DIR}. Run `npm --prefix frontend run build` first."
        )
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    chrome_path = _find_chrome()
    npx_bin = shutil.which("npx") or shutil.which("npx.cmd")
    node_bin = shutil.which("node")
    if not npx_bin or not node_bin:
        raise RuntimeError("Node.js and npx are required.")

    hh_port, api_port, fe_port, cdp_port = 8545, 8000, 3000, 9224
    hardhat_proc: subprocess.Popen[str] | None = None
    chrome_proc: subprocess.Popen[str] | None = None
    static_server: http.server.ThreadingHTTPServer | None = None
    uvicorn_server: uvicorn.Server | None = None
    uvicorn_thread: threading.Thread | None = None

    with tempfile.TemporaryDirectory(prefix="is355_l06_e2e_") as td:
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
            borrower_a = accounts[2]["account"]
            lender_b = accounts[3]["account"]
            liquidator = accounts[4]["account"]
            borrower_b = accounts[5]["account"]

            manifest, contracts = deploy_bundle(
                w3,
                admin,
                network_name="localhost",
                chain_id=CHAIN_LOCAL,
                explorer_url=f"http://127.0.0.1:{hh_port}",
            )
            wad = 10**18
            myusdt = contracts["MyUSDT"]
            nft = contracts["CollateralNFT"]
            oracle = contracts["PriceOracle"]
            pool = contracts["LendingPool"]
            pos_nft = contracts["LendingPositionNFT"]
            debt_token = contracts["DebtToken"]

            # Seed starting balances & CollateralNFT #1 (Borrower A) and #2 (Borrower B)
            transact(w3, admin, myusdt, "faucet", lender_a.address, 1_000 * wad)
            transact(w3, admin, myusdt, "faucet", lender_a.address, 1_000 * wad)
            transact(w3, admin, myusdt, "faucet", borrower_a.address, 100 * wad)
            transact(w3, admin, myusdt, "faucet", liquidator.address, 1_000 * wad)
            transact(
                w3,
                admin,
                nft,
                "mintCollateral",
                borrower_a.address,
                1_000 * wad,
                "ipfs://l06-e2e-collateral-nft-1",
            )
            transact(
                w3,
                admin,
                nft,
                "mintCollateral",
                borrower_b.address,
                1_000 * wad,
                "ipfs://l06-e2e-collateral-nft-2",
            )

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
            gateway = AuthorizedIPFSGateway(ipfs_client, DocumentEncryptor(secrets.token_bytes(32)))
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
                lender_wallets=(lender_a.address, lender_b.address),
            )
            # Seed 6-month simulated Audit Logs so /analytics/ renders complete 12-month history
            credit_audit_service.generate_monthly_audit_logs(
                from_block=0, to_block="latest", seed_simulated_months=6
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
            _wait_for_http(f"http://127.0.0.1:{fe_port}/", timeout_s=10.0)

            chrome_proc = subprocess.Popen(
                [
                    str(chrome_path),
                    "--headless=new",
                    f"--remote-debugging-port={cdp_port}",
                    f"--user-data-dir={tmp / 'chrome_profile'}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-gpu",
                    "about:blank",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            _wait_for_http(f"http://127.0.0.1:{cdp_port}/json/version", timeout_s=15.0)

            oracle_drop_75_calldata = oracle.encode_abi("setPriceMultiplierBps", args=[7500])

            cdp_script = tmp / "run_l06_cdp.js"
            cdp_cfg = tmp / "l06_cfg.json"
            cdp_out = tmp / "l06_out.json"
            cdp_script.write_text(CDP_L06_E2E_JS, encoding="utf-8")
            cdp_cfg.write_text(
                json.dumps(
                    {
                        "cdpPort": cdp_port,
                        "rpcUrl": f"http://127.0.0.1:{hh_port}",
                        "frontendBase": f"http://127.0.0.1:{fe_port}",
                        "screenshotDir": str(SCREENSHOT_DIR),
                        "oracleAddress": oracle.address,
                        "oracleDrop75Calldata": oracle_drop_75_calldata,
                        "privateKeys": {
                            "admin": "0x" + admin.key.hex().removeprefix("0x"),
                            "lender_a": "0x" + lender_a.key.hex().removeprefix("0x"),
                            "borrower_a": "0x" + borrower_a.key.hex().removeprefix("0x"),
                            "lender_b": "0x" + lender_b.key.hex().removeprefix("0x"),
                            "liquidator": "0x" + liquidator.key.hex().removeprefix("0x"),
                            "borrower_b": "0x" + borrower_b.key.hex().removeprefix("0x"),
                        },
                    }
                ),
                encoding="utf-8",
            )
            run_res = subprocess.run(
                [node_bin, str(cdp_script), str(cdp_cfg), str(cdp_out)],
                cwd=str(PROJECT_ROOT),
                capture_output=True,
                text=True,
                timeout=180,
            )
            if run_res.returncode != 0:
                raise RuntimeError(
                    f"L06 Chrome E2E failed (exit {run_res.returncode}):\n"
                    f"STDOUT: {run_res.stdout}\nSTDERR: {run_res.stderr}"
                )
            cdp_result = json.loads(cdp_out.read_text(encoding="utf-8"))

            # Verify final on-chain invariants directly from Hardhat EVM
            final_onchain_state = {
                "collateral_nft_1_owner": nft.functions.ownerOf(1).call(),
                "collateral_nft_1_returned_to_borrower_a": (
                    nft.functions.ownerOf(1).call().lower() == borrower_a.address.lower()
                ),
                "collateral_nft_2_owner": nft.functions.ownerOf(2).call(),
                "collateral_nft_2_seized_by_liquidator": (
                    nft.functions.ownerOf(2).call().lower() == liquidator.address.lower()
                ),
                "position_nft_2_owner": pos_nft.functions.ownerOf(2).call(),
                "position_nft_2_transferred_to_lender_b": (
                    pos_nft.functions.ownerOf(2).call().lower() == lender_b.address.lower()
                ),
                "borrower_a_debt_token_wad": str(debt_token.functions.balanceOf(borrower_a.address).call()),
                "borrower_b_debt_token_wad": str(debt_token.functions.balanceOf(borrower_b.address).call()),
                "lender_a_final_myusdt_wad": str(myusdt.functions.balanceOf(lender_a.address).call()),
                "pool_available_liquidity_wad": str(pool.functions.getAvailableLiquidity().call()),
            }
            assert final_onchain_state["collateral_nft_1_returned_to_borrower_a"]
            assert final_onchain_state["collateral_nft_2_seized_by_liquidator"]
            assert final_onchain_state["position_nft_2_transferred_to_lender_b"]
            assert final_onchain_state["borrower_a_debt_token_wad"] == "0"
            assert final_onchain_state["borrower_b_debt_token_wad"] == "0"

            report = {
                "task": "L06",
                "scope": "LIVE_FULLSTACK_CHROME_E2E_WALKTHROUGH",
                "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "note": (
                    "All transactions were prepared by real FastAPI Q05, reviewed in real Next.js UI on "
                    "Google Chrome, signed via EIP-1193 test wallet bridge, and mined on ephemeral Hardhat 31337. "
                    "Real MetaMask browser extension popups (EIP-191, Gas Approve, Reject) are separately "
                    "evidenced in Q07 (`reports/Quan/screenshots/q07_ui_01,08,09`)."
                ),
                **cdp_result,
                "final_onchain_state": final_onchain_state,
            }
            write_json_atomic(OUTPUT_JSON_PATH, report)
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


if __name__ == "__main__":
    summary = run_l06_e2e()
    print(json.dumps({k: v for k, v in summary.items() if k != "transactions"}, indent=2, ensure_ascii=False))
