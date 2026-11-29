# HI06 – Bàn giao Kiểm thử Tự động Smart Contract & Kịch bản Demo 4 Bước (Hiếu, Giai đoạn 4)

## 1. Mục tiêu & Phạm vi Bàn giao

`HI06` hoàn thiện lớp kiểm thử tự động tích hợp bằng **Pytest + Web3.py** đối với toàn bộ hệ thống 7 Smart Contract MVP trên EVM thật (Hardhat Local `Chain ID = 31337`), đồng thời xây dựng **kịch bản Demo tự động 4 bước chuẩn + 3 kịch bản mở rộng Rubric 9+** phục vụ **Quân (`Q07`)**, **Lâm (`L06`)** và buổi báo cáo trước Hội đồng:

- **Script demo tự động**: [`scripts/run_demo_scenario.py`](../../scripts/run_demo_scenario.py)
- **Bộ kiểm thử tự động Pytest + Web3.py**: [`tests/test_lending_pool.py`](../../tests/test_lending_pool.py)
- **Log thực thi chuẩn hóa (JSON)**: [`reports/Hieu/hi06_demo_execution_log.json`](../../reports/Hieu/hi06_demo_execution_log.json)
- **Báo cáo kiểm thử & đối chiếu Rubric**: [`reports/Hieu/hi06_tests_and_demo_validation.md`](../../reports/Hieu/hi06_tests_and_demo_validation.md)

---

## 2. Kịch bản Demo 4 Bước Chuẩn & 3 Kịch bản Mở rộng

### 2.1. 4 Bước Chuẩn (100% On-Chain trên Local Hardhat `31337`)

| Bước | Tài khoản Demo | Thao tác On-Chain & Tích hợp | Xác minh Bắt buộc |
|---|---|---|---|
| **Bước 1** | Lender A (`Account #1`) | `MyUSDT.approve()` → `LendingPool.depositLender(1,000 MyUSDT)` | Mint `LendingPositionNFT #1` cho Lender A; `totalSupplied = 1,000`; `availableLiquidity = 1,000`. |
| **Bước 2** | Borrower A (`Account #2`) | Khóa `CollateralNFT #1` (`1,000 MyUSDT`) → sinh Hợp đồng PDF (`Q03`) → SHA-256 → AES-256-GCM → IPFS CID → `LendingPool.borrow(500 MyUSDT, cid)` | Nhận `CollateralReceiptNFT #1`, `500 DebtToken`, `LTV = 50%`, `HF = 1.60 (SAFE)`; ràng buộc `CID ↔ Loan ↔ txHash`; **RBAC**: Borrower A tải & giải mã PDF thành công (`SHA-256` khớp 100%), Lender A bị chặn HTTP `403`. |
| **Bước 3** | Admin / Borrower A | Tua thời gian EVM (`evm_increaseTime` + `evm_mine`) **60 ngày** → `MyUSDT.approve()` → `LendingPool.repay()` | Lãi thực tế theo timestamp (`8.219181 MyUSDT`); trả đủ `508.219181 MyUSDT`; `DebtToken` về `0`; `CollateralNFT #1` trả về Borrower A; `CollateralReceiptNFT #1` được settle (`activeReceiptOf == 0`). |
| **Bước 4** | Lender A (`Account #1`) | `LendingPool.withdrawLender(1, claimable)` | Rút thành công `1,008.219181 MyUSDT` (gốc `1,000` + lãi `8.219181`); số dư cuối vượt gốc (`1,008.219181 > 1,000`); Position `#1` đóng (`active = false`). |

### 2.2. 3 Kịch bản Mở rộng (Rubric Điểm 9–10)

1. **Mở rộng A — Ràng buộc Bảo mật & Phân quyền (7/7 kiểm tra negative-path)**:
   - Vay vượt 70% LTV (`750/1,000`) → revert `ExceedsMaxLTV` (`0xd83e978f`, HTTP `400`).
   - Lender rút vượt thanh khoản rỗi thực tế `MyUSDT.balanceOf(pool)` (`600 > 500`) → revert `InsufficientPoolLiquidity` (`0x7d61b360`, HTTP `409`).
   - Ví ngoài gọi trực tiếp `DebtToken.mint()` hoặc `CollateralReceiptNFT.mintReceipt()` → revert `UnauthorizedPool` (`0x38c4e038`, HTTP `403`).
   - Ví ngoài gọi `PriceOracle.setPriceMultiplierBps()` → revert `OwnableUnauthorizedAccount` (`0x118cdaa7`, HTTP `403`).
   - Thanh lý sớm khi `HF = 1.60 >= 1.0` → revert `HealthFactorSafe` (`0x053bbeed`, HTTP `400`).
   - Chủ cũ `Lender A` rút sau khi đã chuyển `LendingPositionNFT #2` → revert `NotPositionOwner` (`0x606840e0`, HTTP `403`).
2. **Mở rộng B — Chuyển nhượng Vị thế Cho vay (`LendingPositionNFT` A → B)**:
   - `Lender A` gọi `safeTransferFrom(Lender A, Lender B, 2)` → `ownerOf(2)` cập nhật sang `Lender B`, `Lender A` bị chặn rút (`NotPositionOwner`), `Lender B` rút trọn vẹn gốc + lãi.
3. **Mở rộng C — Giảm giá Oracle -40% & Thanh lý `liquidate()`**:
   - Admin gọi `PriceOracle.setPriceMultiplierBps(6000)` (`HF` của Borrower B tụt `1.60 → 0.96 LIQUIDATABLE`).
   - Xác minh hợp đồng **không tự thanh lý ngầm** (`loan.active == true` trước khi có giao dịch `liquidate()`).
   - `Liquidator (Account #4)` ký gửi `LendingPool.liquidate(Borrower B)` → trả `500.000005 MyUSDT` về Pool, nhận `CollateralNFT #2`, đốt sạch `DebtToken` về `0`, và `Lender B` rút khôi phục đầy đủ `1,000.000005 MyUSDT`.

---

## 3. Tách biệt Môi trường Local Demo vs. Sepolia Testnet

- **Chốt chặn bắt buộc trên `scripts/run_demo_scenario.py`**: Hàm `assert_local_demo_chain(w3)` từ chối thực thi kịch bản demo nếu `chain_id != 31337` (chặn tuyệt đối thao tác tua thời gian `evm_increaseTime` và chỉnh giá mock `PriceOracle` lên Sepolia `11155111` hoặc Mainnet).
- **Bằng chứng Sepolia tách riêng**: Mục `sepolia_evidence` trong báo cáo & log JSON được nạp **chỉ đọc (read-only)** từ [`deployments/sepolia.json`](../../deployments/sepolia.json) và ảnh chụp Etherscan trong `reports/Quan/screenshots/sepolia_*.png`. Khi truyền thêm cờ `--verify-sepolia-rpc`, script thực hiện `eth_getCode`, `eth_getTransactionReceipt` (cho cả 4 giao dịch smoke-test, có fallback sang `1rpc.io` nếu RPC công khai đã prune receipt cũ) và gọi hàm `view` (`getPoolInfo`, `getAvailableLiquidity`) lên Sepolia mà **không phát sinh bất kỳ giao dịch ghi nào**, đồng thời ẩn hoàn toàn path/API key của RPC URL trước khi ghi log (`rpc_host`).

---

## 4. Cải tiến Kỹ thuật Phát hiện & Khắc phục trong HI06

1. **Bổ sung Gas Buffer `+25%` (tối thiểu `+60,000` gas) trong [`scripts/deploy_utils.py`](../../scripts/deploy_utils.py)**:
   - *Nguyên nhân*: Khi gọi `eth_estimateGas` cho `LendingPool.borrow()`, `block.timestamp == lastAccrualTimestamp` nên `_accruePoolInterest()` thoát sớm (0 `SSTORE`). Khi giao dịch thật được đào ở block sau (+1 giây), `_accruePoolInterest()` ghi thêm 3 storage slot khiến giao dịch sát trần gas bị lỗi `FailedInnerCall (0x1425ea42)` ở bước `myUSDT.safeTransfer`.
   - *Khắc phục*: Hàm `transact()` đệm `max(estimated + 60_000, estimated * 125 // 100)` sau khi `_build_transaction_with_retry()` ước lượng xong, giúp cả local Hardhat lẫn Sepolia không còn dính lỗi thiếu gas khi timestamp dịch chuyển giữa lúc estimate và mine.
2. **Đăng ký bổ sung Custom Error ABI thật trong [`backend/config/errors.py`](../../backend/config/errors.py)**:
   - Bổ sung 2 mã lỗi thực tế từ `PoolControlled.sol` và `DebtToken.sol`:
     - `UnauthorizedPool(address)` — selector `0x38c4e038`, HTTP `403`.
     - `DebtNonTransferable()` — selector `0x4f079b52`, HTTP `403`.
   - Giữ nguyên tương thích ngược với bộ kiểm thử `tests/test_hi03_errors_and_constraints.py`.

---

## 5. Hướng dẫn Chạy Nhanh cho Quân (`Q07`) & Lâm (`L06`)

### 5.1. Chạy bộ kiểm thử tự động (tự bật Hardhat node cô lập, không làm bẩn file cấu hình)

```powershell
# 1. Bộ kiểm thử Smart Contract Hardhat (H01 + H02 + HI01..HI05)
npm test

# 2. Bộ kiểm thử tích hợp HI06 (Pytest + Web3.py, tự spawn Hardhat node cổng tạm)
.\.venv\Scripts\python.exe -m pytest tests/test_lending_pool.py -v

# 3. Toàn bộ bộ kiểm thử Python toàn repo (H03 + HI01..HI06 + Q01..Q06)
.\.venv\Scripts\python.exe -m pytest -v
```

### 5.2. Chạy Script Demo 4 Bước từ dòng lệnh (CLI)

```powershell
# Terminal 1: Khởi chạy Hardhat Local Node (Chain ID 31337)
npm run node

# Terminal 2: Chạy đầy đủ 4 bước chuẩn (60 ngày) + 3 kịch bản mở rộng
# + xác minh read-only Sepolia RPC + xuất log JSON
.\.venv\Scripts\python.exe scripts/run_demo_scenario.py `
  --rpc-url http://127.0.0.1:8545 `
  --days 60 `
  --ipfs-mode local_store `
  --verify-sepolia-rpc `
  --output-json reports/Hieu/hi06_demo_execution_log.json
```

**Các tham số tùy chọn hữu ích**:
- `--days <N>`: số ngày tua thời gian ở Bước 3 (mặc định `60`).
- `--skip-extended`: chỉ chạy đúng 4 bước chuẩn rút gọn.
- `--ipfs-mode env|local_store`: chọn `env` để dùng cấu hình Pinata/Kubo từ `.env` hoặc `local_store` để chạy offline hoàn toàn tái lập được.
- `--verify-sepolia-rpc`: bổ sung kiểm tra bytecode & trạng thái Pool chỉ đọc trên Sepolia (`11155111`).
- `--output-json <path>`: xuất toàn bộ log giao dịch, gas và bằng chứng thành JSON.
