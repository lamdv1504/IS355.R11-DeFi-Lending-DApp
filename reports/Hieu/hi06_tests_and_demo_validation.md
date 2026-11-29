# Báo cáo Kiểm thử Tự động & Kịch bản Demo 4 Bước – HI06 (Hiếu, Giai đoạn 4)

- **Nhánh thực hiện**: `feature/hieu-gd4-hi06-tests-and-demo-scenario`
- **Môi trường kiểm chứng**:
  - **Local EVM Demo**: Hardhat `2.22.18`, Solidity `0.8.24` (`paris`), OpenZeppelin `5.0.2`, `Chain ID = 31337`.
  - **Python / Web3.py**: Python `3.11.9`, `pytest 9.2.0`, `web3`, `eth_abi`, dịch vụ Backend `Web3Service` (`Q02`), `AgreementGeneratorService` (`Q03`), `time_travel` (`HI04`).
  - **Sepolia Testnet (tách riêng, chỉ đọc)**: `Chain ID = 11155111`, kiểm chứng live tại block `12234983` (bytecode & trạng thái Pool qua `https://ethereum-sepolia-rpc.publicnode.com`, 4/4 transaction receipts qua `https://1rpc.io`).
- **Kết quả kiểm thử tổng hợp (100% PASS)**:
  - `npm test` (toàn repo Hardhat `H01` + `H02` + `HI01`..`HI05`): **`119 passing` (3s)**
  - `pytest tests/test_lending_pool.py -v` (bộ tích hợp `HI06` chạy giao dịch thật trên EVM): **`10 passed` (8.47s)**
  - `pytest -v` (toàn repo Python `H03` + `HI01`..`HI06` + `Q01`..`Q06`): **`117 passed`**
  - **Tổng cộng toàn dự án**: **`236/236` kiểm thử tự động đạt PASS (0 lỗi, 0 regression)**.
  - **Kịch bản Demo CLI (`scripts/run_demo_scenario.py`)**: **`26/26` giao dịch on-chain thành công, `0` lỗi phát sinh ngoài dự kiến** (đạt chuẩn Rubric `<= 1 lỗi`).

---

## 1. Bảng Đối chiếu Nghiệm thu HI06 (Kế hoạch Triển khai & Rubric 50 điểm)

| Tiêu chí HI06 / Rubric | Kịch bản kiểm thử & minh chứng thực tế | File kiểm thử / script | Kết quả |
|---|---|---|---|
| **Kịch bản Demo 4 bước chuẩn (`1,000 → 500 → 60 ngày → trả + rút`)** | Lender A gửi `1,000 MyUSDT` (Position NFT `#1`) → Borrower A khóa `CollateralNFT #1` & vay `500 MyUSDT` (`LTV = 50%`, `HF = 1.60`) kèm PDF mã hóa AES-256-GCM lưu IPFS CID + RBAC (`200` owner / `403` Lender) → tua `60 ngày`, trả `508.219181 MyUSDT` (gốc `500` + lãi `8.219181`), nhận lại `CollateralNFT #1`, `DebtToken = 0` → Lender A rút đúng `1,008.219181 MyUSDT` (`1,000 + 8.219181`, khớp từng wei theo quy tắc Pool). | `scripts/run_demo_scenario.py`, `tests/test_lending_pool.py` | **PASS** |
| **Chặn vay vượt LTV 70% & cho phép đúng biên 70%** | Vay `750/1,000` (75% LTV) bị revert `ExceedsMaxLTV` (`0xd83e978f`, HTTP `400`); vay đúng biên `700/1,000` (70% LTV) thành công với `DebtToken = 700`; vay thêm chỉ `1 wei` tiếp tục revert `ExceedsMaxLTV`. | `tests/test_lending_pool.py`, `tests/HI03_Constraints.test.js` | **PASS** |
| **Rút vốn theo số dư thực tế của Pool (`MyUSDT.balanceOf(pool)`)** | Khi Pool có `1,000` nhưng đã cho vay `500` (rỗi `500`), rút `501` (pytest) hoặc `600` (demo script) đều revert `InsufficientPoolLiquidity` (`0x7d61b360`, HTTP `409`); rút `400` còn `100` rỗi rồi thử rút `101` tiếp tục revert. | `tests/test_lending_pool.py`, `tests/HI03_Constraints.test.js` | **PASS** |
| **Phân quyền (Access Control) trên mint/burn, DebtToken & Oracle** | Ví ngoài gọi `mint`/`burn` trên `DebtToken`, `CollateralReceiptNFT`, `LendingPositionNFT` revert `UnauthorizedPool` (`0x38c4e038`, HTTP `403`); gọi `DebtToken.transfer()` revert `DebtNonTransferable` (`0x4f079b52`, HTTP `403`); ví ngoài sửa `PriceOracle` hoặc `LendingPool.setPriceOracle()` revert `OwnableUnauthorizedAccount` (`0x118cdaa7`, HTTP `403`). | `tests/test_lending_pool.py`, `backend/config/errors.py` | **PASS** |
| **Tính lãi 30 ngày theo Timestamp & Đa kỳ Không hồi tố** | Kiểm chứng lãi 30 ngày ở mức `50% utilization` (`10% APR`) khớp sai số `<= 1e-12 MyUSDT` với `constants.calculate_simple_interest()`; Lender B nạp thêm `1,000` hạ utilization xuống `25%` (`7.5% APR`) trong 30 ngày kế tiếp và xác nhận không hồi tố sang 30 ngày đầu. | `tests/test_lending_pool.py`, `tests/HI04_TimestampInterest.test.js` | **PASS** |
| **Đường thế chấp ERC-20 song song với `CollateralNFT`** | Borrower thế chấp `1,000` token ERC-20 (`depositCollateral(1000e18, false)`, không làm phồng `availableLiquidity`), vay `500 MyUSDT`, tua **30 ngày**, trả đủ gốc + lãi, đốt `DebtToken` về `0` và nhận lại đúng `1,000` token ERC-20. | `tests/test_lending_pool.py` | **PASS** |
| **Chuyển nhượng `LendingPositionNFT` (`A → B`)** | Lender A chuyển `LendingPositionNFT` sang Lender B → `ownerOf` đổi sang Lender B, chủ cũ Lender A bị chặn `NotPositionOwner` (`0x606840e0`, HTTP `403`), Lender B rút trọn vẹn gốc + lãi; rút lần 2 sau burn bị chặn `PositionNotFound` (`404`). | `scripts/run_demo_scenario.py`, `tests/test_lending_pool.py` | **PASS** |
| **Giảm giá Oracle `-40%` & Thanh lý `liquidate()` khi `HF < 1.0`** | Khi `HF = 1.60` bị chặn `HealthFactorSafe` (`0x053bbeed`, HTTP `400`); giảm giá `-40%` (`6000 BPS`) đẩy `HF = 0.96 (LIQUIDATABLE)` và khoản vay vẫn `active = true` cho đến khi Liquidator gửi `liquidate()`, thu giữ `CollateralNFT #2`, đốt `DebtToken` về `0` và Pool khôi phục `1,000.000005 MyUSDT`. | `scripts/run_demo_scenario.py`, `tests/test_lending_pool.py` | **PASS** |
| **Chặn chạy demo mutation lên Sepolia / Mainnet** | `run_demo_scenario()` gọi `assert_local_demo_chain()` và ném `PermissionError` ngay lập tức nếu `chain_id == 11155111` (Sepolia) hoặc mạng khác `31337`. | `tests/test_lending_pool.py` | **PASS** |
| **Ngân sách lỗi giao dịch demo (Rubric `<= 1` lỗi)** | Thực thi trọn vẹn `26/26` giao dịch on-chain trên Local Hardhat với `unexpected_demo_errors = 0`. | `reports/Hieu/hi06_demo_execution_log.json` | **PASS** |

---

## 2. Kết quả Chạy Thực tế Kịch bản Demo 4 Bước + Mở rộng (Local Hardhat `31337`)

Nguồn log đầy đủ lưu tại [`hi06_demo_execution_log.json`](hi06_demo_execution_log.json) (thời điểm chạy `2026-11-29T06:03:43Z`).

### 2.1. Console Output Thực tế

```text
==============================================================================
HI06 - KICH BAN DEMO TU DONG 4 BUOC CHUAN + MO RONG (LOCAL HARDHAT 31337)
==============================================================================
LendingPool : 0x5FC8d32690cc91D4c39d9d3abcBD16989F875707
PriceOracle : 0x8A791620dd6260079BF849Dc5567aDC3F2FdC318
[BUOC 1] Lender A gui 1000.000000 MyUSDT -> Position NFT #1 | Pool avail=1000.000000 | tx=0xbbb51f476b0db518ddb23a1224c4f5855c2f12e87768ee9a4c4a22458eb6a934 | gas=276951
[BUOC 2] Borrower A khoa CollateralNFT #1 (Receipt #1) & vay 500.000000 MyUSDT | LTV=50.0% | HF=1.6000 (SAFE)
         PDF IPFS CID=bafkreify4nnqjeq6bk2frlughtahmxebpmeedytnkreihvqrdnet3yieae | SHA256=0edced9ba4712fc6... | Owner PDF OK=True | Lender HTTP=403 | tx=0x743a802846e94a0b82c47fbd82ed0bd214b5627e63592de88a9c6be806f3d559 | gas=344868
[BUOC 3] Tua 60.0 ngay -> Borrower A tra 508.219181 MyUSDT (goc 500 + lai 8.219181) | DebtToken=0 | NFT tra ve Borrower A | tx=0x6ed04edddfd31f278a6b66d3f9c16f9cc39b5e7595719c187c0fc885265290bc | gas=220551
[BUOC 4] Lender A rut 1008.219181 MyUSDT (goc 1000 + lai 8.219181) | So du cuoi=1008.219181 MyUSDT | tx=0x8c9b7815e0b987f4c3d57d948f92471b3a033e5bc5ba0fe419fa548f27c5f379 | gas=129917
[MO RONG A] Rang buoc bao mat & phan quyen: 7/7 PASS
[MO RONG B] Transfer LendingPositionNFT #2 A -> B | Lender A bi chan (NotPositionOwner) | Lender B rut 1000.000000 MyUSDT | tx=0x18273604b0762bd320dedb827bf346344167bd0a51ee93acb0f36eb9d4979950
[MO RONG C] Giam gia Oracle -40%: HF 1.6000 -> 0.9600 (LIQUIDATABLE) | Liquidator liquidate() tra 500.000005 MyUSDT, thu giu NFT #2 | Pool thu hoi 1000.000005 MyUSDT | tx=0xf14c0f27edb5e1f2aee458177d644be7e5cb99dc60dc51f0c86e51f14617eb2a
------------------------------------------------------------------------------
TONG KET LOI GIAO DICH DEMO: 26/26 thanh cong | unexpected_errors=0 (nguong Rubric <= 1) -> PASS
BANG CHUNG SEPOLIA (TACH RIENG): 7/7 contracts=True | 4/4 core smoke tx=True | screenshots=7
  Live Sepolia RPC read: connected=True | block=12234983 | 7/7 bytecode=True | 4/4 receipts=True
==============================================================================
```

### 2.2. Thống kê Gas & Transaction Chính theo Từng Bước

| Giai đoạn | Thao tác On-Chain chính | Block | Gas Used | Trạng thái | TxHash (Local `31337`) |
|---|---|---:|---:|---|---|
| **Bước 1** | `depositLender(1000 MyUSDT)` | `16` | `276,951` | `1 (SUCCESS)` | `0xbbb51f476b0db518ddb23a1224c4f5855c2f12e87768ee9a4c4a22458eb6a934` |
| **Bước 2a** | `depositCollateral(NFT #1)` | `18` | `412,239` | `1 (SUCCESS)` | `0xd3ddeca0ea072c272aaa68d71d7dfbc943b3372850a1255eadb97d817d91caa4` |
| **Bước 2b** | `borrow(500 MyUSDT, IPFS CID)` | `19` | `344,868` | `1 (SUCCESS)` | `0x743a802846e94a0b82c47fbd82ed0bd214b5627e63592de88a9c6be806f3d559` |
| **Bước 3** | `repay(508.219181 MyUSDT)` *(sau 60 ngày)* | `22` | `220,551` | `1 (SUCCESS)` | `0x6ed04edddfd31f278a6b66d3f9c16f9cc39b5e7595719c187c0fc885265290bc` |
| **Bước 4** | `withdrawLender(#1, 1008.219181 MyUSDT)` | `23` | `129,917` | `1 (SUCCESS)` | `0x8c9b7815e0b987f4c3d57d948f92471b3a033e5bc5ba0fe419fa548f27c5f379` |
| **Mở rộng B** | `LendingPositionNFT.safeTransferFrom(#2, A→B)` | `26` | `57,902` | `1 (SUCCESS)` | `0x18273604b0762bd320dedb827bf346344167bd0a51ee93acb0f36eb9d4979950` |
| **Mở rộng C1** | `PriceOracle.setPriceMultiplierBps(6000)` | `35` | `35,221` | `1 (SUCCESS)` | `0x9555c25dd29eb326d88553081b8f7faeb70b0cfa72bdbf02445a58d584d4fec0` |
| **Mở rộng C2** | `LendingPool.liquidate(Borrower B)` | `37` | `229,158` | `1 (SUCCESS)` | `0xf14c0f27edb5e1f2aee458177d644be7e5cb99dc60dc51f0c86e51f14617eb2a` |

- **Xác minh Hợp đồng PDF & IPFS (Bước 2)**:
  - `agreement_id`: `Q03-f20dc976-25c3-400b-b64b-3fb261dfc49c`
  - `cid`: `bafkreify4nnqjeq6bk2frlughtahmxebpmeedytnkreihvqrdnet3yieae`
  - `pdf_plaintext_sha256`: `0edced9ba4712fc640c896dae322949774d2a262cc6916fee474d7049dfd3b77`
  - `bound_loan_id`: `LOAN-LOCAL-0x3C44CdDd-19`
  - `owner_pdf_retrieve_verified`: `true` | `unauthorized_lender_retrieve_http_status`: `403`

### 2.3. Checklist Số lỗi Giao dịch Demo (Rubric TC2 — Ngưỡng Tối đa ≤ 1 lỗi)

| # | Phân đoạn Demo | Số giao dịch gửi | Thành công (`status=1`) | Lỗi ngoài dự kiến | Kết quả kiểm soát |
|---:|---|---:|---:|---:|:---:|
| 1 | Khởi tạo ví mẫu (`faucet` + `mintCollateral` #1) | `3` | `3` | `0` | **PASS** |
| 2 | **Bước 1** — Lender A nạp `1,000 MyUSDT` (`approve` + `depositLender`) | `2` | `2` | `0` | **PASS** |
| 3 | **Bước 2** — Borrower A khóa NFT #1, sinh PDF/IPFS & vay `500 MyUSDT` (`approve` + `depositCollateral` + `borrow`) | `3` | `3` | `0` | **PASS** |
| 4 | **Mở rộng A** — 7 kiểm thử chặn lỗi có chủ đích (LTV > 70%, Pool kẹt vốn, phân quyền mint/Oracle, thanh lý sớm, chủ cũ NFT) | `0` *(read/eth_call revert checks)* | `7/7` revert đúng mã lỗi | `0` | **PASS** |
| 5 | **Bước 3** — Tua 60 ngày & Borrower A trả `508.219181 MyUSDT` (`approve` + `repay`) | `2` | `2` | `0` | **PASS** |
| 6 | **Bước 4** — Lender A rút `1,008.219181 MyUSDT` (`withdrawLender`) | `1` | `1` | `0` | **PASS** |
| 7 | **Mở rộng B** — Chuyển nhượng `LendingPositionNFT #2` từ A → B & B rút đủ vốn | `4` | `4` | `0` | **PASS** |
| 8 | **Mở rộng C** — Giảm giá Oracle `-40%`, `liquidate()` & khôi phục thanh khoản Pool | `11` | `11` | `0` | **PASS** |
| | **TỔNG CỘNG (HI06 Automated Demo Run)** | **`26`** | **`26`** | **`0`** *(ngưỡng `<= 1`)* | **PASS** |

> [!TIP]
> Trong buổi diễn tập trực tiếp với MetaMask ở GĐ5 (`Q07`/`L06`), nhóm tiếp tục ghi nhận số lỗi trên cùng mẫu checklist này để bảo đảm tổng lỗi giao dịch demo không vượt quá **1 lỗi** theo Rubric TC2.

---

## 3. Bằng chứng Triển khai Sepolia Testnet (Tách riêng khỏi Local Demo)

> [!NOTE]
> Phần dưới đây là bằng chứng thực tế trên mạng công khai **Ethereum Sepolia (`Chain ID = 11155111`)**, tách biệt hoàn toàn với kịch bản tua thời gian / mock Oracle trên Local Hardhat (`31337`). Nguồn đối chiếu từ [`deployments/sepolia.json`](../../deployments/sepolia.json) kết hợp truy vấn chỉ đọc trực tiếp (`eth_getCode`, `getPoolInfo`, `getAvailableLiquidity`, `eth_getTransactionReceipt`) tại block **`12234983`**.

### 3.1. Xác minh 7/7 Smart Contract Đã Triển khai & Có Bytecode Sống trên Sepolia

- **Deployer**: `0x3bEda0f07bf14749B907707b6D48135f2B1a73E7`
- **Live RPC Read Verification**: `connected = true`, `chain_id = 11155111`, `latest_block = 12234983`, `all_7_contracts_have_bytecode = true`, `all_4_core_smoke_receipts_verified = true`
- **Trạng thái Pool đọc trực tiếp từ Sepolia**:
  - `totalSupplied = 500.000000 MyUSDT` (`500000000000000000000` wei)
  - `totalBorrowed = 0 MyUSDT`
  - `availableLiquidity = 500.0000053272450532 MyUSDT` (`500000005327245053200` wei — phản ánh cả lãi thực tế đã hoàn trả từ giao dịch smoke-test)

| # | Contract | Địa chỉ Sepolia (`11155111`) | Block | Bytecode Live | Giao dịch triển khai trên Sepolia Etherscan |
|---|---|---|---:|:---:|---|
| 1 | `MyUSDT` | `0xAaB07940F52BB7C105D17681f896E648b8A39881` | `12224514` | `true` | [`0x9f44c3...f0ec8e`](https://sepolia.etherscan.io/tx/0x9f44c3e3b087ce4c77305efdfcdc7f786ab1f6d0d97f335cb5f1f5cd82f0ec8e) |
| 2 | `CollateralNFT` | `0x19D6c92fd592f5B077189D4300a8737532506500` | `12224515` | `true` | [`0xa13436...54fc3c`](https://sepolia.etherscan.io/tx/0xa1343649a5ecfca3647a3a6cc9f291d1de0ee67c1b382e7c9ea4da8e3654fc3c) |
| 3 | `CollateralReceiptNFT` | `0x37daF2FA967b3A72024Ad7ED0BBCe889ab63f858` | `12224516` | `true` | [`0xf3621c...921940`](https://sepolia.etherscan.io/tx/0xf3621c54c7fff81621fe1a01a767caca0734fe8134375e570add4039ed921940) |
| 4 | `DebtToken` | `0x5893DE5fe88057dBdE28672C9d85Dcf2FdAaBc92` | `12224517` | `true` | [`0x711a42...e64768`](https://sepolia.etherscan.io/tx/0x711a426c32af6ac9dbc02dd7787766d882e1510ee2ddc10bd57c8241f9e64768) |
| 5 | `LendingPositionNFT` | `0x288bD02c150b2eEC0FCB82331791AB2dcC37C79F` | `12224518` | `true` | [`0xa7247f...3d87a4`](https://sepolia.etherscan.io/tx/0xa7247f8f3dea94dc3f5e3b66f5bbd893b81fd4f409d287af627bc0b6a83d87a4) |
| 6 | `LendingPool` | `0x2BC016744561Dca45a1398dF4309572ccB66a0c1` | `12224519` | `true` | [`0x59dcb5...87dd19`](https://sepolia.etherscan.io/tx/0x59dcb57103917c5357ccb7910dd8e0f34f5d4ab6e0232ecad00128306987dd19) |
| 7 | `PriceOracle` | `0x85cdeb0BA90C69006D61f13F131BC03f16Da484a` | `12224540` | `true` | [`0x8a4fb3...28dfb4f`](https://sepolia.etherscan.io/tx/0x8a4fb3fc4f38d8e178a6a727f73af188391410cd9b93d5dc106aa2acd28dfb4f) |

### 3.2. 4/4 Giao dịch Smoke-Test Nghiệp vụ trên Sepolia (Receipt On-Chain Live + Ảnh chụp Etherscan)

Toàn bộ 4 receipt dưới đây đều trỏ tới `to = 0x2BC016744561Dca45a1398dF4309572ccB66a0c1` (`LendingPool`) và đã được truy vấn xác nhận sống bằng `eth_getTransactionReceipt` (`https://1rpc.io`):

| Nghiệp vụ | Block | Gas Used (Receipt) | Event Logs | Receipt Status | Sepolia Etherscan Link | Ảnh chụp Minh chứng |
|---|---:|---:|---:|:---:|---|---|
| `depositLender` | `12224588` | `1,109,031` | `5` | `1 (SUCCESS)` | [`0xca7980...ee6474`](https://sepolia.etherscan.io/tx/0xca79806161e128a215c9a323e9d8f647cfa2b863e12c7010d156493ddbee6474) | [`sepolia_04_tx_deposit_lender.png`](../Quan/screenshots/sepolia_04_tx_deposit_lender.png) |
| `depositCollateral` | `12224591` | `1,668,587` | `4` | `1 (SUCCESS)` | [`0xe4c9bb...f5196`](https://sepolia.etherscan.io/tx/0xe4c9bb82a72c2cf01290edf03eb8c9c8ffb9427a9556e782af07b1689d1f5196) | [`sepolia_05_tx_deposit_collateral_nft.png`](../Quan/screenshots/sepolia_05_tx_deposit_collateral_nft.png) |
| `borrow` | `12224611` | `1,049,647` | `5` | `1 (SUCCESS)` | [`0xae4834...72bf8f`](https://sepolia.etherscan.io/tx/0xae4834106c6911370355a9018bdb78fc40bac5adc320c3a7d0ff80abef72bf8f) | [`sepolia_06_tx_borrow.png`](../Quan/screenshots/sepolia_06_tx_borrow.png) |
| `repay` | `12224613` | `432,537` | `9` | `1 (SUCCESS)` | [`0x7b01af...88157d`](https://sepolia.etherscan.io/tx/0x7b01aff9caae11dedcd9908ee60e713c477b21047cc5b0741a9370cec588157d) | [`sepolia_07_tx_repay.png`](../Quan/screenshots/sepolia_07_tx_repay.png) |

Các ảnh chụp xác minh hợp đồng trên Etherscan (`sepolia_01`–`sepolia_03`):
- [`sepolia_01_lending_pool_contract.png`](../Quan/screenshots/sepolia_01_lending_pool_contract.png)
- [`sepolia_02_price_oracle_contract.png`](../Quan/screenshots/sepolia_02_price_oracle_contract.png)
- [`sepolia_03_deployer_all_7_contracts.png`](../Quan/screenshots/sepolia_03_deployer_all_7_contracts.png)
