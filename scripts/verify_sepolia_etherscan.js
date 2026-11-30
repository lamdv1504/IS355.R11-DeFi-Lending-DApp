/**
 * Verify all 7 deployed MVP contracts on Sepolia Etherscan from deployments/sepolia.json.
 *
 * Usage:
 *   1. Add ETHERSCAN_API_KEY=<your-key> to .env
 *   2. Run: npx hardhat run scripts/verify_sepolia_etherscan.js --network sepolia
 */
const fs = require("fs");
const path = require("path");
const hre = require("hardhat");

async function main() {
  const apiKey = (process.env.ETHERSCAN_API_KEY || "").trim();
  if (!apiKey) {
    console.error(
      "[VERIFY] Thiếu ETHERSCAN_API_KEY trong .env. Hãy tạo API key miễn phí tại https://etherscan.io/myapikey rồi chạy lại."
    );
    process.exitCode = 1;
    return;
  }

  const manifestPath = path.resolve(__dirname, "..", "deployments", "sepolia.json");
  const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
  const c = manifest.contracts;
  const zeroAddress = "0x0000000000000000000000000000000000000000";

  const targets = [
    { name: "MyUSDT", address: c.MyUSDT.address, args: [] },
    { name: "CollateralNFT", address: c.CollateralNFT.address, args: [] },
    { name: "CollateralReceiptNFT", address: c.CollateralReceiptNFT.address, args: [] },
    { name: "DebtToken", address: c.DebtToken.address, args: [] },
    { name: "LendingPositionNFT", address: c.LendingPositionNFT.address, args: [] },
    {
      name: "LendingPool",
      address: c.LendingPool.address,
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
      address: c.PriceOracle.address,
      args: [c.CollateralNFT.address],
    },
  ];

  let verified = 0;
  for (const target of targets) {
    console.log(`[VERIFY] ${target.name} @ ${target.address}...`);
    try {
      await hre.run("verify:verify", {
        address: target.address,
        constructorArguments: target.args,
      });
      console.log(`[OK] ${target.name} đã xác minh mã nguồn thành công.`);
      verified += 1;
    } catch (err) {
      const msg = String(err && err.message ? err.message : err);
      if (msg.toLowerCase().includes("already verified")) {
        console.log(`[OK] ${target.name} đã được xác minh trước đó.`);
        verified += 1;
      } else {
        console.error(`[FAIL] ${target.name}: ${msg}`);
        process.exitCode = 1;
      }
    }
  }
  console.log(`[SUMMARY] Verified ${verified}/${targets.length} Sepolia contracts.`);
}

main().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
