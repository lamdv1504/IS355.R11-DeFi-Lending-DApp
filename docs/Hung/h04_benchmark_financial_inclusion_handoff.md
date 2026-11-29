# H04 – Bàn giao Benchmark Phí Gas, Hiệu năng IPFS & Chuyên đề Tài chính Toàn diện (Hùng, Giai đoạn 5)

## 1. Mục tiêu & Tệp Bàn giao cho Quân (`Q07`) và Lâm (`L06`)

`H04` hoàn thiện toàn bộ số liệu benchmark thực nghiệm của hệ thống (phí Gas Smart Contract trên Local & Sepolia, tốc độ pipeline IPFS/RBAC) cùng chuyên đề **Tài chính toàn diện (Financial Inclusion – Unbanked)**, bảng chữ viết tắt, chú thích bảng/hình và danh mục tài liệu tham khảo phục vụ trực tiếp cho **Tiêu chí 5 (10 điểm)** ở `L06` và kiểm thử vận hành ở `Q07`:

- **Báo cáo tổng hợp chính (đúng đường dẫn kế hoạch)**: [`reports/financial_inclusion_and_benchmark.md`](../../reports/financial_inclusion_and_benchmark.md)
- **Script đo benchmark tự động**: [`scripts/benchmark_h04.py`](../../scripts/benchmark_h04.py)
- **Dữ liệu đo thô chuẩn hóa (JSON)**: [`reports/Hung/h04_benchmark_results.json`](../../reports/Hung/h04_benchmark_results.json)
- **Bộ kiểm thử tự động H04**: [`tests/test_h04_benchmark.py`](../../tests/test_h04_benchmark.py)
- **Biểu đồ độ tương phản cao (sẵn sàng chèn vào Word & Slide)**:
  - **Hình 1 (Gas Benchmark)**: [`reports/Hung/charts/h04_gas_benchmark.png`](../../reports/Hung/charts/h04_gas_benchmark.png)
  - **Hình 2 (IPFS Latency & RBAC)**: [`reports/Hung/charts/h04_ipfs_latency_benchmark.png`](../../reports/Hung/charts/h04_ipfs_latency_benchmark.png)

---

## 2. Tóm tắt Kết quả Đo đạc Cốt lõi (100% từ `txReceipt` & `time.perf_counter()`)

1. **Gas Smart Contract (Local Hardhat `31337`, `solc 0.8.24`, `paris`, `optimizer 200`)**:
   - Đủ cả **7 hàm nghiệp vụ bắt buộc**: `depositLender` (`281,751`), `depositCollateral` (`412,239` NFT / `410,365` ERC-20), `borrow` (`344,868`), `repay` (`220,532`), `withdrawLender` (`116,237`), `transferPositionNFT` (`57,902`), `liquidate` (`229,329` NFT / `210,700` ERC-20).
   - Tổng gas cho 5 giao dịch cốt lõi trong kịch bản 4 bước: **`1,375,627 gas`** (`~0.00138 ETH` @ `1 Gwei`; chỉ `~0.0000688 ETH` @ `0.05 Gwei` trên Layer 2).
   - Tổng gas triển khai cả 7 hợp đồng MVP: **`9,560,809 gas`**.
2. **Gas Thực tế trên Ethereum Sepolia (`Chain ID = 11155111`, read-only tại block `12235152`)**:
   - Xác minh sống `7/7` deploy receipts và `4/4` smoke-test receipts (`depositLender = 1,109,031 gas`, `depositCollateral = 1,668,587 gas`, `borrow = 1,049,647 gas`, `repay = 432,537 gas`; `effectiveGasPrice = 15–20 wei`).
3. **Hiệu năng IPFS Upload / Retrieve (`time.perf_counter()`, `N = 10` vòng lặp)**:
   - Tạo PDF ReportLab (`87,279 bytes`): **`16.595 ms`**; SHA-256: **`0.041 ms`**; Mã hóa AES-256-GCM: **`0.289 ms`**; Trọn chu trình PDF → Hash → AES-GCM → IPFS CID: **`32.415 ms`**.
   - Đường gọi HTTP FastAPI giao diện (`L04`/`L05`): `POST /api/ipfs/create-agreement` **`124.734 ms`**; `GET /retrieve` Owner PDF `HTTP 200` **`3.434 ms`**; Lender trái quyền `HTTP 403` **`2.357 ms`**.
4. **Chuyên đề Tài chính toàn diện & Đóng góp Tiêu chí 5 (`L06`)**:
   - Phân tích khách quan lợi ích, rủi ro và **giới hạn bắt buộc thế chấp vượt mức (`LTV <= 70%`)** (không khẳng định DeFi xóa bỏ mọi rào cản).
   - Đã chuẩn bị sẵn **Bảng 0 (Chữ viết tắt)**, **Bảng 1–6 (có caption, đơn vị, nguồn)**, **Hình 1–2 (PNG độ phân giải 1280×760, độ tương phản cao)** và **10 tài liệu tham khảo chuẩn học thuật** để Lâm đưa trực tiếp vào `final_report.docx` và slide thuyết trình.

---

## 3. Lệnh Tái lập Benchmark & Kiểm thử

```powershell
# 1. Chạy Hardhat Gas Reporter trên toàn bộ 119 bài test Solidity
$env:REPORT_GAS='true'; npm test

# 2. Chạy bộ kiểm thử tự động H04 (Pytest + Web3.py trên Hardhat node cô lập)
.\.venv\Scripts\python.exe -m pytest tests/test_h04_benchmark.py -v

# 3. Chạy lại toàn bộ benchmark Gas + Sepolia live receipts + IPFS latency + vẽ biểu đồ PNG
# (Terminal 1: npm run node)
.\.venv\Scripts\python.exe scripts/benchmark_h04.py `
  --rpc-url http://127.0.0.1:8545 `
  --iterations 10 `
  --verify-sepolia-rpc `
  --output-json reports/Hung/h04_benchmark_results.json `
  --charts-dir reports/Hung/charts
```
