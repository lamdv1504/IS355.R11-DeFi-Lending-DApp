# H04 – Báo cáo Benchmark Chi phí Gas, Hiệu năng IPFS & Chuyên đề Tài chính Toàn diện (Financial Inclusion)

- **Công việc**: `H04` – Hùng (Giai đoạn 5 – Benchmark, Phân tích Tài chính toàn diện & Đóng góp Tiêu chí 5)
- **Nhánh thực hiện**: `feature/hung-gd5-h04-benchmark-financial-inclusion`
- **Thời điểm đo đạc (UTC)**: `2026-11-29T06:40:02Z`
- **Script tái lập benchmark**: [`scripts/benchmark_h04.py`](../scripts/benchmark_h04.py)
- **Dữ liệu đo thô (JSON)**: [`reports/Hung/h04_benchmark_results.json`](Hung/h04_benchmark_results.json)
- **Bộ kiểm thử tự động H04**: [`tests/test_h04_benchmark.py`](../tests/test_h04_benchmark.py)
- **Tài liệu bàn giao cho `Q07` / `L06`**: [`docs/Hung/h04_benchmark_financial_inclusion_handoff.md`](../docs/Hung/h04_benchmark_financial_inclusion_handoff.md)

> [!NOTE]
> Toàn bộ số liệu trong báo cáo được đo trực tiếp từ giao dịch thật trên **Hardhat Local (`Chain ID = 31337`, `solc 0.8.24`, `paris`)**, biên nhận giao dịch sống trên **Ethereum Sepolia Testnet (`Chain ID = 11155111`, truy vấn chỉ đọc tại block `12235152`)** và đồng hồ độ phân giải cao `time.perf_counter()` trên pipeline IPFS/FastAPI thật của dự án. Môi trường Local và Testnet được tách bạch hoàn toàn; không sử dụng dữ liệu giả hoặc tự khẳng định điểm số.

---

## Bảng chữ viết tắt (Đóng góp cho Tiêu chí 5)

**Bảng 0: Danh mục chữ viết tắt và thuật ngữ sử dụng trong báo cáo**

| Ký hiệu | Thuật ngữ tiếng Anh | Diễn giải tiếng Việt |
|---|---|---|
| **AAD** | Additional Authenticated Data | Dữ liệu xác thực bổ sung gắn với bản mã trong AES-256-GCM để chống tráo đổi ngữ cảnh/chủ sở hữu |
| **AES-256-GCM** | Advanced Encryption Standard 256-bit Galois/Counter Mode | Chuẩn mã hóa đối xứng có xác thực toàn vẹn (AEAD), dùng khóa 256-bit và nonce 96-bit |
| **APR** | Annual Percentage Rate | Lãi suất danh nghĩa hằng năm tính theo lãi đơn trên chuỗi (`block.timestamp`) |
| **APY** | Annual Percentage Yield | Lãi suất thực hưởng quy đổi hằng năm theo lãi kép tham khảo (gộp theo ngày) |
| **BPS** | Basis Points | Điểm cơ bản (`10,000 BPS = 100%`, `7,000 BPS = 70% LTV`, `8,000 BPS = 80%` ngưỡng thanh lý) |
| **CIC** | Credit Information Center | Trung tâm Thông tin Tín dụng Quốc gia (hệ thống chấm điểm tín dụng ngân hàng truyền thống tại Việt Nam) |
| **CID** | Content Identifier | Mã định danh nội dung phi tập trung trên IPFS (`CIDv1` chuẩn `raw-leaves`, gắn chặt hàm băm SHA-256) |
| **DApp** | Decentralized Application | Ứng dụng phi tập trung tương tác trực tiếp với Smart Contract thông qua ví không lưu ký (MetaMask) |
| **DeFi** | Decentralized Finance | Tài chính phi tập trung vận hành trên nền tảng Blockchain và hợp đồng thông minh |
| **EIP** | Ethereum Improvement Proposal | Đề xuất cải tiến chuẩn kỹ thuật Ethereum (ví dụ EIP-20, EIP-721, EIP-1559, EIP-191) |
| **ERC-20 / ERC-721** | Ethereum Request for Comments 20 / 721 | Chuẩn token thay thế được (`MyUSDT`, `DebtToken`) và chuẩn NFT duy nhất (`CollateralNFT`, `CollateralReceiptNFT`, `LendingPositionNFT`) |
| **EVM** | Ethereum Virtual Machine | Máy ảo thực thi bytecode của hợp đồng thông minh trên Ethereum và các mạng tương thích |
| **HF** | Health Factor | Hệ số sức khỏe khoản vay chuẩn hóa theo WAD (`1e18`); `HF >= 1.5` An toàn, `1.0 <= HF < 1.5` Cảnh báo, `HF < 1.0` Đủ điều kiện thanh lý |
| **HKDF** | HMAC-based Extract-and-Expand Key Derivation Function | Hàm dẫn xuất khóa con theo từng tài liệu từ khóa chủ (dùng SHA-256) |
| **IPFS** | InterPlanetary File System | Hệ thống lưu trữ tệp phân tán định địa chỉ theo nội dung |
| **LTV** | Loan-to-Value | Tỷ lệ dư nợ trên giá trị tài sản thế chấp (trần hệ thống `<= 70%`) |
| **NFT** | Non-Fungible Token | Tài sản số duy nhất đại diện cho tài sản thế chấp, biên nhận khóa hoặc vị thế cho vay |
| **RBAC** | Role-Based Access Control | Cơ chế kiểm soát truy cập theo vai trò (`GUEST`, `BORROWER`, `LENDER`, `ADMIN`) và quyền sở hữu ví |
| **RWA** | Real-World Asset | Tài sản thế giới thực được số hóa lên Blockchain |
| **WAD** | 18-decimal Fixed-Point Unit | Đơn vị số dấu phẩy động cố định 18 chữ số thập phân (`1 WAD = 10^18 wei`) |

---

## 1. Phương pháp Đo đạc & Cấu hình Thực nghiệm

Để bảo đảm số liệu minh bạch và có thể tái lập 100% trên mọi máy kiểm thử, toàn bộ phép đo được thực hiện theo 3 lớp độc lập:

1. **Đo Gas mức Unit Test bằng Hardhat Gas Reporter**: Chạy `$env:REPORT_GAS='true'; npm test` trên toàn bộ **119 bài kiểm thử Solidity** (`H01`, `H02`, `HI01`–`HI05`) với trình biên dịch `solc 0.8.24`, `optimizer = true (200 runs)`, `evmVersion = paris`, giới hạn block `60,000,000 gas` để thu thập giá trị `Min`, `Max`, `Avg` và số lượt gọi (`# calls`) của mọi phương thức và hợp đồng triển khai.
2. **Đo Gas & Phí giao dịch từ `txReceipt` thực tế (Local Hardhat `31337` vs. Sepolia `11155111`)**:
   - Trên **Hardhat Local (`31337`)**: Script [`scripts/benchmark_h04.py`](../scripts/benchmark_h04.py) triển khai sạch bộ 7 hợp đồng trên node cô lập và gọi thực tế đủ **7 hàm nghiệp vụ bắt buộc** (cả hai nhánh thế chấp `CollateralNFT` và `ERC-20`), đọc trực tiếp `gasUsed` và `effectiveGasPrice` từ `w3.eth.wait_for_transaction_receipt()`.
   - Trên **Ethereum Sepolia (`11155111`)**: Truy vấn **chỉ đọc (read-only)** trực tiếp `eth_getTransactionReceipt` cho cả **7 giao dịch triển khai hợp đồng** và **4 giao dịch smoke-test** (`depositLender`, `depositCollateral`, `borrow`, `repay`) từ [`deployments/sepolia.json`](../deployments/sepolia.json) tại block `12235152` (qua `https://ethereum-sepolia-rpc.publicnode.com` và `https://1rpc.io`).
3. **Đo Hiệu năng IPFS bằng `time.perf_counter()`**: Mỗi công đoạn trong pipeline (`ReportLab PDF → SHA-256 → AES-256-GCM → IPFS Upload CIDv1 → Gateway Retrieve/Decrypt/Verify` và đường gọi HTTP giao diện `FastAPI` có xác thực EIP-191) được chạy 1 vòng khởi động (*warm-up*) rồi đo lặp **`N = 10` lần** để thống kê `Min`, `Avg`, `Median`, `P95` và `Max` (đơn vị `ms`).

---

## 2. Benchmark Chi phí Gas của Hệ thống Smart Contract

### 2.1. Tổng hợp Gas từ Hardhat Gas Reporter (119 Unit Tests Solidity)

**Bảng 1: Kết quả Hardhat Gas Reporter trên toàn bộ 7 nghiệp vụ cốt lõi và chi phí triển khai 7 hợp đồng MVP (Nguồn: `REPORT_GAS=true npm test`, Hardhat `2.22.18`, `solc 0.8.24`, `optimizer 200 runs`, EVM `paris`, đơn vị: `gas`)**

| Hợp đồng | Phương thức / Triển khai | Gas Min | Gas Max | Gas Trung bình (Avg) | Số lượt gọi (`# calls`) / `% Block Limit` |
|---|---|---:|---:|---:|---:|
| `LendingPool` | `depositLender(uint256)` | `247,551` | `286,551` | `275,970` | `56 calls` |
| `LendingPool` | `depositCollateral(uint256,bool)` | `397,899` | `418,249` | `409,104` | `52 calls` |
| `LendingPool` | `borrow(uint256,string)` | `178,181` | `346,671` | `323,278` | `50 calls` |
| `LendingPool` | `repay(uint256)` | `128,111` | `220,551` | `186,105` | `21 calls` |
| `LendingPool` | `liquidate(address)` | `203,048` | `229,148` | `220,184` | `12 calls` |
| `LendingPool` | `withdrawLender(uint256,uint256)` | `97,886` | `129,917` | `111,861` | `23 calls` |
| `LendingPositionNFT` | `safeTransferFrom(address,address,uint256)` | `57,890` | `57,902` | `57,895` | `9 calls` |
| `LendingPositionNFT` | `transferFrom(address,address,uint256)` | `53,043` | `55,043` | `53,710` | `3 calls` |
| `MyUSDT` | `approve(address,uint256)` *(phụ trợ)* | `24,422` | `46,706` | `45,821` | `95 calls` |
| `CollateralNFT` | `approve(address,uint256)` *(phụ trợ)* | `48,679` | `48,691` | `48,690` | `41 calls` |
| `MyUSDT` | `faucet(address,uint256)` *(phụ trợ)* | `36,157` | `53,281` | `52,573` | `73 calls` |
| `PriceOracle` | `setPriceMultiplierBps(uint256)` *(local demo)* | `35,221` | `35,221` | `35,221` | `11 calls` |
| **Deploy** | `MyUSDT` | — | — | `709,269` | `1.2 %` block limit |
| **Deploy** | `CollateralNFT` | — | — | `1,388,400` | `2.3 %` block limit |
| **Deploy** | `CollateralReceiptNFT` | — | — | `1,446,430` | `2.4 %` block limit |
| **Deploy** | `DebtToken` | — | — | `725,206` | `1.2 %` block limit |
| **Deploy** | `LendingPositionNFT` | — | — | `1,244,470` | `2.1 %` block limit |
| **Deploy** | `LendingPool` | `3,390,742` | `3,413,148` | `3,403,753` | `5.7 %` block limit |
| **Deploy** | `PriceOracle` | — | — | `656,292` | `1.1 %` block limit |

### 2.2. Benchmark Gas & Phí giao dịch Thực tế từ Web3.py `txReceipt` (Local Hardhat `31337`)

**Bảng 2: Số liệu `gasUsed` và quy đổi phí giao dịch (ETH/Gwei) trích từ `txReceipt` thật trên Local Hardhat (`Chain ID = 31337`) (Nguồn: [`h04_benchmark_results.json`](Hung/h04_benchmark_results.json), chạy `scripts/benchmark_h04.py`, đơn vị: `gas`, `Gwei`, `ETH`)**

| STT | Nghiệp vụ | Hợp đồng | `gasUsed` (Local `31337`) | `effectiveGasPrice` thực (Gwei) | Phí thực Local (ETH) | Phí tham khảo @ `0.05 Gwei` *(L2)* (ETH) | Phí tham khảo @ `1 Gwei` (ETH) | Phí tham khảo @ `5 Gwei` (ETH) | Phí tham khảo @ `20 Gwei` *(L1 cao điểm)* (ETH) |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | `depositLender` | `LendingPool` | `281,751` | `1.048717` | `0.00029548` | `0.00001409` | `0.00028175` | `0.00140876` | `0.00563502` |
| 2a | `depositCollateral (NFT)` | `LendingPool` | `412,239` | `1.037358` | `0.00042764` | `0.00002061` | `0.00041224` | `0.00206120` | `0.00824478` |
| 2b | `depositCollateral (ERC-20)` | `LendingPool` | `410,365` | `1.007591` | `0.00041348` | `0.00002052` | `0.00041036` | `0.00205183` | `0.00820730` |
| 3 | `borrow` *(+ lưu IPFS CID)* | `LendingPool` | `344,868` | `1.032752` | `0.00035616` | `0.00001724` | `0.00034487` | `0.00172434` | `0.00689736` |
| 4 | `repay` *(60 ngày, mở khóa NFT)* | `LendingPool` | `220,532` | `1.021982` | `0.00022538` | `0.00001103` | `0.00022053` | `0.00110266` | `0.00441064` |
| 5 | `withdrawLender` *(gốc + lãi)* | `LendingPool` | `116,237` | `1.019255` | `0.00011848` | `0.00000581` | `0.00011624` | `0.00058119` | `0.00232474` |
| 6 | `transferPositionNFT` *(A → B)* | `LendingPositionNFT` | `57,902` | `1.012926` | `0.00005865` | `0.00000290` | `0.00005790` | `0.00028951` | `0.00115804` |
| 7a | `liquidate (NFT)` *(HF = 0.96)* | `LendingPool` | `229,329` | `1.003004` | `0.00023002` | `0.00001147` | `0.00022933` | `0.00114664` | `0.00458658` |
| 7b | `liquidate (ERC-20)` *(+5% bonus)* | `LendingPool` | `210,700` | `1.002631` | `0.00021125` | `0.00001053` | `0.00021070` | `0.00105350` | `0.00421400` |
| *Phụ* | `approve` (ERC-20 `MyUSDT`) | `MyUSDT` | `46,406` | `1.055664` | `0.00004899` | `0.00000232` | `0.00004641` | `0.00023203` | `0.00092812` |
| *Phụ* | `approve` (ERC-721 `CollateralNFT`) | `CollateralNFT` | `48,691` | `1.042684` | `0.00005077` | `0.00000243` | `0.00004869` | `0.00024346` | `0.00097382` |
| *Phụ* | `faucet` (`1,000 MyUSDT`) | `MyUSDT` | `53,281` | `1.210954` | `0.00006452` | `0.00000266` | `0.00005328` | `0.00026640` | `0.00106562` |
| **Tổng** | **Trọn chu kỳ 4 bước chuẩn** *(5 tx cốt lõi)* | `LendingPool` | **`1,375,627`** | *~1.03 Gwei* | **`0.00142313`** | **`0.00006878`** | **`0.00137563`** | **`0.00687814`** | **`0.02751254`** |
| **Tổng** | **Deploy cả 7 hợp đồng MVP** | *7 contracts* | **`9,560,809`** | *1.27–1.88 Gwei* | **`0.01505273`** | **`0.00047804`** | **`0.00956081`** | **`0.04780405`** | **`0.19121618`** |

**Nhận xét kỹ thuật từ Bảng 1 và Bảng 2**:
- **`depositCollateral` (`~412k gas`) và `borrow` (`~345k gas`) tiêu tốn gas cao nhất** do thực hiện đồng thời nhiều thao tác ghi trạng thái (*cold `SSTORE`*) và gọi chéo hợp đồng: chuyển quyền lưu ký `CollateralNFT`/`MyUSDT`, phát hành `CollateralReceiptNFT`, ghi chuỗi `ipfsAgreementCid` (`string` 59 ký tự chiếm 3 storage slot), mint `DebtToken` và cập nhật chỉ số lãi tích lũy (`_accruePoolInterest`).
- **`transferPositionNFT` (`57,902 gas`) là thao tác nhẹ nhất**, giúp người cho vay chuyển nhượng quyền thu hồi gốc + lãi trên thị trường thứ cấp với chi phí chỉ bằng **14%** chi phí gửi thế chấp ban đầu.
- **Tối ưu giải phóng bộ nhớ (Gas Refund)**: `repay` (`220,532 gas`) và `withdrawLender` (`116,237 gas`) tiêu tốn ít gas hơn đáng kể so với `borrow`/`depositLender` nhờ cơ chế xóa/reset storage slot (`DebtToken.burn`, `CollateralReceiptNFT.settleReceipt`, `LendingPositionNFT.burnPosition`).

### 2.3. Đối chiếu Biên nhận Gas Thực tế trên Ethereum Sepolia Testnet (`Chain ID = 11155111`)

**Bảng 3: Số liệu `gasUsed` và `effectiveGasPrice` xác minh sống bằng `eth_getTransactionReceipt` trên Ethereum Sepolia (`Chain ID = 11155111`, truy vấn chỉ đọc tại block `12235152` qua `https://1rpc.io`) (Nguồn: [`deployments/sepolia.json`](../deployments/sepolia.json) & [`h04_benchmark_results.json`](Hung/h04_benchmark_results.json))**

| Nhóm | Giao dịch / Hợp đồng | Block Sepolia | `gasUsed` (Sepolia) | `effectiveGasPrice` thực (wei) | Phí thực trả trên Sepolia (wei / ETH) | Event Logs | Trạng thái | Sepolia Etherscan |
|---|---|---:|---:|---:|---:|---:|:---:|---|
| **Smoke Test** | `depositLender` (`500 MyUSDT`) | `12224588` | `1,109,031` | `17 wei` | `18,853,527 wei` (`~1.89e-11 ETH`) | `5` | `1 (SUCCESS)` | [`0xca7980...ee6474`](https://sepolia.etherscan.io/tx/0xca79806161e128a215c9a323e9d8f647cfa2b863e12c7010d156493ddbee6474) |
| **Smoke Test** | `depositCollateral` (`NFT #1`) | `12224591` | `1,668,587` | `18 wei` | `30,034,566 wei` (`~3.00e-11 ETH`) | `4` | `1 (SUCCESS)` | [`0xe4c9bb...f5196`](https://sepolia.etherscan.io/tx/0xe4c9bb82a72c2cf01290edf03eb8c9c8ffb9427a9556e782af07b1689d1f5196) |
| **Smoke Test** | `borrow` (`100 MyUSDT` + CID) | `12224611` | `1,049,647` | `19 wei` | `19,943,293 wei` (`~1.99e-11 ETH`) | `5` | `1 (SUCCESS)` | [`0xae4834...72bf8f`](https://sepolia.etherscan.io/tx/0xae4834106c6911370355a9018bdb78fc40bac5adc320c3a7d0ff80abef72bf8f) |
| **Smoke Test** | `repay` *(tất toán + mở khóa)* | `12224613` | `432,537` | `20 wei` | `8,650,740 wei` (`~8.65e-12 ETH`) | `9` | `1 (SUCCESS)` | [`0x7b01af...88157d`](https://sepolia.etherscan.io/tx/0x7b01aff9caae11dedcd9908ee60e713c477b21047cc5b0741a9370cec588157d) |
| **Deploy** | `MyUSDT` | `12224514` | `4,536,325` | `16 wei` | `72,581,200 wei` (`~7.26e-11 ETH`) | `2` | `1 (SUCCESS)` | [`0x9f44c3...f0ec8e`](https://sepolia.etherscan.io/tx/0x9f44c3e3b087ce4c77305efdfcdc7f786ab1f6d0d97f335cb5f1f5cd82f0ec8e) |
| **Deploy** | `CollateralNFT` | `12224515` | `9,498,334` | `16 wei` | `151,973,344 wei` (`~1.52e-10 ETH`) | `1` | `1 (SUCCESS)` | [`0xa13436...54fc3c`](https://sepolia.etherscan.io/tx/0xa1343649a5ecfca3647a3a6cc9f291d1de0ee67c1b382e7c9ea4da8e3654fc3c) |
| **Deploy** | `CollateralReceiptNFT` | `12224516` | `9,911,522` | `16 wei` | `158,584,352 wei` (`~1.59e-10 ETH`) | `1` | `1 (SUCCESS)` | [`0xf3621c...921940`](https://sepolia.etherscan.io/tx/0xf3621c54c7fff81621fe1a01a767caca0734fe8134375e570add4039ed921940) |
| **Deploy** | `DebtToken` | `12224517` | `4,797,892` | `16 wei` | `76,766,272 wei` (`~7.68e-11 ETH`) | `1` | `1 (SUCCESS)` | [`0x711a42...e64768`](https://sepolia.etherscan.io/tx/0x711a426c32af6ac9dbc02dd7787766d882e1510ee2ddc10bd57c8241f9e64768) |
| **Deploy** | `LendingPositionNFT` | `12224518` | `8,467,168` | `15 wei` | `127,007,520 wei` (`~1.27e-10 ETH`) | `1` | `1 (SUCCESS)` | [`0xa7247f...3d87a4`](https://sepolia.etherscan.io/tx/0xa7247f8f3dea94dc3f5e3b66f5bbd893b81fd4f409d287af627bc0b6a83d87a4) |
| **Deploy** | `LendingPool` | `12224519` | `23,695,376` | `15 wei` | `355,430,640 wei` (`~3.55e-10 ETH`) | `1` | `1 (SUCCESS)` | [`0x59dcb5...87dd19`](https://sepolia.etherscan.io/tx/0x59dcb57103917c5357ccb7910dd8e0f34f5d4ab6e0232ecad00128306987dd19) |
| **Deploy** | `PriceOracle` | `12224540` | `4,343,000` | `15 wei` | `65,145,000 wei` (`~6.51e-11 ETH`) | `1` | `1 (SUCCESS)` | [`0x8a4fb3...28dfb4f`](https://sepolia.etherscan.io/tx/0x8a4fb3fc4f38d8e178a6a727f73af188391410cd9b93d5dc106aa2acd28dfb4f) |

> [!IMPORTANT]
> **Giải thích chênh lệch `gasUsed` giữa Local Hardhat (`paris`) và Sepolia Testnet (`11155111`)**:
> Số liệu đo thực tế cho thấy `gasUsed` trên Sepolia cao hơn khoảng `2.0x–4.0x` (với giao dịch nghiệp vụ) và `~6.4x` (với giao dịch tạo hợp đồng mới) so với Hardhat `2.22.18` (đang chạy lịch biểu gas `paris`). Nguyên nhân là mạng thử nghiệm Sepolia đã kích hoạt các nâng cấp biểu giá gas trạng thái mới (tăng trọng số gas cho khởi tạo mã hợp đồng và tạo slot storage mới để hạn chế phình trạng thái toàn cục). Trong khi đó, do mức độ nghẽn thấp trên Sepolia tại thời điểm triển khai, `effectiveGasPrice` chỉ ở mức `15–20 wei`, nên tổng phí thực chi cho toàn bộ 7 deploy + 4 smoke-test chỉ khoảng `~1.08e-9 ETH` (gần như bằng 0).

![Hình 1: Benchmark Chi phí Gas theo từng Nghiệp vụ Smart Contract](Hung/charts/h04_gas_benchmark.png)

*Hình 1: So sánh `gasUsed` giữa các nghiệp vụ cốt lõi của `LendingPool` và `LendingPositionNFT` trên Local Hardhat (`31337`, `paris`) và Ethereum Sepolia (`11155111`, live `txReceipt`). Nguồn: Tự đo bằng [`scripts/benchmark_h04.py`](../scripts/benchmark_h04.py).*

---

## 3. Benchmark Hiệu năng Hệ thống Lưu trữ IPFS & Phân quyền RBAC

**Bảng 4: Thời gian thực thi từng công đoạn tạo PDF, băm SHA-256, mã hóa AES-256-GCM, Upload/Retrieve IPFS và đường gọi HTTP FastAPI giao diện (`time.perf_counter()`, `N = 10` vòng lặp sau 1 vòng warm-up, đơn vị: `ms`, kích thước: `bytes`) (Nguồn: [`h04_benchmark_results.json`](Hung/h04_benchmark_results.json))**

| Tầng đo | Công đoạn / Thao tác | Kích thước dữ liệu (bytes) | Min (ms) | Trung bình — Avg (ms) | Trung vị — Median (ms) | P95 (ms) | Max (ms) |
|---|---|---:|---:|---:|---:|---:|---:|
| **Tạo & Mã hóa PDF** | 1. Sinh Loan Agreement PDF (ReportLab, font Unicode tiếng Việt) | `87,279` | `16.351` | `16.595` | `16.492` | `17.689` | `17.689` |
| **Tạo & Mã hóa PDF** | 2. Băm toàn vẹn SHA-256 của tệp PDF bản rõ | `87,279` | `0.040` | `0.041` | `0.041` | `0.041` | `0.041` |
| **Tạo & Mã hóa PDF** | 3. Mã hóa `AES-256-GCM` (HKDF-SHA256 + 12B nonce + AAD) | `87,279` → `117,264` *(envelope)* | `0.280` | `0.289` | `0.287` | `0.314` | `0.314` |
| **Upload IPFS (`local_store`)** | 4. Đẩy bản mã PDF lên IPFS (`CIDv1` + lưu trữ cục bộ) | `117,264` | `1.756` | `4.218` | `2.176` | `18.844` | `18.844` |
| **Upload IPFS (`local_store`)** | 5. **Trọn chu trình**: PDF → SHA-256 → AES-GCM → IPFS CID | `87,279` *(plaintext)* | `25.425` | `32.415` | `33.258` | `36.115` | `36.115` |
| **Upload IPFS (`local_store`)** | 6. Mã hóa & Upload **Credit Report JSON** (`PRIVATE`) | `2,145` *(plaintext)* | `7.687` | `16.718` | `17.144` | `19.970` | `19.970` |
| **Upload IPFS (`local_store`)** | 7. Upload **Audit Logs JSON** (`PUBLIC`, không mã hóa) | `5,351` *(plaintext)* | `7.813` | `13.370` | `13.300` | `20.266` | `20.266` |
| **Gateway Retrieve** | 8. Tải CID + RBAC + Giải mã + Xác minh SHA-256 (**PDF**) | `87,279` | `0.792` | `0.939` | `0.921` | `1.129` | `1.129` |
| **Gateway Retrieve** | 9. Tải CID + RBAC + Giải mã + Xác minh SHA-256 (**Credit JSON**) | `2,145` | `0.305` | `0.370` | `0.350` | `0.500` | `0.500` |
| **Gateway Retrieve** | 10. Tải CID + Xác minh SHA-256 (**Audit Logs PUBLIC**) | `5,351` | `0.227` | `0.243` | `0.234` | `0.276` | `0.276` |
| **UI HTTP API (`FastAPI`)** | 11. `POST /api/ipfs/create-agreement` *(Auth + đọc Web3.py + PDF + IPFS)* | `87,279` | `120.017` | `124.734` | `123.373` | `136.777` | `136.777` |
| **UI HTTP API (`FastAPI`)** | 12. `GET /api/ipfs/documents/{cid}/retrieve` (**Owner PDF → `HTTP 200`**) | `87,279` | `3.092` | `3.434` | `3.334` | `4.047` | `4.047` |
| **UI HTTP API (`FastAPI`)** | 13. `GET /api/ipfs/documents/{cid}/retrieve` (**Lender trái quyền → `HTTP 403`**) | *Chặn trước giải mã* | `2.132` | `2.357` | `2.291` | `2.814` | `2.814` |
| **UI HTTP API (`FastAPI`)** | 14. `GET /api/ipfs/documents/{cid}/retrieve` (**Audit Logs PUBLIC → `HTTP 200`**) | `5,351` | `2.556` | `2.915` | `2.803` | `3.620` | `3.620` |
| **Chrome UI thật (`/documents/`)** | 15. Click **"Tra cứu hồ sơ"** tải **Audit Logs PUBLIC (`HTTP 200`)** *(Chrome 158, `N=5`)* | `5,351` | `2,042.7` | `2,053.92` | `2,057.4` | `2,068.2` | `2,068.2` |
| **Chrome UI thật (`/documents/`)** | 16. Click **"Tra cứu hồ sơ"** tải **Loan Agreement PDF Owner (`HTTP 200` + Web Crypto SHA-256)** *(Chrome 158, `N=5`)* | `86,064` | `2,061.2` | `2,077.16` | `2,075.2` | `2,094.1` | `2,094.1` |
| **Chrome UI thật (`/documents/`)** | 17. Click **"Tra cứu hồ sơ"** với **Lender trái quyền (`HTTP 403` `"Không có quyền truy cập"`)** *(Chrome 158, `N=5`)* | *Chặn trước giải mã* | `10.5` | `20.28` | `24.9` | `27.8` | `27.8` |

**Phân tích hiệu năng & minh bạch môi trường IPFS**:
- **Chi phí bảo mật (`SHA-256` + `AES-256-GCM`) gần như bằng 0**: Tổng thời gian băm SHA-256 (`0.041 ms`) và mã hóa xác thực AES-256-GCM (`0.289 ms`) chỉ chiếm **`~1.0%`** tổng thời gian sinh và tải hợp đồng (`32.415 ms`). Khâu chiếm tỷ trọng lớn nhất khi gọi từ giao diện (`124.734 ms`) là truy vấn RPC on-chain của `Web3Service` (đọc trạng thái vị thế thế chấp, LTV, rủi ro và lãi suất theo thời gian thực trước khi dựng PDF).
- **Trải nghiệm tải hồ sơ trên giao diện (`FastAPI TestClient` vs. trình duyệt Google Chrome thật)**:
  - Ở mức API nội bộ (`TestClient` trong tiến trình), `GET /api/ipfs/documents/{cid}/retrieve` hoàn tất xác thực EIP-191, kiểm tra RBAC, giải mã AES-256-GCM và đối chiếu SHA-256 trong **`3.434 ms`**, còn từ chối ví trái quyền (`HTTP 403`) phản hồi trong **`2.357 ms`** mà không chạm vào khóa giải mã.
  - Ở phép đo thực tế trên trình duyệt **Google Chrome `158.0`** (`1440×900`, [`scripts/benchmark_h04_browser_ui.py`](../scripts/benchmark_h04_browser_ui.py) → [`h04_browser_ui_benchmark.json`](Hung/h04_browser_ui_benchmark.json)) kết nối trực tiếp Next.js `:3000` ↔ FastAPI Uvicorn `:8000` ↔ Hardhat `:8545`:
    - Truy xuất **Loan Agreement PDF (`86,064 bytes`)** xác thực EIP-191 chính chủ đạt **`2,077.16 ms` avg** (`SHA-256 khớp tại trình duyệt` qua `crypto.subtle.digest` và bấm tải PDF thành công); truy xuất **Audit Logs PUBLIC** đạt **`2,053.92 ms` avg**; trong khi từ chối **Lender trái quyền (`HTTP 403`)** hiển thị banner *"Không có quyền truy cập"* chỉ trong **`20.28 ms` avg**.
    - Khoảng `~2.0 giây` trên 2 ca tải `HTTP 200` khi Kubo daemon đang tắt đến từ thứ tự ưu tiên của chế độ `local_fallback` (`kubo_gateway :8080` → `kubo_rpc :5001` → `local_store`), trong đó TCP loopback trên Windows mất `~1s` cho mỗi cổng đóng trước khi đọc tức thì từ `local_store`. Khi bật daemon **IPFS Kubo `v0.43.2 --offline`** (như đã đo ở `Q07`), thời gian tải API giảm xuống còn **`9–29 ms`**.
  - Phép đo trên Chrome thật cũng đồng thời xác nhận trang chủ Live `/` tải `1.000 MyUSDT` từ Backend `:8000` với **`0` broken requests** và **`0` console errors**.
- **Đối chiếu môi trường IPFS Kubo daemon thật**: Trong phiên chạy benchmark offline này, daemon Kubo trên `127.0.0.1:5001` không được bật nên phép đo chuẩn hóa chạy trên `local_store` (cùng thuật toán `CIDv1 raw-leaves` và `AES-256-GCM`). Tầng ghim sống trên **IPFS Kubo `v0.43.2`** (`provider = "kubo"`, `enable_local_fallback = False`) đã được Quân kiểm chứng end-to-end với `4/4` recursive pin và 2 ảnh mở trực tiếp Gateway tại [`reports/Quan/q03_q04_ipfs_e2e_validation.md`](Quan/q03_q04_ipfs_e2e_validation.md), cùng tổng thời gian khôi phục sạch cả Hardhat + Kubo + deploy 7 hợp đồng + Live Pin Audit Logs đạt **`4.54 giây`** (mục tiêu `<= 30 giây`) tại [`reports/Quan/q06_deploy_and_sepolia_validation.md`](Quan/q06_deploy_and_sepolia_validation.md).

![Hình 2: Benchmark Độ trễ Pipeline IPFS Upload / Retrieve & RBAC](Hung/charts/h04_ipfs_latency_benchmark.png)

*Hình 2: Phân rã độ trễ trung bình (Avg) và phân vị 95% (P95) của pipeline tạo Loan Agreement PDF, SHA-256, mã hóa AES-256-GCM, Upload/Retrieve IPFS và đường gọi HTTP FastAPI (`200` Owner vs. `403` RBAC). Nguồn: Tự đo bằng [`scripts/benchmark_h04.py`](../scripts/benchmark_h04.py) với `time.perf_counter()`, `N = 10` vòng lặp.*

---

## 4. Chuyên đề Phân tích: Tài chính Toàn diện (Financial Inclusion) cho Người Unbanked

### 4.1. Bối cảnh vấn đề Unbanked và rào cản tín dụng truyền thống

Theo báo cáo **Global Findex Database 2021 của Ngân hàng Thế giới (World Bank)** [8], vẫn còn khoảng **1,4 tỷ người trưởng thành trên toàn cầu** (chiếm gần 24% dân số trưởng thành) chưa sở hữu tài khoản tại ngân hàng hoặc tổ chức tài chính chính thức (*unbanked*). Ngay cả với nhóm đã có tài khoản thanh toán cơ bản (*underbanked* — phổ biến ở các nền kinh tế đang phát triển bao gồm khu vực nông thôn và lao động tự do tại Việt Nam), khả năng tiếp cận tín dụng chính thức vẫn gặp 4 rào cản mang tính cấu trúc:

1. **Rào cản hồ sơ thu nhập & lịch sử tín dụng (CIC)**: Ngân hàng thương mại yêu cầu bảng lương sao kê, hợp đồng lao động chính thức và điểm tín dụng lịch sử tại CIC. Lao động tự do, tiểu thương hoặc nông dân có tài sản thật nhưng dòng tiền phi chính thức thường bị từ chối ngay từ vòng sàng lọc đầu tiên.
2. **Thời gian thẩm định kéo dài (5–14 ngày làm việc)**: Quy trình thẩm định thủ công nhiều cấp (thu thập giấy tờ, định giá tài sản, phê duyệt hội đồng tín dụng, công chứng, giải ngân) không đáp ứng được nhu cầu vốn lưu động khẩn cấp.
3. **Chi phí vận hành cố định cao khiến khoản vay nhỏ không sinh lời**: Chi phí nhân sự, chi nhánh và hồ sơ pháp lý giấy khiến các tổ chức truyền thống ít mặn mà với các khoản vay quy mô nhỏ, vô tình đẩy người cần vốn sang tín dụng đen lãi suất cắt cổ.
4. **Thiếu minh bạch về công thức lãi và điều kiện xử lý nợ**: Hợp đồng giấy dài hàng chục trang khó kiểm tra tính nhất quán giữa lãi suất danh nghĩa (APR), lãi suất thực tế (APY) và điều kiện thanh lý tài sản bảo đảm.

### 4.2. So sánh Vay Ngân hàng Truyền thống với Hệ thống DeFi Lending DApp

**Bảng 5: So sánh quy trình tiếp cận tín dụng giữa Ngân hàng truyền thống và DApp DeFi Lending (`IS355.R11`) (Nguồn: Tổng hợp đối chiếu từ tài liệu đặc tả [`docs/Hieu/smart_contract_spec.md`](../docs/Hieu/smart_contract_spec.md), benchmark thực nghiệm H04 và World Bank Global Findex 2021 [8])**

| Tiêu chí so sánh | Vay Ngân hàng Truyền thống | Hệ thống DeFi Lending DApp (`IS355.R11`) |
|---|---|---|
| **Điều kiện định danh & tài khoản** | Bắt buộc có tài khoản ngân hàng, CCCD, hộ khẩu/cư trú, sao kê lương | Chỉ cần ví tự quản không lưu ký (MetaMask) và tài sản thế chấp số hóa (`CollateralNFT` / ERC-20) |
| **Phụ thuộc lịch sử tín dụng (CIC)** | Bắt buộc tra cứu CIC; không có lịch sử tín dụng rất khó vay | **Không phụ thuộc CIC**; năng lực vay xác định hoàn toàn minh bạch bởi `LTV <= 70%` on-chain |
| **Thời gian thẩm định & giải ngân** | **5 – 14 ngày làm việc** (nộp hồ sơ, định giá, duyệt nhiều cấp) | **~12 – 15 giây trên Ethereum PoS** (1 block xác nhận; tạo PDF + đẩy IPFS chỉ mất `~0.125 giây` theo Bảng 4; local Hardhat `< 1 giây`) |
| **Giờ hoạt động & phạm vi địa lý** | Giờ hành chính, phụ thuộc mạng lưới chi nhánh | **24/7/365 toàn cầu**, không biên giới, không phân biệt vị trí địa lý |
| **Minh bạch lãi suất & quy tắc rủi ro** | Phụ thuộc biểu phí nội bộ, có thể thay đổi điều khoản phụ lục | Công thức APR/APY, `MAX_LTV = 70%`, `LIQUIDATION_THRESHOLD = 80%`, `HF_WAD` công khai và bất biến trong `LendingPool.sol` |
| **Hồ sơ hợp đồng vay** | Hợp đồng giấy dễ thất lạc hoặc sửa đổi không đối chiếu được | Tự động sinh **Loan Agreement PDF** gắn mã băm **SHA-256**, mã hóa **AES-256-GCM** và ghim **IPFS CID** liên kết trực tiếp với `txHash` on-chain |
| **Biên nhận thế chấp & quyền cho vay** | Giấy biên nhận thủ công; người gửi tiết kiệm khó sang nhượng sổ giữa kỳ | Phát hành **`CollateralReceiptNFT`** khi khóa tài sản và **`LendingPositionNFT`** cho phép chuyển nhượng quyền hưởng gốc + lãi chỉ với `57,902 gas` |
| **Xây dựng lịch sử tín dụng mới** | Dữ liệu tín dụng nằm khép kín trong ngân hàng/CIC | Tự động tổng hợp **`Credit Report JSON`** (thang `300–850`) từ event on-chain thật, lưu riêng tư trên IPFS theo quyền RBAC do người dùng sở hữu |
| **Chi phí giao dịch (với khoản vay nhỏ)** | Phí thẩm định, công chứng, bảo hiểm khoản vay cố định cao | Trên Ethereum L1 lúc cao điểm (`20 Gwei`) phí trọn vòng 4 bước là `~0.0275 ETH` (cao với vay vi mô); trên **Layer 2 (`0.05 Gwei`)** giảm xuống `~0.0000688 ETH` (gần như không đáng kể) |
| **Giới hạn đầu vào cốt lõi** | Có thể cấp **vay tín chấp** cho người có bảng lương ổn định dù chưa có tài sản | **Bắt buộc thế chấp vượt mức (`LTV <= 70%`)**: người hoàn toàn không có tài sản số hóa ban đầu chưa thể vay tín chấp thuần túy |

### 4.3. Cách kiến trúc DApp hỗ trợ Tài chính Toàn diện trong thực tiễn

Thay vì dừng ở mô hình vay–trả ẩn danh thuần túy, thiết kế 4 trụ cột của đồ án nhắm trực tiếp vào các điểm nghẽn thực tế của người *unbanked* / *underbanked*:

1. **Số hóa tài sản thành thế chấp minh bạch (`CollateralNFT` + `CollateralReceiptNFT`)**: Khi tài sản thực có giá trị (quyền sử dụng đất, phương tiện, hàng hóa lưu kho, công cụ sản xuất hoặc tài sản số) được token hóa qua tổ chức định giá được ủy quyền, người sở hữu có thể khóa ngay vào `LendingPool` để vay vốn lưu động mà không cần mở tài khoản ngân hàng hay chờ xét duyệt CIC.
2. **Bảo vệ quyền riêng tư và tính pháp lý bằng IPFS + AES-256-GCM + RBAC**: Một rào cản lớn khiến người dùng phổ thông e ngại Blockchain là dữ liệu tài chính cá nhân bị phơi bày công khai. Kiến trúc của nhóm giải quyết đồng thời hai mục tiêu: giữ nguyên tính minh bạch kiểm toán của `Audit Logs` (`PUBLIC`) và sổ cái `LendingPool` on-chain, nhưng mã hóa toàn bộ `Loan Agreement PDF` và `Credit Report JSON` bằng `AES-256-GCM` trước khi đẩy lên IPFS và chỉ giải mã khi Backend xác thực chữ ký ví EIP-191 đúng vai trò (`Borrower owner` hoặc `Admin`).
3. **Tạo lập danh tính tín dụng di động (*Portable On-Chain Credit History*)**: Mỗi lượt trả nợ đúng hạn (`LoanRepaid`) giúp người dùng unbanked tích lũy điểm tín dụng minh bạch (`300–850`) trong `Credit Report`, tạo nền tảng để mở rộng sang các hạn mức ưu đãi hơn trong tương lai.
4. **Thanh khoản linh hoạt cho người cung cấp vốn (`LendingPositionNFT`)**: Khả năng chuyển nhượng vị thế cho vay sang người khác giúp thu hút nguồn vốn nhàn rỗi từ cộng đồng (người cho vay nhỏ lẻ cũng có thể tham gia sinh lời mà không cần vốn tối thiểu lớn như quỹ đầu tư truyền thống).

### 4.4. Phân tích khách quan Rủi ro, Giới hạn & Định hướng khắc phục

> [!WARNING]
> **Nguyên tắc học thuật khách quan**: Hệ thống DeFi Lending thế chấp vượt mức (**không xóa bỏ mọi rào cản tài chính**). Cần nhìn nhận thẳng thắn cả lợi ích lẫn những giới hạn cấu trúc để tránh đánh giá quá mức vai trò của Blockchain.

1. **Giới hạn cốt lõi — Yêu cầu thế chấp vượt mức (*Over-collateralization*, `LTV <= 70%`)**:
   - Để bảo vệ an toàn thanh khoản cho người gửi tiền trong môi trường không có cưỡng chế pháp lý truyền thống, giao thức bắt buộc giá trị tài sản thế chấp lớn hơn khoản vay (muốn vay `500 MyUSDT` cần thế chấp tài sản tối thiểu `~715 MyUSDT`, trong demo chuẩn là `1,000 MyUSDT`).
   - Hệ quả: Mô hình phù hợp cho **nhóm có tài sản nhưng bị loại trừ khỏi ngân hàng** (*asset-rich, bank-excluded* — ví dụ hộ kinh doanh nhỏ, nông dân có tài sản số hóa, người làm nghề tự do nắm giữ tài sản số), nhưng **không thể trực tiếp cấp vay tín chấp 0 đồng thế chấp** cho người nghèo cùng cực chưa có tài sản ban đầu.
2. **Rủi ro biến động giá thị trường & nguy cơ bị thanh lý (`HF < 1.0`)**:
   - Như đã kiểm chứng thực tế ở `HI05`/`HI06`, khi giá tài sản thế chấp sụt giảm `-40%`, `Health Factor` tụt từ `1.60` xuống `0.96 < 1.0` và khoản vay có thể bị `Liquidator` thanh lý kèm thưởng `+5%`. Với người vay phổ thông chưa quen quản trị rủi ro ký quỹ, biến động mạnh có thể dẫn tới mất tài sản thế chấp.
3. **Rào cản hạ tầng số, chi phí Gas L1 và rủi ro tự quản khóa cá nhân (*Self-custody*)**:
   - Người dùng cần điện thoại thông minh, Internet ổn định và kiến thức bảo vệ `seed phrase` MetaMask (mất khóa đồng nghĩa mất vĩnh viễn quyền truy cập tài sản và biên nhận).
   - Như **Bảng 2** đã chứng minh định lượng, nếu triển khai trực tiếp trên Ethereum Layer 1 ở mức phí cao điểm `20 Gwei`, chi phí `~0.0275 ETH` cho một chu kỳ vay–trả sẽ làm triệt tiêu tính kinh tế của các khoản vay vi mô.
4. **Rủi ro kỹ thuật & pháp lý (Smart Contract, Oracle & RWA)**:
   - Lỗ hổng hợp đồng thông minh (nếu không được kiểm toán độc lập) có thể gây thất thoát Pool; `PriceOracle` dạng `onlyOwner` trong phạm vi đồ án tiềm ẩn rủi ro tập trung (*single point of failure*); và việc định giá/cưỡng chế tài sản thực (RWA) ngoài chuỗi vẫn cần khung pháp lý quốc gia bảo vệ.
5. **Định hướng mở rộng khắc phục**:
   - Triển khai trên mạng **Ethereum Layer 2** (Arbitrum, Optimism, Base) để giảm chi phí Gas xuống mức `~0.05 Gwei` (giảm ~400 lần so với `20 Gwei` L1, đưa phí trọn vòng về mức vài phần nghìn USD).
   - Thay thế mock Oracle bằng mạng **Decentralized Oracle** (như Chainlink Price Feeds) và ví đa chữ ký (Multisig) cho quyền quản trị.
   - Tận dụng lịch sử **`Credit Report` on-chain** kết hợp bảo lãnh cộng đồng (*social/group lending*) hoặc đối tác RWA được cấp phép để từng bước giảm tỷ lệ thế chấp cho người vay có uy tín cao.

---

## 5. Bảng Đối chiếu 5 Tiêu chí Rubric (29 Mục / 50 Điểm)

> [!IMPORTANT]
> Theo nguyên tắc nghiệm thu của bảng Rubric chính thức: **chỉ đánh dấu đã có minh chứng đối với các mục có bằng chứng thực tế kiểm chứng được trong repository**, **không tự quy đổi số mục thành điểm số**. Toàn bộ 23/23 công việc (`H01–H04`, `HI01–HI06`, `Q01–Q07`, `L01–L06`) đã hoàn tất; bảng dưới đây cập nhật đầy đủ bằng chứng từ `Q07` và `L06` (riêng mục #17 chờ xác nhận giới hạn trang/slide cụ thể với giảng viên và mục #23 chỉ áp dụng nếu nhóm sử dụng video dự phòng).

**Bảng 6: Đối chiếu hiện trạng minh chứng toàn dự án theo 5 Tiêu chí Rubric (29 mục kiểm / 50 điểm) (Nguồn: Đối chiếu trực tiếp toàn bộ reports `H01–H04`, `HI01–HI06`, `Q01–Q07`, `L01–L06` trong repository)**

| # | Mã TC | Yêu cầu cần nghiệm thu | Task liên quan | Phụ trách | Trạng thái hiện tại | Link minh chứng thực tế trong repository |
|---:|:---:|---|---|---|---|---|
| 1 | **TC1** | Có ít nhất 3 nghiệp vụ: `depositCollateral()`, `borrow()`, `repay()` | `HI02` | Hiếu | **Đã có minh chứng** | [`LendingPool.sol`](../contracts/LendingPool.sol), [`hi02_lending_pool_validation.md`](Hieu/hi02_lending_pool_validation.md), `119/119` Hardhat tests |
| 2 | **TC1** | Có ít nhất 2 ràng buộc: `LTV <= 70%` và rút vốn không vượt thanh khoản rỗi | `HI03, HI06` | Hiếu | **Đã có minh chứng** | [`hi03_constraints_validation.md`](Hieu/hi03_constraints_validation.md), [`test_lending_pool.py`](../tests/test_lending_pool.py) (`10/10 PASS`) |
| 3 | **TC1** | Triển khai và kiểm thử thành công trên testnet Sepolia (BẮT BUỘC) | `Q01, Q06, HI06, Q07` | Quân, Hiếu | **Đã có minh chứng** | [`deployments/sepolia.json`](../deployments/sepolia.json), [`sepolia_source_verification.json`](Quan/sepolia_source_verification.json) (`7/7` mã nguồn xác minh công khai trên Sourcify v2 & Blockscout Sepolia), [`q06_deploy_and_sepolia_validation.md`](Quan/q06_deploy_and_sepolia_validation.md), [`hi06_tests_and_demo_validation.md`](Hieu/hi06_tests_and_demo_validation.md), [`security_and_demo_checklist.md`](security_and_demo_checklist.md) Mục 4, **Bảng 3** (7/7 deploy + 4/4 smoke receipts live) & 7 ảnh [`sepolia_01..07*.png`](Quan/screenshots) |
| 4 | **TC1** | Minh họa và giải thích các hàm/luồng hợp đồng | `HI01, L06` | Hiếu, Lâm | **Đã có minh chứng** | [`docs/Hieu/smart_contract_spec.md`](../docs/Hieu/smart_contract_spec.md), [`l06_00_system_architecture.png`](Lam/screenshots/l06_00_system_architecture.png), Chương 2 [`final_report.docx`](final_report.docx) & Slide 4–8 [`final_presentation.pptx`](final_presentation.pptx) |
| 5 | **TC2** | Giao diện có `>= 3` chức năng on-chain (gửi tx, đọc dữ liệu, hiển thị trạng thái) | `Q02, L02, L03, L05, Q07, L06` | Quân, Lâm | **Đã có minh chứng** | [`q02_web3_service_validation.md`](Quan/q02_web3_service_validation.md), [`l05_frontend_validation.md`](Lam/l05_frontend_validation.md) (`89/89` FE tests + `9/9` API smoke), [`l06_e2e_and_rubric_validation.md`](Lam/l06_e2e_and_rubric_validation.md) (`17/17` Chrome UI tx) & ảnh [`q07_ui_01..09`](Quan/screenshots) |
| 6 | **TC2** | Demo tối đa 1 lỗi giao dịch | `HI06, Q07, L06` | Hiếu, Quân, Lâm | **Đã có minh chứng (`0` lỗi)** | [`security_and_demo_checklist.md`](security_and_demo_checklist.md) Mục 5 (`3 vòng = 78/78 tx`, `0 <= 1` lỗi, reset max `0.528s`) & [`l06_e2e_rehearsal_results.json`](Lam/l06_e2e_rehearsal_results.json) (`17/17 tx`, `0` lỗi) |
| 7 | **TC2** | Mã hóa thông tin nhạy cảm đầu vào/đầu ra (`AES-256-GCM`), không gửi private key lên server | `H03, Q05, Q07` | Hùng, Quân | **Đã có minh chứng** | [`h03_ipfs_validation.md`](Hung/h03_ipfs_validation.md), [`q05_api_rbac_validation.md`](Quan/q05_api_rbac_validation.md), [`security_and_demo_checklist.md`](security_and_demo_checklist.md) Mục 2, [`test_h03_ipfs.py`](../tests/test_h03_ipfs.py) & [`test_q07_security_and_exceptions.py`](../tests/test_q07_security_and_exceptions.py) |
| 8 | **TC2** | Lending Dashboard (APY, tiền gửi, lãi) & Borrowing Console (HF, gas/lãi dự tính) | `L02, L03, L05, Q07, L06` | Lâm, Quân | **Đã có minh chứng** | [`l06_01_step1_lender_deposit_1000.png`](Lam/screenshots/l06_01_step1_lender_deposit_1000.png), [`l06_02_gas_usd_review_modal.png`](Lam/screenshots/l06_02_gas_usd_review_modal.png), [`l06_03_step2_borrower_borrow_500.png`](Lam/screenshots/l06_03_step2_borrower_borrow_500.png) |
| 9 | **TC3** | Lưu 3 nhóm dữ liệu: Loan Agreement PDF, Credit Report JSON, Audit Logs JSON | `H03, Q03, Q04, Q07` | Hùng, Quân | **Đã có minh chứng** | [`h03_ipfs_validation.md`](Hung/h03_ipfs_validation.md), [`q03_q04_ipfs_e2e_validation.md`](Quan/q03_q04_ipfs_e2e_validation.md) (`4/4` pin sống Kubo `v0.43.2`), [`security_and_demo_checklist.md`](security_and_demo_checklist.md) Mục 3 (Kubo `--offline` fallback) |
| 10 | **TC3** | Có Upload và Retrieve qua CID (khớp mã băm SHA-256) | `H03, Q03, L04, Q07, L06` | Hùng, Quân, Lâm | **Đã có minh chứng** | [`q03_q04_ipfs_e2e_validation.md`](Quan/q03_q04_ipfs_e2e_validation.md), [`l06_04_ipfs_pdf_owner_200.png`](Lam/screenshots/l06_04_ipfs_pdf_owner_200.png), [`h04_browser_ui_benchmark.json`](Hung/h04_browser_ui_benchmark.json), **Bảng 4** & **Hình 2** |
| 11 | **TC3** | Có phân quyền truy cập theo RBAC / quyền sở hữu tài nguyên (`401`/`403`) | `H03, Q05, L04, Q07, L06` | Hùng, Quân, Lâm | **Đã có minh chứng** | [`q05_api_rbac_validation.md`](Quan/q05_api_rbac_validation.md) (`20/20` HTTP), [`security_and_demo_checklist.md`](security_and_demo_checklist.md) Mục 2.2, [`l06_04_ipfs_pdf_owner_200.png`](Lam/screenshots/l06_04_ipfs_pdf_owner_200.png) & [`l06_05_ipfs_pdf_unauthorized_403.png`](Lam/screenshots/l06_05_ipfs_pdf_unauthorized_403.png) |
| 12 | **TC3** | Demo truy xuất thành công tài liệu được phép (tải PDF qua CID & kiểm tra SHA-256) | `Q03, L04, Q07, L06` | Quân, Lâm | **Đã có minh chứng** | [`l06_04_ipfs_pdf_owner_200.png`](Lam/screenshots/l06_04_ipfs_pdf_owner_200.png) (`HTTP 200`, Web Crypto *SHA-256 khớp tại trình duyệt*), [`h04_browser_ui_benchmark.json`](Hung/h04_browser_ui_benchmark.json) |
| 13 | **TC4** | Triển khai thành công ít nhất 1 ERC-20 hoặc NFT (Nhóm triển khai cả ERC-20 + 3 NFT) | `H01, H02, Q06` | Hùng, Quân | **Đã có minh chứng** | [`h01_myusdt_validation.md`](Hung/h01_myusdt_validation.md), [`h02_token_validation.md`](Hung/h02_token_validation.md), [`deployments/sepolia.json`](../deployments/sepolia.json) |
| 14 | **TC4** | Nghiệp vụ 1: Mint `DebtToken` khi vay, burn khi trả/thanh lý | `H02, HI02, HI06, L06` | Hùng, Hiếu | **Đã có minh chứng** | [`h02_token_validation.md`](Hung/h02_token_validation.md), [`l06_03_step2_borrower_borrow_500.png`](Lam/screenshots/l06_03_step2_borrower_borrow_500.png), [`l06_07_step3_after_60d_repay_unlocked.png`](Lam/screenshots/l06_07_step3_after_60d_repay_unlocked.png), [`sepolia_06_tx_borrow.png`](Quan/screenshots/sepolia_06_tx_borrow.png) |
| 15 | **TC4** | Nghiệp vụ 2: Transfer `LendingPositionNFT`, quyền rút đổi chủ từ A sang B | `H02, HI03, L02, L06` | Hùng, Hiếu, Lâm | **Đã có minh chứng** | [`h02_token_validation.md`](Hung/h02_token_validation.md), [`l06_09_ext_nft_transfer_owner_b.png`](Lam/screenshots/l06_09_ext_nft_transfer_owner_b.png), **Bảng 2** (`transferPositionNFT = 57,902 gas`) |
| 16 | **TC5** | Không có lỗi chính tả (báo cáo cuối & slide) | `L06` | Lâm *(cả nhóm soát)* | **Đã có minh chứng** | Đã rà soát sạch chính tả tiếng Việt trên [`final_report.docx`](final_report.docx), [`final_presentation.pptx`](final_presentation.pptx) & [`docs/demo_script.md`](../docs/demo_script.md) |
| 17 | **TC5** | Đáp ứng quy định số trang và số slide | `L06` | Lâm | **Cần xác nhận GV** | Cấu trúc 6 chương Word + `18` slides PowerPoint; đối chiếu lại giới hạn cụ thể của giảng viên lớp IS355.R11 trước khi nộp |
| 18 | **TC5** | Có caption cho hình ảnh và bảng biểu | `H04, L06` | Hùng, Lâm | **Đã có minh chứng** | `100%` Bảng (`Bảng 0a–12`) & Hình (`Hình 1–14b`) trong [`final_report.docx`](final_report.docx) và toàn bộ `18` slides có đánh số + caption |
| 19 | **TC5** | Có bảng chữ viết tắt | `H04, L06` | Lâm, Hùng | **Đã có minh chứng** | **Bảng 1** (`20` thuật ngữ) trong [`final_report.docx`](final_report.docx) và Slide 2 [`final_presentation.pptx`](final_presentation.pptx) |
| 20 | **TC5** | Có tài liệu tham khảo | `H04, L06` | Hùng, Lâm | **Đã có minh chứng** | `10` nguồn chuẩn công nghiệp & học thuật trong **Phần 6**, cuối [`final_report.docx`](final_report.docx) & Slide 18 |
| 21 | **TC5** | Font: slide `> 18 pt`, Word `> 14 pt` | `L06` | Lâm | **Đã có minh chứng** | Kiểm chứng tự động trong [`tests/test_l06_deliverables.py`](../tests/test_l06_deliverables.py): Word `min = 14.5 pt` (`793` runs), Slide `min = 19.0 pt` (`281` runs) |
| 22 | **TC5** | Nền và chữ có độ tương phản rõ | `H04, L06` | Lâm, Hùng | **Đã có minh chứng** | Nền trắng/sáng `#FFFFFF`/`#F8FAFC`, chữ `#0F172A`/`#122B50`, tiêu đề Navy chữ trắng `#FFFFFF` xuyên suốt báo cáo, slide & biểu đồ |
| 23 | **TC5** | Nếu sử dụng video demo: video có caption | `L06` | Lâm | **Không áp dụng (Demo trực tiếp)** | Nhóm demo trực tiếp trên máy; nếu quay video dự phòng bắt buộc gắn caption tiếng Việt theo Mục 5 [`docs/demo_script.md`](../docs/demo_script.md) |
| 24 | **Đề tài** | Luồng DeFi: Gửi `1000` → thế chấp → vay `500` → trả gốc+lãi → rút gốc+lãi | `HI06, L06` | Hiếu, Lâm | **Đã có minh chứng** | [`scripts/run_demo_scenario.py`](../scripts/run_demo_scenario.py), [`scripts/run_l06_e2e_browser.py`](../scripts/run_l06_e2e_browser.py), ảnh [`l06_01..08`](Lam/screenshots) |
| 25 | **Đề tài** | Công thức/vận hành: `HF < 1.0`, giảm giá Oracle local, `liquidate()` cần tx ký | `HI01, HI05, L03, L06` | Hiếu, Lâm | **Đã có minh chứng** | [`hi05_oracle_liquidation_validation.md`](Hieu/hi05_oracle_liquidation_validation.md), ảnh [`l06_10_ext_hf_warning_yellow.png`](Lam/screenshots/l06_10_ext_hf_warning_yellow.png), [`l06_11_ext_hf_danger_liquidate.png`](Lam/screenshots/l06_11_ext_hf_danger_liquidate.png), [`l06_12_ext_liquidated_confirmed.png`](Lam/screenshots/l06_12_ext_liquidated_confirmed.png) |
| 26 | **Đề tài** | Tokenization: Mint `CollateralReceiptNFT` khi khóa, settle/burn khi tất toán | `H02, HI02, L06` | Hùng, Hiếu | **Đã có minh chứng** | [`h02_token_validation.md`](Hung/h02_token_validation.md), [`l06_03_step2_borrower_borrow_500.png`](Lam/screenshots/l06_03_step2_borrower_borrow_500.png) (`Receipt #1`) → [`l06_07_step3_after_60d_repay_unlocked.png`](Lam/screenshots/l06_07_step3_after_60d_repay_unlocked.png) |
| 27 | **Đề tài** | Bảo mật Web3: Web3.py build unsigned tx, MetaMask ký trên client | `Q02, L05, Q07, L06` | Quân, Lâm | **Đã có minh chứng** | [`q07_ui_01_metamask_eip191_sign.jpg`](Quan/screenshots/q07_ui_01_metamask_eip191_sign.jpg), [`q07_ui_08_metamask_approve_gas_popup.png`](Quan/screenshots/q07_ui_08_metamask_approve_gas_popup.png), [`q07_ui_09_metamask_reject_ui_toast.png`](Quan/screenshots/q07_ui_09_metamask_reject_ui_toast.png), [`l06_02_gas_usd_review_modal.png`](Lam/screenshots/l06_02_gas_usd_review_modal.png) |
| 28 | **Đề tài** | Lãi suất: APR/APY chính xác, tính theo timestamp/kỳ không hồi tố, Audit Logs gắn nhãn mô phỏng | `HI01, HI04, Q04, L06` | Hiếu, Quân | **Đã có minh chứng** | [`hi04_timestamp_interest_validation.md`](Hieu/hi04_timestamp_interest_validation.md), [`q03_q04_ipfs_e2e_validation.md`](Quan/q03_q04_ipfs_e2e_validation.md), [`l06_06_analytics_demo_toolbar.png`](Lam/screenshots/l06_06_analytics_demo_toolbar.png) |
| 29 | **Đề tài** | Tài chính toàn diện: Phân tích Unbanked (lợi ích, rủi ro, giới hạn cần tài sản thế chấp) | `H04, L06` | Hùng, Lâm | **Đã có minh chứng** | **Phần 4** báo cáo này, Mục 5.3 [`final_report.docx`](final_report.docx) & Slide 16 [`final_presentation.pptx`](final_presentation.pptx) |

---

## 6. Tài liệu Tham khảo (Đóng góp cho Tiêu chí 5)

1. **[1] OpenZeppelin Contracts v5.0 Documentation** — *ERC-20, ERC-721, Ownable, ReentrancyGuard & Math.mulDiv Smart Contract Libraries*. Truy cập tại: https://docs.openzeppelin.com/contracts/5.x/
2. **[2] Solidity Language Documentation (v0.8.24)** — *Checked Arithmetic, Custom Errors, EVM Targets & Gas Optimization*. Truy cập tại: https://docs.soliditylang.org/en/v0.8.24/
3. **[3] Ethereum Improvement Proposals (EIPs)** — *EIP-20 (Token Standard), EIP-721 (Non-Fungible Token Standard), EIP-1559 (Fee Market Change) & EIP-191 (Signed Data Standard)*. Truy cập tại: https://eips.ethereum.org/
4. **[4] Hardhat & Hardhat Gas Reporter Documentation** — *Local Ethereum Network, EVM Time Manipulation & Method/Deployment Gas Profiling*. Truy cập tại: https://hardhat.org/docs
5. **[5] Web3.py Official Documentation** — *Contract Interaction, Gas Estimation (`eth_estimateGas`), Transaction Receipts & Non-Custodial Unsigned Transactions*. Truy cập tại: https://web3py.readthedocs.io/
6. **[6] IPFS Documentation & CIDv1 Specification (Protocol Labs)** — *Content Addressing, Kubo RPC API, Pinning & Content Identifiers*. Truy cập tại: https://docs.ipfs.tech/
7. **[7] NIST Special Publication 800-38D (Dworkin, M., 2007)** — *Recommendation for Block Cipher Modes of Operation: Galois/Counter Mode (GCM) and GMAC*, National Institute of Standards and Technology. Truy cập tại: https://csrc.nist.gov/publications/detail/sp/800-38d/final
8. **[8] Demirgüç-Kunt, A., Klapper, L., Singer, D., & Ansar, S. (2022)** — *The Global Findex Database 2021: Financial Inclusion, Digital Payments, and Resilience in the Age of COVID-19*, World Bank Group, Washington, DC. Truy cập tại: https://www.worldbank.org/en/publication/globalfindex
9. **[9] Schär, F. (2021)** — *"Decentralized Finance: On Blockchain- and Smart Contract-Based Financial Markets"*, *Federal Reserve Bank of St. Louis Review*, Vol. 103, No. 2, pp. 153–174. Truy cập tại: https://doi.org/10.20955/r.103.153-74
10. **[10] Aave Protocol V3 Technical Paper (2022)** — *Liquidity Pool Interest Rate Models, Loan-to-Value, Health Factor & Liquidation Mechanics*. Truy cập tại: https://github.com/aave/aave-v3-core/blob/master/techpaper/Aave_V3_Technical_Paper.pdf
