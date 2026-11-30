/**
 * Verify all 7 deployed MVP contracts on Sepolia from deployments/sepolia.json.
 *
 * Supports three verification providers:
 *   1. Blockscout Sepolia via @nomicfoundation/hardhat-verify (keyless, polite rate-limit retry)
 *   2. Sourcify API v2 using Hardhat Standard JSON Input (keyless, decentralized verification)
 *   3. Etherscan Sepolia via @nomicfoundation/hardhat-verify (runs automatically when ETHERSCAN_API_KEY is set)
 *
 * Usage:
 *   npm run verify:sepolia
 *   (or: npx hardhat run scripts/verify_sepolia_etherscan.js --network sepolia)
 *
 * Optional environment overrides:
 *   VERIFY_PROVIDERS=blockscout,sourcify,etherscan   (default: all)
 *   VERIFY_REQUIRE_ETHERSCAN=true                    (fail if ETHERSCAN_API_KEY is empty)
 */
const fs = require("fs");
const path = require("path");
const hre = require("hardhat");

const SEPOLIA_CHAIN_ID = 11155111;
const SOURCIFY_V2_BASE = "https://sourcify.dev/server/v2";
const USER_AGENT =
  "IS355-R11-DeFi-Lending-DApp/1.0 (https://github.com/lamdv1504/IS355.R11-DeFi-Lending-DApp)";

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function buildTargets(manifest) {
  const c = manifest.contracts;
  const zeroAddress = "0x0000000000000000000000000000000000000000";
  return [
    {
      name: "MyUSDT",
      contract: "contracts/tokens/MyUSDT.sol:MyUSDT",
      address: c.MyUSDT.address,
      txHash: c.MyUSDT.txHash,
      args: [],
    },
    {
      name: "CollateralNFT",
      contract: "contracts/tokens/CollateralNFT.sol:CollateralNFT",
      address: c.CollateralNFT.address,
      txHash: c.CollateralNFT.txHash,
      args: [],
    },
    {
      name: "CollateralReceiptNFT",
      contract: "contracts/tokens/CollateralReceiptNFT.sol:CollateralReceiptNFT",
      address: c.CollateralReceiptNFT.address,
      txHash: c.CollateralReceiptNFT.txHash,
      args: [],
    },
    {
      name: "DebtToken",
      contract: "contracts/tokens/DebtToken.sol:DebtToken",
      address: c.DebtToken.address,
      txHash: c.DebtToken.txHash,
      args: [],
    },
    {
      name: "LendingPositionNFT",
      contract: "contracts/tokens/LendingPositionNFT.sol:LendingPositionNFT",
      address: c.LendingPositionNFT.address,
      txHash: c.LendingPositionNFT.txHash,
      args: [],
    },
    {
      name: "LendingPool",
      contract: "contracts/LendingPool.sol:LendingPool",
      address: c.LendingPool.address,
      txHash: c.LendingPool.txHash,
      args: [
        c.MyUSDT.address,
        c.MyUSDT.address,
        c.CollateralNFT.address,
        c.CollateralReceiptNFT.address,
        c.DebtToken.address,
        c.LendingPositionNFT.address,
        zeroAddress,
      ],
    },
    {
      name: "PriceOracle",
      contract: "contracts/PriceOracle.sol:PriceOracle",
      address: c.PriceOracle.address,
      txHash: c.PriceOracle.txHash,
      args: [c.CollateralNFT.address],
    },
  ];
}

function normalizeAlreadyVerified(msg) {
  const lower = String(msg || "").toLowerCase();
  return (
    lower.includes("already verified") ||
    lower.includes("smart-contract already verified") ||
    lower.includes("perfect match") ||
    lower.includes("exact_match") ||
    lower.includes("partial match")
  );
}

async function verifyBlockscoutWithRetry(target) {
  const url = `https://eth-sepolia.blockscout.com/address/${target.address}?tab=contract`;
  const v2Url = `https://eth-sepolia.blockscout.com/api/v2/smart-contracts/${target.address}`;

  // 1. Check Blockscout REST API v2 first (auto-synced with Sourcify, avoids legacy apikey=api_key 429 bucket)
  try {
    const checkResp = await fetch(v2Url, { headers: { "User-Agent": USER_AGENT } });
    if (checkResp.ok) {
      const data = await checkResp.json();
      if (data && data.is_verified) {
        return {
          status: "VERIFIED",
          verifiedVia: data.is_verified_via_sourcify ? "sourcify_sync" : "blockscout",
          url,
        };
      }
    }
  } catch {
    // Fall through to Hardhat Blockscout subtask
  }

  // 2. Fallback to Hardhat verify:blockscout with rate-limit backoff
  const backoffs = [8000, 16000, 30000];
  for (let attempt = 0; attempt <= backoffs.length; attempt++) {
    try {
      await hre.run("verify:blockscout", {
        address: target.address,
        contract: target.contract,
      });
      return { status: "VERIFIED", verifiedVia: "blockscout", url };
    } catch (err) {
      const msg = String(err && err.message ? err.message : err);
      if (normalizeAlreadyVerified(msg)) {
        return { status: "ALREADY_VERIFIED", verifiedVia: "blockscout", url };
      }
      const isRateLimit =
        msg.includes("429") || msg.toLowerCase().includes("too many requests");
      if (isRateLimit && attempt < backoffs.length) {
        const waitMs = backoffs[attempt];
        console.log(
          `  [RETRY] Blockscout rate limit (429) for ${target.name}; waiting ${waitMs / 1000}s...`
        );
        await sleep(waitMs);
        continue;
      }
      return { status: "FAILED", url, error: msg };
    }
  }
  return { status: "FAILED", url, error: "Exceeded retry attempts" };
}

async function verifySourcifyV2(target) {
  const repoUrl = `https://repo.sourcify.dev/${SEPOLIA_CHAIN_ID}/${target.address}`;
  const lookupUrl = `https://sourcify.dev/#/lookup/${target.address}`;

  try {
    // 1. Check existing verification status on Sourcify API v2
    const checkResp = await fetch(
      `${SOURCIFY_V2_BASE}/contract/${SEPOLIA_CHAIN_ID}/${target.address}`,
      { headers: { "User-Agent": USER_AGENT } }
    );
    if (checkResp.ok) {
      const existing = await checkResp.json();
      if (existing && (existing.match === "exact_match" || existing.match === "match")) {
        return {
          status: "ALREADY_VERIFIED",
          match: existing.match,
          url: lookupUrl,
          repoUrl,
        };
      }
    }

    // 2. Load compiled Hardhat Standard JSON Input
    const buildInfo = await hre.artifacts.getBuildInfo(target.contract);
    if (!buildInfo || !buildInfo.input) {
      return {
        status: "FAILED",
        url: lookupUrl,
        error: `Build info missing for ${target.contract}; run npm run compile first.`,
      };
    }

    const body = {
      stdJsonInput: buildInfo.input,
      compilerVersion: buildInfo.solcLongVersion,
      contractIdentifier: target.contract,
    };
    if (target.txHash) {
      body.creationTransactionHash = target.txHash;
    }

    // 3. Submit verification ticket to Sourcify API v2
    const submitResp = await fetch(
      `${SOURCIFY_V2_BASE}/verify/${SEPOLIA_CHAIN_ID}/${target.address}`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "User-Agent": USER_AGENT,
        },
        body: JSON.stringify(body),
      }
    );

    const submitText = await submitResp.text();
    let submitData = {};
    try {
      submitData = JSON.parse(submitText);
    } catch {
      submitData = { raw: submitText };
    }

    if (submitResp.status === 409) {
      return {
        status: "ALREADY_VERIFIED",
        match: "exact_match",
        url: lookupUrl,
        repoUrl,
      };
    }
    if (!submitResp.ok && submitResp.status !== 202) {
      return {
        status: "FAILED",
        url: lookupUrl,
        error: `HTTP ${submitResp.status}: ${submitText.slice(0, 400)}`,
      };
    }

    const verificationId = submitData.verificationId;
    if (!verificationId) {
      return {
        status: "VERIFIED",
        match: submitData.match || "submitted",
        url: lookupUrl,
        repoUrl,
      };
    }

    // 4. Poll Sourcify v2 verification job
    for (let i = 0; i < 20; i++) {
      await sleep(2500);
      const pollResp = await fetch(
        `${SOURCIFY_V2_BASE}/verify/${verificationId}`,
        { headers: { "User-Agent": USER_AGENT } }
      );
      if (!pollResp.ok) {
        continue;
      }
      const job = await pollResp.json();
      if (job.isJobCompleted) {
        const match = job.contract && job.contract.match;
        if (match === "exact_match" || match === "match") {
          return {
            status: "VERIFIED",
            match,
            verificationId,
            url: lookupUrl,
            repoUrl,
          };
        }
        return {
          status: "FAILED",
          verificationId,
          url: lookupUrl,
          error: JSON.stringify(job.error || job).slice(0, 400),
        };
      }
    }

    return {
      status: "FAILED",
      verificationId,
      url: lookupUrl,
      error: "Timed out waiting for Sourcify API v2 verification job",
    };
  } catch (err) {
    return {
      status: "FAILED",
      url: lookupUrl,
      error: String(err && err.message ? err.message : err),
    };
  }
}

async function verifyEtherscan(target) {
  const url = `https://sepolia.etherscan.io/address/${target.address}#code`;
  const apiKey = (process.env.ETHERSCAN_API_KEY || "").trim();
  if (!apiKey) {
    return {
      status: "SKIPPED_MISSING_API_KEY",
      url,
      note: "Set ETHERSCAN_API_KEY in .env (free key at https://etherscan.io/myapikey) and re-run `npm run verify:sepolia`.",
    };
  }
  try {
    await hre.run("verify:etherscan", {
      address: target.address,
      constructorArgsParams: target.args,
      contract: target.contract,
    });
    return { status: "VERIFIED", url };
  } catch (err) {
    const msg = String(err && err.message ? err.message : err);
    if (normalizeAlreadyVerified(msg)) {
      return { status: "ALREADY_VERIFIED", url };
    }
    return { status: "FAILED", url, error: msg };
  }
}

async function runProviderVerify(provider, target) {
  if (provider === "blockscout") {
    return verifyBlockscoutWithRetry(target);
  }
  if (provider === "sourcify") {
    return verifySourcifyV2(target);
  }
  if (provider === "etherscan") {
    return verifyEtherscan(target);
  }
  throw new Error(`Unsupported verification provider: ${provider}`);
}

async function main() {
  const manifestPath = path.resolve(__dirname, "..", "deployments", "sepolia.json");
  const reportPath = path.resolve(
    __dirname,
    "..",
    "reports",
    "Quan",
    "sepolia_source_verification.json"
  );
  const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
  const targets = buildTargets(manifest);

  const rawProviders = (
    process.env.VERIFY_PROVIDERS || "sourcify,blockscout,etherscan"
  )
    .split(",")
    .map((p) => p.trim().toLowerCase())
    .filter(Boolean);
  const requireEtherscan =
    String(process.env.VERIFY_REQUIRE_ETHERSCAN || "").toLowerCase() === "true";

  if (requireEtherscan && !(process.env.ETHERSCAN_API_KEY || "").trim()) {
    console.error(
      "[VERIFY] VERIFY_REQUIRE_ETHERSCAN=true nhưng .env chưa có ETHERSCAN_API_KEY."
    );
    process.exitCode = 1;
    return;
  }

  const results = {};
  const providerSummary = {};
  for (const p of rawProviders) {
    providerSummary[p] = { verified: 0, skipped: 0, failed: 0, total: targets.length };
  }

  for (let idx = 0; idx < targets.length; idx++) {
    const target = targets[idx];
    results[target.name] = {
      address: target.address,
      contract: target.contract,
      constructorArgs: target.args,
      providers: {},
    };
    for (const provider of rawProviders) {
      console.log(`[VERIFY:${provider}] ${target.name} @ ${target.address}...`);
      const res = await runProviderVerify(provider, target);
      results[target.name].providers[provider] = res;
      if (res.status === "VERIFIED" || res.status === "ALREADY_VERIFIED") {
        providerSummary[provider].verified += 1;
        console.log(`  [OK] ${target.name} (${provider}): ${res.url}`);
      } else if (res.status === "SKIPPED_MISSING_API_KEY") {
        providerSummary[provider].skipped += 1;
        console.log(`  [SKIP] ${target.name} (${provider}): missing ETHERSCAN_API_KEY`);
      } else {
        providerSummary[provider].failed += 1;
        console.error(`  [FAIL] ${target.name} (${provider}): ${res.error}`);
      }
    }
  }

  const verifiedAtUtc = new Date().toISOString();
  const report = {
    network: "sepolia",
    chainId: SEPOLIA_CHAIN_ID,
    verifiedAtUtc,
    compiler: {
      version: "0.8.24",
      optimizerEnabled: true,
      optimizerRuns: 200,
      evmVersion: "paris",
    },
    summary: providerSummary,
    contracts: results,
  };

  fs.mkdirSync(path.dirname(reportPath), { recursive: true });
  fs.writeFileSync(reportPath, JSON.stringify(report, null, 2) + "\n", "utf8");

  manifest.sourceVerification = {
    verifiedAtUtc,
    reportPath: "reports/Quan/sepolia_source_verification.json",
    summary: providerSummary,
    contracts: Object.fromEntries(
      targets.map((t) => [
        t.name,
        {
          blockscout: results[t.name].providers.blockscout || null,
          sourcify: results[t.name].providers.sourcify || null,
          etherscan: results[t.name].providers.etherscan || null,
        },
      ])
    ),
  };
  fs.writeFileSync(manifestPath, JSON.stringify(manifest, null, 2) + "\n", "utf8");

  console.log("[SUMMARY]", JSON.stringify(providerSummary));

  const keylessVerified =
    (providerSummary.blockscout && providerSummary.blockscout.verified === targets.length) ||
    (providerSummary.sourcify && providerSummary.sourcify.verified === targets.length);
  if (
    !keylessVerified &&
    !(providerSummary.etherscan && providerSummary.etherscan.verified === targets.length)
  ) {
    process.exitCode = 1;
  }
}

main().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
