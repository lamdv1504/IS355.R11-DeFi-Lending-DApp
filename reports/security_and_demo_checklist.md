# Q07 — Báo cáo Kiểm thử Bảo mật, Xử lý Ngoại lệ, IPFS Offline Fallback & Diễn tập Demo

- **Công việc:** `Q07` — Quân (Giai đoạn 5 — Bảo mật giao dịch, xử lý ngoại lệ & vận hành Demo)
- **Nhánh thực hiện:** `feature/q07-security-and-demo` (tách từ `main` commit `0b0399c`)
- **Bộ kiểm thử tự động Q07:** [`tests/test_q07_security_and_exceptions.py`](../tests/test_q07_security_and_exceptions.py)
- **Script diễn tập & kiểm chứng live:** [`scripts/run_q07_verification.py`](../scripts/run_q07_verification.py)
- **Dữ liệu kết quả kiểm chứng (JSON):** [`reports/Quan/q07_verification_results.json`](Quan/q07_verification_results.json)
- **Bàn giao liên kết:** Phối hợp cùng Lâm (`L06`), Hiếu (`HI06`) và Hùng (`H04`) để ghép vào báo cáo & thuyết trình cuối kỳ (Tiêu chí 1, 2, 3, 4 Rubric).

> [!IMPORTANT]
> Toàn bộ số liệu dưới đây phản ánh chính xác kết quả chạy thật trên nhánh `feature/q07-security-and-demo`: node Hardhat cục bộ (`Chain ID = 31337`), daemon **IPFS Kubo `v0.43.2` chế độ `--offline`**, FastAPI `backend/main.py` thật, Frontend Next.js build + serve live, và truy vấn chỉ đọc trên Ethereum Sepolia (`Chain ID = 11155111`, block `12235520`). Các thao tác phụ thuộc **tiện ích mở rộng MetaMask thật trên trình duyệt Chrome** được tách bạch rõ ràng ở **Mục 6** để không đánh đồng test tự động với thao tác popup extension thủ công.

---

## 1. Kết quả Kiểm thử Chặn lỗi Giao dịch & Xử lý Ngoại lệ (`TC1`, `TC2`, `TC4`)

Tất cả tình huống lỗi đều được kiểm chứng qua luồng thật: `FastAPI TestClient` → `Web3Service` → `Hardhat EVM 31337` → bộ giải mã `HI03` (`backend/config/errors.py`), đảm bảo backend **không crash** và trả mã HTTP + thông báo tiếng Việt tường minh.

| STT | Tình huống lỗi / ngoại lệ | Kỳ vọng kỹ thuật | Kết quả thực tế đo được | Trạng thái |
|---:|---|---|---|:---:|
| 1 | Người vay cố tình vay **75% LTV** (`750` trên `CollateralNFT` `1,000 MyUSDT`, vượt trần `70%`) | Chặn trước khi ký, báo rõ giới hạn `70% LTV` | Lớp 1 (`POST /api/ipfs/create-agreement`) trả `400`; lớp 2 (`POST /api/transactions/prepare`) mô phỏng EVM revert `ExceedsMaxLTV` → HTTP `400`, `message_vi` nêu rõ tối đa `700` vs yêu cầu `750 MyUSDT`. | **PASS** |
| 2 | Lender rút **800 MyUSDT** khi Pool đang cho vay chỉ còn **500 MyUSDT** rỗi (`1000 - 500`) | Chặn theo ràng buộc thanh khoản rỗi `balanceOf(Pool)` | `POST /api/transactions/prepare` mô phỏng EVM revert `InsufficientPoolLiquidity` → HTTP `409`, nêu rõ khả dụng `500` vs yêu cầu `800 MyUSDT`. | **PASS** |
| 3 | Borrower trả nợ **500 MyUSDT** nhưng số dư ví chỉ còn **200 MyUSDT** | Chưa approve thì nhắc cấp quyền; đã approve thì báo thiếu số dư | Chưa approve: trả `approval_required = true`, `estimation_status = PENDING_APPROVAL` (HTTP `200`, không crash). Đã approve: revert `ERC20InsufficientBalance` → HTTP `400`, báo rõ có `200` / cần `500 MyUSDT`. | **PASS** |
| 4 | Liquidator gọi `liquidate()` khi **`HF >= 1.0`** (`HF = 1.60` và biên `HF >= 1.0000` tại `6251 BPS`) | Từ chối thanh lý khi khoản vay chưa vi phạm `HF < 1e18` | Cả 2 mốc đều bị chặn tại `estimate_gas` với `HealthFactorSafe` → HTTP `400` (`"Khoản vay vẫn an toàn... chưa đủ điều kiện thanh lý"`). | **PASS** |
| 5 | Chuyển nhượng `LendingPositionNFT` (`A → B`) & chặn chủ cũ / người lạ | Non-owner không được chuyển hoặc rút vị thế đã chuyển | Non-owner chuẩn bị `TRANSFER_LENDING_POSITION_NFT` bị chặn; sau chuyển thật `A → B` (`ownerOf(1) == B`), Lender A rút bị chặn `403 NotPositionOwner`, Lender B rút `200 OK`. | **PASS** |
| 6 | Người dùng bấm **Reject** trên MetaMask / tx bị **Out-of-Gas (`50,000 gas`, `status = 0`)** / gửi sai `txHash` | Không ghi nhận thành công, giữ nợ `= 0`, không bind `CID ↔ txHash` | Reject (hash chưa mine) → `/confirm` trả `404`; Out-of-Gas (`status = 0`) → `400`; dùng nhầm tx `faucet` cho intent `BORROW` → `400`. `DebtToken = 0` và bảng binding vẫn trống. | **PASS** |
| 7 | Người lạ gọi `MOCK_ORACLE_MULTIPLIER` hoặc `PriceOracle.setPriceMultiplierBps()` | Chỉ `ADMIN` (local) & owner on-chain được chỉnh giá | API trả HTTP `403` cho non-admin; hợp đồng từ chối ví không phải owner. | **PASS** |

---

## 2. Ma trận Bảo mật Xác thực EIP-191, RBAC & Mã hóa `AES-256-GCM` (`TC2`, `TC3`)

### 2.1. Kiểm thử cơ chế xác thực ví & nguyên tắc Non-Custodial

- **Chống lạm dụng challenge/token (`test_q07_auth_blocks_expired_replayed_forged_and_tampered_credentials`):**
  - Tên miền lạ (`evil.example`) hoặc `chain_id` không hỗ trợ (`999999`) tại `POST /api/auth/nonce` → bị từ chối **HTTP `400`**.
  - Chữ ký EIP-191 ký bằng ví khác (`Borrower B` ký cho challenge của `Borrower A`) hoặc ký nội dung bị sửa → bị từ chối **HTTP `401`**.
  - Dùng lại nonce đã xác thực (nonce replay) hoặc nonce đã hết TTL (`+180s > 120s`) → **HTTP `401`**.
  - Sửa đổi Bearer token hoặc gọi endpoint yêu cầu xác thực khi không gửi header `Authorization` → **HTTP `401`**.
- **Không lưu / không nhận khóa ví người dùng:**
  - `GET /health` xác nhận `"custodial_wallet_keys_stored": false`.
  - Toàn bộ schema `/openapi.json` đã được kiểm tra tự động: **0 trường** `private_key`, `seed_phrase`, hay `mnemonic`.
  - Giao dịch của người dùng được Backend trả ở dạng `unsignedTransaction` (`signing: "client_wallet"`) kèm `gas_quote` để ví MetaMask tự ký trên trình duyệt.

### 2.2. Ma trận phân quyền RBAC trên API & IPFS Gateway (Pass/Fail)

| Tài nguyên / Endpoint | Phân loại | Guest (chưa auth) | Borrower A (Chủ hồ sơ) | Borrower B (Ví khác) | Lender A | Admin (Deployer) | Trạng thái |
|---|---|---|---|---|---|---|---|
| `POST /api/ipfs/create-agreement` | `PRIVATE` | `401` | **`200`** | `200` (chỉ tạo cho chính B) | `200` (cho chính mình) | `200` | **PASS** |
| `POST /api/ipfs/credit-report/{Borrower A}` | `PRIVATE` | `401` | **`200`** | `403` | `403` | **`200`** | **PASS** |
| `POST /api/ipfs/audit-logs` | Admin only | `401` | `403` | `403` | `403` | **`200`** | **PASS** |
| `POST /api/demo/time` (Local `31337`) | Admin local | `401` | `403` | `403` | `403` | **`200`** | **PASS** |
| `POST /api/transactions/prepare` (mạo danh ví khác) | Chính chủ | `401` | — | `403` (gửi `wallet=A`) | `403` (gửi `wallet=A`) | — | **PASS** |
| `GET /api/ipfs/documents` (danh mục) | Lọc theo quyền | Chỉ thấy `PUBLIC` | Thấy `PUBLIC` + của A | Không thấy CID của A | Không thấy CID của A | Thấy tất cả | **PASS** |
| `GET /api/ipfs/documents/{cid_pdf}/retrieve` | `PRIVATE` | `401` | **`200`** (`%PDF-`, SHA khớp) | `403` | `403` | **`200`** | **PASS** |
| `GET /api/ipfs/documents/{cid_credit}/retrieve` | `PRIVATE` | `401` | **`200`** (JSON đúng ví A) | `403` | `403` | **`200`** | **PASS** |
| `GET /api/ipfs/documents/{cid_audit}/retrieve` | `PUBLIC` | **`200`** (`contains_pii=false`) | **`200`** | **`200`** | **`200`** | **`200`** | **PASS** |

### 2.3. Kiểm chứng bảo mật khi truy cập trực tiếp CID trên Gateway (`AES-256-GCM`)

- Truy xuất trực tiếp CID của `Loan Agreement PDF` và `Credit Report JSON` từ IPFS bỏ qua Backend API trả về **chỉ phong bì JSON mã hóa `AES-256-GCM` (`HKDF-SHA256`)** — **không chứa `%PDF-`**, **không chứa `credit_score`**, **không chứa `aes_key` / `key` / khóa giải mã**.
- Thử giải mã phong bì của `Borrower A` bằng khóa AES khác (`attacker-key`) hoặc thay `expected_owner_wallet = Borrower B` (kiểm tra AAD) đều bị chặn bởi `DecryptionError`.
- Minh chứng chụp thực tế trên Kubo HTTP Gateway đã lưu sẵn trong:
  - [`reports/Quan/screenshots/ipfs_01_audit_logs_gateway.png`](Quan/screenshots/ipfs_01_audit_logs_gateway.png)
  - [`reports/Quan/screenshots/ipfs_02_private_ciphertext_gateway.png`](Quan/screenshots/ipfs_02_private_ciphertext_gateway.png)

---

## 3. Kiểm thử Thực tế Cơ chế Dự phòng IPFS Offline & Tối ưu Độ trễ (`TC3`)

Được kiểm chứng bằng cả **bài test mô phỏng cô lập** (`test_q07_ipfs_pinata_outage_falls_back_to_kubo_and_offline_pinned_store`) và **daemon IPFS Kubo `v0.43.2` chạy thật với cờ `--offline`** (`scripts/run_q07_verification.py`):

| Tình huống kiểm thử | Cấu hình & Điều kiện | Kết quả thực tế (`reports/Quan/q07_verification_results.json`) |
|---|---|---|
| **Mất kết nối Pinata / Internet (`--offline`) → Kubo Local Node** | Ép `provider="pinata"`, trỏ URL Pinata về cổng chết `127.0.0.1:1`; bật `ipfs daemon --offline` (API `5001`, Gateway `8088`). | Upload cả 3 loại hồ sơ (`loan_agreement_pdf`, `credit_report_json`, `audit_logs_json`) tự chuyển thành công sang **`kubo`**. Truy xuất trực tiếp `http://127.0.0.1:8088/ipfs/<cid>` đạt **`HTTP 200`**, khớp SHA-256 & CIDv1 (`tier1_pinata_outage_to_kubo_fallback_passed = true`). |
| **Mất cả Pinata lẫn Kubo → Tier-2 `local_store`** | Tắt kết nối cả Pinata (`:1`) và Kubo (`:1`) khi truy xuất lại 3 CID đã được mirror cục bộ. | Cả 3/3 CID đã pin/mirror cục bộ đều giải mã & kiểm khớp SHA-256 từ **`local_store`** (`tier2_kubo_down_to_local_store_fallback_passed = true`). |
| **Truy xuất CID chưa từng pin/cache khi Offline** *(giới hạn trung thực)* | Gửi truy vấn tới 1 CID hợp lệ nhưng chưa từng upload/pin cục bộ khi Kubo `--offline` hoặc `local_store`. | Hệ thống ném **`IPFSNotFoundError`** rõ ràng thay vì trả kết quả giả (`offline_kubo_unpinned_cid_rejected_honestly = true`, `tier2_unpinned_cid_rejected_honestly = true`). **Không khẳng định "100% IPFS hoạt động khi offline"; hệ thống chỉ đảm bảo truy xuất ngoại tuyến đối với nội dung đã pin/cached cục bộ.** |
| **Tối ưu tốc độ fallback trong `src/ipfs/ipfs_client.py`** | Phát hiện khi chạy live: trong mode `local_fallback`, `_provider_retrieve_order()` trước đây gọi `pinata_gateway` trước `local_store`, gây chờ `~15.29s – 15.55s` cho các CID lưu cục bộ. | Sau khi đưa `local_store` lên trước `pinata_gateway` trong riêng nhánh `local_fallback` (được kiểm soát bằng test hồi quy), thời gian truy xuất 8/8 tài liệu qua `GET /api/ipfs/documents/{cid}/retrieve` giảm xuống **`0.009s – 0.029s`** (`HTTP 200`). |

---

## 4. Kiểm tra Bảo vệ Môi trường Ethereum Sepolia (`Chain ID = 11155111`) (`TC1`, `TC4`)

1. **Chặn hoàn toàn thao tác mô phỏng Local trên Sepolia:**
   - Phiên `Admin` đăng nhập với `chain_id = 11155111` gọi `POST /api/demo/time` → bị từ chối **HTTP `403`** (`"Demo time travel is local-network only"`).
   - Phiên `Admin` đăng nhập Sepolia gọi `POST /api/transactions/prepare` với `action = "MOCK_ORACLE_MULTIPLIER"` → bị từ chối **HTTP `403`** (`"Mock Oracle transactions are local-network only"`).
   - Gửi yêu cầu lệch mạng giữa session và query/body (`Sepolia ↔ Local`) → bị chặn **HTTP `403`**.
   - Các đường dẫn nháp cũ không còn dùng trong API chính thức (`/api/demo/oracle-price`, `/api/demo/faucet`) trả **HTTP `404`**; hệ thống thống nhất theo hợp đồng L01 (`/api/demo/time` cho tua giờ, `MOCK_ORACLE_MULTIPLIER` và `FAUCET_MYUSDT` cho chuẩn bị unsigned tx trên client).
2. **Xác minh sống trên mạng Ethereum Sepolia (`Chain ID = 11155111`, block `12235520`):**
   - Tất cả **`7/7` hợp đồng** trong [`deployments/sepolia.json`](../deployments/sepolia.json) (`MyUSDT`, `CollateralNFT`, `CollateralReceiptNFT`, `DebtToken`, `LendingPositionNFT`, `LendingPool`, `PriceOracle`) đều có bytecode sống on-chain qua RPC công khai.
   - Tất cả **`4/4` smoke-test receipts** (`depositLender`, `depositCollateral`, `borrow`, `repay`) đều xác nhận `status = 1` trên RPC (`https://1rpc.io`) và có ảnh Etherscan trong [`reports/Quan/screenshots/`](Quan/screenshots/).
   - **Xác minh công khai mã nguồn Solidity trên Sepolia (`7/7` hợp đồng):** Toàn bộ `7/7` hợp đồng đã được xác minh mã nguồn công khai sống trên **Sourcify API v2 (`7/7`)** và **Blockscout Sepolia (`7/7`, đồng bộ Sourcify + xem mã nguồn & Read/Write Contract trực tiếp)** qua `npm run verify:sepolia` — lưu bằng chứng tại [`reports/Quan/sepolia_source_verification.json`](Quan/sepolia_source_verification.json) và [`deployments/sepolia.json`](../deployments/sepolia.json). Nếu bổ sung thêm `ETHERSCAN_API_KEY` vào `.env`, cùng lệnh `npm run verify:sepolia` sẽ đồng thời gắn dấu tích xanh trên `sepolia.etherscan.io`.

---

## 5. Phiếu Diễn tập Kịch bản Demo 3 Vòng Liên tiếp & Kiểm tra Reset 30 giây (`HI06`, `Q06`, `Q07`)

Mỗi vòng chạy trên 1 node Hardhat (`31337`) mới khởi tạo độc lập từ kịch bản [`scripts/run_demo_scenario.py`](../scripts/run_demo_scenario.py) thông qua [`scripts/run_q07_verification.py`](../scripts/run_q07_verification.py):

| Vòng | Thời gian Reset/Deploy sạch (`<= 30s`) | Tổng thời lượng Demo | Giao dịch thành công / Tổng | Lỗi ngoài dự kiến (`<= 1`) | Kiểm tra âm tính | Trả nợ (60 ngày) | Số dư cuối Lender A | `Transfer PositionNFT` (`A → B`) | Thanh lý `-40%` (`HF` → chủ `NFT #2`) |
|:---:|---:|---:|:---:|:---:|:---:|---:|---:|---|---|
| **Vòng 1** | `0.528s` (`PASS`) | `2.146s` | `26 / 26` | **`0`** | `7 / 7 PASS` | `508.219183 MyUSDT` | `1008.219183 MyUSDT` | Đổi chủ `0x90F7...b906` | `HF = 0.9600` → `0x15d3...6A65` |
| **Vòng 2** | `0.401s` (`PASS`) | `2.042s` | `26 / 26` | **`0`** | `7 / 7 PASS` | `508.219181 MyUSDT` | `1008.219181 MyUSDT` | Đổi chủ `0x90F7...b906` | `HF = 0.9600` → `0x15d3...6A65` |
| **Vòng 3** | `0.472s` (`PASS`) | `2.194s` | `26 / 26` | **`0`** | `7 / 7 PASS` | `508.219181 MyUSDT` | `1008.219181 MyUSDT` | Đổi chủ `0x90F7...b906` | `HF = 0.9600` → `0x15d3...6A65` |
| **Tổng kết** | **Max `0.528s`** | **Avg `2.127s`** | **`78 / 78`** | **`0` lỗi (`<= 1` PASS)** | **`21 / 21 PASS`** | — | — | **PASS** | **PASS** |

- Ngoài `0.528s` deploy sạch ở script cô lập, lệnh đầy đủ `scripts/deploy_and_seed.py` (kèm seed 9 ví, mint `CollateralNFT #1/#2`, nạp thanh khoản và pin Q04 Audit Logs lên Kubo `v0.43.2`) cũng đạt **`4.54s <= 30s`** theo báo cáo [`q06_deploy_and_sepolia_validation.md`](Quan/q06_deploy_and_sepolia_validation.md).

---

## 6. Kiểm tra Frontend Full-Stack & Tương tác Trình duyệt Chrome/MetaMask (`L05`, `L06`)

### 6.1. Đã xác minh tự động + Live Full-Stack + Trình duyệt Chrome thật trên nhánh `feature/q07-security-and-demo`
- Đã cài đầy đủ `frontend/node_modules` (`npm --prefix frontend ci`, `0 vulnerabilities`).
- Chạy thành công `npm --prefix frontend run typecheck`, `npm --prefix frontend run lint`, `npm --prefix frontend test` (**`88/88` PASS**) và `npm --prefix frontend run build` (xuất tĩnh `/`, `/borrow`, `/documents`, `/analytics` không lỗi).
- Đã khởi chạy đồng thời toàn bộ 4 dịch vụ live (`Kubo v0.43.2 --offline` `5001/8088`, `Hardhat 31337` `8545`, `FastAPI Uvicorn` `8000`, `Next.js` `3000`) và **kết nối trực tiếp Chrome DevTools tới trình duyệt Chrome thật** của người dùng (`window.ethereum.isMetaMask = true`, `1440×900` & profile đang mở):
  - **Trang `/` (`Local · 31337`, Block #24):** Hiển thị `Tổng vốn gửi Pool = 1.000 MyUSDT`, `Khả dụng 1.000 MyUSDT`, `Borrow APR = 5%`, `0` lỗi console/network ([q07_ui_02_lending_dashboard_local.png](Quan/screenshots/q07_ui_02_lending_dashboard_local.png)).
  - **Trang `/borrow/` (`Local · 31337`, Block #24):** Hiển thị `Thanh khoản Pool = 1.000 MyUSDT`, `0` lỗi console/network ([q07_ui_03_borrowing_console_local.png](Quan/screenshots/q07_ui_03_borrowing_console_local.png)).
  - **Trang `/documents/` (`Nguồn: Q05 backend`):** Hiển thị danh mục `AUDIT_LOGS`, truy xuất thật CID `bafkreifeizqar72mvdjqijyk4dycihkbjfx4btgaexn33qijw3mstt2jcu`, gắn nhãn `SHA-256 bản gốc do backend xác minh` và bảng lãi suất `2026-06`–`2026-11` ([q07_ui_04_ipfs_hub_retrieve_cid.png](Quan/screenshots/q07_ui_04_ipfs_hub_retrieve_cid.png)). Kiểm thử âm tính UI: nhập CID giả trả `404` + thông báo `role="alert"` sạch sẽ không crash; bấm `Tạo & lưu IPFS` khi chưa xác thực trả `401` + nhắc đăng nhập; bấm `Kết nối MetaMask` ở profile chưa có ví hiện cảnh báo sạch sẽ (`Không crash`).
  - **Trang `/analytics/`:** Biểu đồ Recharts 12 tháng (`2025-12`–`2026-11`) đọc trực tiếp từ `GET /api/analytics/rates` trên `Local · 31337` render đầy đủ ([q07_ui_05_analytics_12m_local.png](Quan/screenshots/q07_ui_05_analytics_12m_local.png)). Tại thời điểm chạy nhánh `Q07`, trên `Sepolia · 11155111`, các endpoint quét log (`from_block=12224514` hoặc `0` tới block `#12235654+` > 10.000 block) bị RPC Sepolia công khai từ chối `503` (giới hạn phạm vi `eth_getLogs` của RPC miễn phí), nhưng chuyển sang nguồn `IPFS CID` vẫn vẽ đủ biểu đồ mượt mà ([q07_ui_06_analytics_sepolia_ipfs_cid.png](Quan/screenshots/q07_ui_06_analytics_sepolia_ipfs_cid.png)). **Cập nhật sau `Q07` (nhánh `fix/audit-m2-sepolia-live-ui-gaps`):** Đã sửa bằng cơ chế chia nhỏ `fetch_event_logs()` (`<= 5.000` block/chunk) kết hợp khôi phục log lịch sử EIP-4444 qua `SEPOLIA_LOGS_FALLBACK_RPC_URL` (`https://1rpc.io/sepolia`) và fallback `eth_call`; toàn bộ endpoint Sepolia (`/api/analytics/rates`, `/lending-positions`, `/balances`, `/snapshot` và `generate_credit_report` khôi phục `total_loans = 1`, `credit_score = 760`) đều đã xác minh sống trả **`HTTP 200 OK`**.

### 6.2. Checklist tương tác Tiện ích mở rộng MetaMask & Bàn giao `L06`

- [x] **Kết nối & Ký xác thực EIP-191 (`personal_sign`) trên Chrome + MetaMask thật:** Đã xác thực ví `0x3bEd…73E7` qua popup `"Yêu cầu chữ ký"` của MetaMask trên `http://127.0.0.1:3000` ([q07_ui_01_metamask_eip191_sign.jpg](Quan/screenshots/q07_ui_01_metamask_eip191_sign.jpg)).
- [x] **Tải & xác minh toàn vẹn CID trên UI (`/documents/`):** Đã mở & xác minh SHA-256 Audit Logs + kiểm thử CID giả `404` & `401` chưa đăng nhập ngay trên Chrome thật ([q07_ui_04_ipfs_hub_retrieve_cid.png](Quan/screenshots/q07_ui_04_ipfs_hub_retrieve_cid.png)).
- [x] **Chụp riêng popup giao dịch MetaMask có ước lượng Phí Gas & thao tác bấm `Reject` trên Local `31337`:** Đã kiểm chứng thật với ví `Lender A` (`0x7099…79C8`) trên `Hardhat Local 31337`: hiển thị quote `PENDING_APPROVAL` ([q07_ui_07_web_pending_approval_quote.png](Quan/screenshots/q07_ui_07_web_pending_approval_quote.png)), bật popup MetaMask `"Yêu cầu giới hạn chi tiêu"` hiển thị **`Giới hạn chi tiêu 1.000`** và **`Phí mạng: 0,10 US$ / ETH`** ([q07_ui_08_metamask_approve_gas_popup.png](Quan/screenshots/q07_ui_08_metamask_approve_gas_popup.png)), bấm **`Hủy` (`Reject`)** → UI trả thông báo **`"Bạn đã từ chối yêu cầu trong MetaMask."`**, giữ nguyên `Block #24`, `1 NFT vị thế #1`, `"Chưa có giao dịch nào được gửi trong phiên này."` ([q07_ui_09_metamask_reject_ui_toast.png](Quan/screenshots/q07_ui_09_metamask_reject_ui_toast.png)).
- [x] **Ghép ảnh vào slide/báo cáo `L06` & tổng duyệt trực tiếp 4 bước trên Chrome:** Tự động đã PASS 3 vòng `78/78` giao dịch (`0` lỗi, reset `max 0.528s`), và `L06` đã chạy thông suốt toàn bộ 4 bước + mở rộng (`17/17` tx qua giao diện Chrome thật, `0` lỗi) kèm 13 ảnh chụp tại [`reports/Lam/screenshots/`](Lam/screenshots/), ghép đầy đủ vào [`reports/final_report.docx`](final_report.docx), [`reports/final_presentation.pptx`](final_presentation.pptx), [`docs/demo_script.md`](../docs/demo_script.md) và [`reports/Ke_hoach_Blockchain_L06_Checked.xlsx`](Ke_hoach_Blockchain_L06_Checked.xlsx).
