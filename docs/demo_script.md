# L06 — Kịch bản Trình diễn Demo Trực tiếp & Phân công Thuyết trình (4 Thành viên)

- **Môn học:** IS355.R11 — Công nghệ Blockchain & Ứng dụng
- **Đề tài:** Bài tập 10 — Hệ thống Tín dụng & Cho vay Phi tập trung (DeFi Lending DApp)
- **Đầu ra của công việc:** `L06` (Lâm chủ trì, phối hợp cùng Hùng, Hiếu, Quân)
- **Thời lượng dự kiến:** `15 – 18 phút` trình bày + Demo trực tiếp + `5 – 10 phút` hỏi đáp (Q&A)
- **Mục tiêu vận hành theo Rubric:** Đáp ứng đủ **5 Tiêu chí / 50 điểm**, diễn tập trước đạt **`0` lỗi giao dịch ngoài dự kiến** (`<= 1` lỗi theo TC2), sẵn sàng reset sạch toàn hệ thống trong **`< 30 giây`**.

---

## 1. Checklist Chuẩn bị Trước Giờ Bảo vệ (10 phút trước lượt trình bày)

### 1.1. Khởi chạy & kiểm tra 4 dịch vụ nền
1. Mở terminal tại thư mục gốc repository và chạy 1 lệnh khởi động toàn hệ thống (tự động kiểm tra/sinh `AUTH_TOKEN_SECRET`, `DOCUMENT_AES_KEY_HEX` và gán `ADMIN_WALLETS`/`LENDER_WALLETS` local qua `scripts/ensure_local_env.py` nếu `.env` còn thiếu):
   - Windows: `.\scripts\start_all.bat`
   - Linux / macOS: `./scripts/start_all.sh`
2. Xác nhận 4 dịch vụ hoạt động bình thường:
   - **Hardhat Local Node (`Chain ID = 31337`):** `http://127.0.0.1:8545`
   - **IPFS Kubo Local Daemon (chế độ dự phòng `--offline` nếu phòng thi mất mạng):** API `:5001`, Gateway `:8080`
   - **FastAPI Backend + Swagger UI:** `http://127.0.0.1:8000/health` (`"custodial_wallet_keys_stored": false`) và `http://127.0.0.1:8000/docs`
   - **Next.js Frontend DApp:** `http://127.0.0.1:3000`
3. **Phương án Reset sạch trong `< 30 giây` (nếu cần làm lại từ đầu trước mặt giảng viên):**
   - Khởi động lại Hardhat node và chạy `.\.venv\Scripts\python.exe scripts\deploy_and_seed.py` (đã kiểm chứng tổng thời gian reset + deploy 7 hợp đồng + seed + Live Pin Audit Logs = **`4.54 giây <= 30 giây`**).
   - **Bắt buộc trên MetaMask sau khi reset Hardhat Local:** Chọn mạng `Hardhat Local` → mở **Cài đặt (`Settings`) → Nâng cao (`Advanced`) → Xóa dữ liệu tab hoạt động (`Clear activity tab data`)** cho từng ví đã từng gửi giao dịch ở phiên trước (`Lender A`, `Borrower A`, `Admin`, `Liquidator`) để tránh lỗi `Nonce too high`. *(Mẹo nhanh: có thể bật sẵn tùy chọn `Customize transaction nonce` trong Advanced để chỉnh nhanh nonce nếu cần.)*

### 1.2. Danh sách 5 ví Hardhat Local (`Chain ID = 31337`) đã import sẵn vào MetaMask
> **Cảnh báo bảo mật:** Các tài khoản dưới đây là tài khoản thử nghiệm công khai của Hardhat **chỉ dùng trên mạng Local `31337`**, tuyệt đối không nạp tài sản thật hoặc dùng trên Sepolia/Mainnet.

| Vai trò Demo | Tài khoản Hardhat | Địa chỉ ví | Mục đích trong buổi bảo vệ |
|---|---|---|---|
| **Admin / Deployer** | Account `#0` | `0xf39Fd6e51aad88F6F4ce6aB8827279cffFb92266` | Tua thời gian (`+60 ngày`), đổi giá Mock Oracle (`75%`, `60%`), tạo `Audit Logs` |
| **Lender A** | Account `#1` | `0x70997970C51812dc3A010C7d01b50e0d17dc79C8` | Gửi `1.000 MyUSDT`, rút `1.000 + lãi`, chuyển `LendingPositionNFT`, thử truy cập `403` PDF của Borrower A |
| **Borrower A** | Account `#2` | `0x3C44CdDdB6a900fa2b585dd299e03d12FA4293BC` | Thế chấp `CollateralNFT #1`, vay `500 MyUSDT` sinh PDF CID, tải PDF `200`, trả nợ mở khóa tài sản |
| **Lender B** | Account `#3` | `0x90F79bf6EB2c4f870365E785982E1f101E93b906` | Nhận chuyển nhượng `LendingPositionNFT` từ Lender A và hưởng quyền rút gốc + lãi |
| **Liquidator** | Account `#4` | `0x15d34AAf54267DB7D7c367839AAf71A00a2C6A65` | Gọi `liquidate()` khi Borrower B (`Account #5`) có `HF < 1.0` |

### 1.3. Mở sẵn các tab trình duyệt hỗ trợ trình bày
- Tab 1: `http://127.0.0.1:3000/` (Lending Dashboard)
- Tab 2: `http://127.0.0.1:3000/borrow/` (Borrowing Console)
- Tab 3: `http://127.0.0.1:3000/documents/` (IPFS Document & Credit Hub)
- Tab 4: `http://127.0.0.1:3000/analytics/` (Analytics & Demo Control)
- Tab 5: `https://sepolia.etherscan.io/address/0x2BC016744561Dca45a1398dF4309572ccB66a0c1` (Hợp đồng `LendingPool` sống trên Sepolia Testnet)

---

## 2. Phân công Thuyết trình Chi tiết cho 4 Thành viên

| Thời lượng | Thành viên | Slide phụ trách | Nội dung & Tiêu chí Rubric trọng tâm |
|---|---|---|---|
| **00:00 – 03:30** (`3.5 phút`) | **Hùng** | Slide `1 – 5` & `15 – 16` | Giới thiệu đề tài, bài toán **Tài chính toàn diện (Unbanked)**, bộ **4 Token/NFT** (`TC4`), bảng **Benchmark phí Gas** (Local vs Sepolia + Layer 2) và **hiệu năng IPFS/Chrome UI** (`H01–H04`). |
| **03:30 – 06:30** (`3.0 phút`) | **Hiếu** | Slide `6 – 8` | Kiến trúc **Smart Contract** (`LendingPool`, `PriceOracle`), 3 nghiệp vụ `depositCollateral()`, `borrow()`, `repay()`, 2 ràng buộc `LTV <= 70%` & `AvailableLiquidity`, công thức lãi `APR`/`APY` theo `block.timestamp`, `HF_WAD` & `liquidate()` (`TC1`, `HI01–HI06`). |
| **06:30 – 10:00** (`3.5 phút`) | **Quân** | Slide `9 – 11` | Minh chứng triển khai **Sepolia Testnet thật** (`7` hợp đồng + `4` smoke-test txHash trên Etherscan), kiến trúc **Non-Custodial Web3.py + MetaMask**, **IPFS 3 nhóm dữ liệu**, mã hóa **`AES-256-GCM`**, ma trận **RBAC (`401`/`403`/`200`)** và cơ chế dự phòng **Kubo `--offline`** (`TC1`, `TC2`, `TC3`, `Q01–Q07`). |
| **10:00 – 16:30** (`6.5 phút`) | **Lâm** | Slide `12 – 14` & `17 – 18` + **Demo Live** | Giới thiệu 4 phân hệ giao diện, **chạy trực tiếp Demo 4 bước + 2 kịch bản mở rộng** trên Chrome + MetaMask (kèm tải PDF `200` / chặn `403`), tổng kết bảng đối chiếu **Rubric 50 điểm** và kết luận (`TC2`, `TC3`, `TC4`, `TC5`, `L01–L06`). |

---

## 3. Kịch bản Lời dẫn & Thao tác Demo Trực tiếp (`10:00 – 16:30` — Lâm điều khiển, cả nhóm hỗ trợ đối chiếu)

### Bước 0 — Mở đầu & Kiểm tra Non-Custodial (`30 giây`)
- **Lời dẫn:** *"Toàn bộ ứng dụng đang chạy ở chế độ Kết nối thật (Live Mode) với Hardhat Local `Chain ID 31337`. Backend Web3.py chỉ đọc trạng thái on-chain, chuẩn bị `unsignedTransaction` kèm ước lượng phí Gas và lãi dự tính; mọi giao dịch đều do chính ví MetaMask của người dùng ký trên trình duyệt."*
- **Thao tác:** Chỉ vào thanh trạng thái `KẾT NỐI THẬT · Hardhat local · chain 31337`, bấm **Kết nối MetaMask** (chọn ví `Lender A`) và bấm **Ký xác thực** (EIP-191 `personal_sign` — không tốn gas).

### Bước 1 — Lender A gửi `1.000 MyUSDT` vào Pool (`1 phút`)
- **Màn hình:** `/` (*Lending Dashboard*)
- **Thao tác:**
  1. Ở tab **Gửi**, nhập `1000` MyUSDT → bấm **Xem trước giao dịch**.
  2. Hộp thoại `WalletReview` hiện thông báo cần cấp quyền → bấm **Chuẩn bị cấp quyền** → kiểm tra popup MetaMask (hiển thị phí Gas) → bấm **Confirm**.
  3. Bấm **Xem trước giao dịch** lần 2 → chỉ vào bảng **Gas ước lượng (units), Giá gas (gwei), Phí dự kiến (ETH & USD tham khảo)** → bấm **Mở MetaMask để ký** → **Confirm**.
- **Kết quả cần nhấn mạnh trước giảng viên:**
  - `Tổng vốn gửi Pool = 1.000 MyUSDT`, `Khả dụng = 1.000 MyUSDT`.
  - Bảng **NFT vị thế của bạn** xuất hiện **`LendingPositionNFT #1`** thuộc quyền sở hữu của Lender A.

### Bước 2 — Borrower A thế chấp `CollateralNFT #1` (`1.000 MyUSDT`) & vay `500 MyUSDT` sinh PDF CID (`1.5 phút`)
- **Màn hình:** `/borrow/` (*Borrowing Console*)
- **Thao tác:**
  1. Chuyển sang ví `Borrower A` trên MetaMask → bấm **Kết nối MetaMask** & **Ký xác thực**.
  2. Chọn tab **Thế chấp** → chọn `CollateralNFT #1` (`1.000 MyUSDT`) → cấp quyền NFT & ký `depositCollateral(1, true)`.
  3. Chỉ vào KPI: **Tài sản thế chấp `1.000 MyUSDT · Receipt #1`** (`CollateralReceiptNFT #1` đã được mint làm biên nhận khóa tài sản).
  4. Chuyển sang tab **Vay**:
     - Kéo thử **Thanh trượt LTV** để chứng minh giao diện khóa cứng trần **`70% LTV` (`700 MyUSDT`)** (cố vay vượt `70%` bị chặn cả ở UI lẫn revert `ExceedsMaxLTV` trong Smart Contract).
     - Đặt mức vay **`500 MyUSDT` (`LTV = 50%`)**, chỉ dòng `DebtToken dự kiến mint thêm: +500 DEBT`, nhập mô tả tài sản thế chấp → bấm **Xem trước giao dịch**.
     - Hộp thoại hiện **CID PDF trước giao dịch** (PDF đã được sinh, băm SHA-256, mã hóa AES-256-GCM và đẩy lên IPFS trước khi ký!), cùng ước lượng **Gas (ETH/Gwei/USD)**, **Lãi ước tính 30 ngày**, **LTV 50%** và **HF 1,60** → bấm **Mở MetaMask để ký** → **Confirm**.
- **Kết quả cần nhấn mạnh:**
  - Banner **Màu Xanh**: *"Khoản vay đang an toàn (`HF 1,60`)"*.
  - **`Tổng dư nợ = 500 MyUSDT`**, **`DebtToken = 500 DEBT`** (không chuyển nhượng).
  - Copy **CID Loan Agreement PDF** vừa gắn on-chain.

### Bước 2b — Demo Tải PDF từ IPFS (`200 OK`) & Chặn Phân quyền RBAC (`403 Forbidden`) (`1 phút`)
- **Màn hình:** `/documents/` (*IPFS Document & Credit Hub*)
- **Thao tác:**
  1. Đang ở phiên **Borrower A** (chính chủ): dán CID Loan Agreement PDF vào ô **Tra cứu CID** → bấm **Tra cứu hồ sơ**.
  2. Chỉ vào nhãn xanh **`SHA-256 khớp tại trình duyệt`** (Web Crypto API đối chiếu trực tiếp) và bấm **"Tải về PDF từ IPFS"** mở file PDF thỏa thuận vay tiếng Việt có chữ ký EIP-191!
  3. Đổi sang ví **Lender A** (người lạ đối với hồ sơ vay của Borrower A) → ký xác thực → dán chính CID đó và bấm **Tra cứu hồ sơ**.
  4. **Kết quả:** Backend trả **`HTTP 403`** và UI hiện banner đỏ **`"Không có quyền truy cập. Ví hiện tại không được phép xem hồ sơ này."`** — chứng minh biết CID công khai vẫn không thể giải mã hồ sơ riêng tư (`AES-256-GCM`).

### Bước 3 — Tua nhanh `+60 ngày`, Kiểm tra Lãi nhảy số & Trả đủ gốc + lãi mở khóa tài sản (`1 phút`)
- **Màn hình:** `/analytics/` → `/borrow/`
- **Thao tác:**
  1. Đổi sang ví **Admin** trên `/analytics/` → giới thiệu **2 biểu đồ Recharts** (biến động lãi suất 12 tháng có nhãn rõ `SIMULATED` vs `ON_CHAIN` và cơ cấu số dư ví) → bấm **`Tua 60 ngày`** ngay trên `DemoToolbar`.
  2. Quay lại `/borrow/` bằng ví **Borrower A**: chỉ rõ **Tổng dư nợ tăng từ `500` lên `~508,22 MyUSDT`** (tính tự động theo `block.timestamp`, không sửa tay).
  3. Chọn tab **Trả nợ**, tick **"Trả hết — đọc lại nợ trước khi chuẩn bị"** → cấp quyền & ký `repay()`.
- **Kết quả:** **`Tổng dư nợ = 0`**, **`DebtToken = 0`** (đã burn), **`CollateralNFT #1`** tự động trả lại về ví Borrower A và **`CollateralReceiptNFT #1`** tất toán.

### Bước 4 — Lender A rút lại `1.000 MyUSDT` gốc + lãi (`45 giây`)
- **Màn hình:** `/` (*Lending Dashboard*)
- **Thao tác:** Đổi sang ví **Lender A** → chỉ thẻ **Lãi đã tích lũy (`~8,22 MyUSDT`)** → chọn tab **Rút** → bấm **"Dùng mức tối đa"** (`~1.008,22 MyUSDT`) → ký `withdrawLender()`.
- **Kết quả:** Lender A nhận đủ **`1.000` gốc + `~8,22` lãi** về ví on-chain.

### Kịch bản Mở rộng (Điểm 9+) — Chuyển nhượng `LendingPositionNFT` & Thanh lý `HF < 1.0` (`1.5 phút`)
1. **Transfer `LendingPositionNFT` (`TC4` Nghiệp vụ 2):**
   - Lender A gửi `1.000 MyUSDT` (`NFT #2`) → sang tab **Chuyển NFT** → nhập địa chỉ **Lender B** (`0x90F7...b906`) → ký `safeTransferFrom`.
   - Đổi sang ví **Lender B** → bảng vị thế hiển thị **`NFT #2`** và quyền rút toàn bộ gốc + lãi thuộc về Lender B (Lender A bị chặn `403 NotPositionOwner`).
2. **Cảnh báo 3 cấp độ Health Factor & Thanh lý (`HI05`, `L03`):**
   - Borrower B thế chấp `CollateralNFT #2` (`1.000`), vay `500 MyUSDT` (`HF = 1,60`).
   - Admin giảm giá Oracle về `75%` → UI đổi **Banner Vàng (`HF = 1,20`)** *"Khoản vay sắp chạm ngưỡng thanh lý!"*.
   - Admin bấm **`Giá Oracle về 60%`** (giảm `-40%`) → UI bật **Banner Đỏ (`HF = 0,96 < 1,0`)** *"Đủ điều kiện thanh lý (Liquidation Active)"* và mở khóa nút thanh lý. *(Nhấn mạnh: Smart Contract KHÔNG tự động thanh lý chỉ vì giá giảm — phải có giao dịch gọi `liquidate()`).*
   - Đổi sang ví **Liquidator** → nhập địa chỉ Borrower B vào ô **Thanh lý bằng giao dịch riêng** → bấm **Xem trước thanh lý** → ký `liquidate()` → nợ của Borrower B được xóa sạch, Pool thu hồi vốn và `CollateralNFT #2` chuyển sang Liquidator.

### Kết thúc — Đối chiếu Sepolia Testnet (`30 giây`)
- Chuyển sang Tab 5 (**Sepolia Etherscan**) chỉ nhanh địa chỉ `LendingPool` (`0x2BC0...a0c1`), `7/7` hợp đồng đã triển khai và `4/4` giao dịch smoke-test (`depositLender`, `depositCollateral`, `borrow`, `repay`) có `Status: Success` trên Ethereum Sepolia (`Chain ID = 11155111`).

---

## 4. Bộ Câu hỏi Phản biện (Q&A) & Câu trả lời Chuẩn

| STT | Câu hỏi dự kiến của Giảng viên | Câu trả lời ngắn gọn, chính xác (người trả lời chính) |
|---:|---|---|
| 1 | *Nếu ai đó biết mã CID của Loan Agreement PDF hoặc Credit Report, họ có đọc được nội dung trên IPFS Gateway công khai không?* | **Không.** Tất cả hồ sơ `PRIVATE` đều được mã hóa **`AES-256-GCM`** (nonce 12-byte ngẫu nhiên + AAD gắn ví chủ hồ sơ + HKDF-SHA256) trước khi đẩy lên IPFS. Mở trực tiếp CID trên Gateway chỉ thấy phong bì ciphertext JSON, tuyệt đối không chứa khóa giải mã; chỉ Backend mới kiểm tra chữ ký ví EIP-191 + quyền RBAC (`Borrower owner` / `Admin`) trước khi giải mã (**Quân**). |
| 2 | *Smart Contract có tự động kích hoạt thanh lý ngay khi giá giảm `HF < 1.0` không?* | **Không.** EVM không tự chạy hàm theo thời gian. Khi Oracle giảm giá khiến `HF < 1e18`, trạng thái khoản vay chuyển sang đủ điều kiện thanh lý; cần một giao dịch ký thật gọi `LendingPool.liquidate(borrower)` từ ví Liquidator/Keeper (nhận thưởng thanh lý `5%`) để thực thi (**Hiếu**). |
| 3 | *Tại sao không lưu `txHash` vào trong file PDF Loan Agreement ngay lúc tạo?* | Vì `borrow(amount, agreementCid)` cần truyền `CID` vào tham số on-chain nên PDF phải được sinh, băm SHA-256 và đẩy lên IPFS **trước** khi giao dịch `borrow` được ký và đào. Để tránh ghi `txHash` giả, hệ thống lưu trạng thái `PRE_BORROW` trong PDF ban đầu, rồi đối chiếu `LoanBorrowed` event sau receipt để ghi bản ghi liên kết bất biến `CID ↔ Loan ID ↔ txHash` (**Quân**). |
| 4 | *Khác biệt giữa APR và APY trong hệ thống là gì? Nếu lãi suất biến động theo Utilization thì tính lãi có bị áp ngược cho thời gian cũ không?* | Hợp đồng tính lãi đơn theo từng giây dựa trên **`APR`** (`block.timestamp`, dùng `Math.mulDiv`). Chỉ số **`APY`** trên giao diện được ghi chú tường minh là mức quy đổi ghép lãi hằng ngày để tham khảo. Nhờ cơ chế tích lũy chỉ số (`interestIndex`), mỗi khi Utilization thay đổi hợp đồng chốt lãi của giai đoạn cũ trước rồi mới áp mức APR mới cho giai đoạn tiếp theo (**Hiếu**). |
| 5 | *Sự khác nhau giữa 3 loại NFT trong hệ thống là gì?* | (1) **`CollateralNFT`** đại diện tài sản gốc đã số hóa; (2) **`CollateralReceiptNFT`** (không chuyển nhượng) là biên nhận phát hành khi Borrower khóa tài sản vào Pool và tất toán khi trả hết nợ; (3) **`LendingPositionNFT`** (chuyển nhượng được) đại diện quyền sở hữu khoản gửi của Lender — chuyển từ A sang B sẽ chuyển toàn bộ quyền rút gốc + lãi sang B (**Hùng**). |
| 6 | *DeFi Lending có thật sự giải quyết hết rào cản tài chính cho người không có tài khoản ngân hàng (unbanked) không?* | **Không xóa bỏ mọi rào cản.** Hệ thống giúp nhóm *có tài sản nhưng không có tài khoản ngân hàng/hồ sơ CIC* vay tức thì `24/7` không cần giấy tờ thu nhập; nhưng do yêu cầu **thế chấp vượt mức (`LTV <= 70%`)**, rủi ro thanh lý khi giá biến động và phí Gas trên Ethereum L1 (`~0.0275 ETH` ở `20 Gwei`), người chưa có tài sản ban đầu vẫn chưa thể vay tín chấp thuần túy — giải pháp mở rộng là triển khai lên **Layer 2 (`0.05 Gwei`)** và kết hợp lịch sử tín dụng `Credit Report` on-chain (**Hùng**). |
| 7 | *Nếu phòng thi mất Internet, phần IPFS có bị lỗi khi demo không?* | Hệ thống có 2 tầng dự phòng đã kiểm chứng ở `Q07`: tự động chuyển sang **IPFS Kubo Local Node (`--offline`)** và tầng **Local Pinned Store** cho mọi tài liệu đã pin/cached cục bộ; đồng thời trung thực từ chối (`IPFSNotFoundError`) đối với CID chưa từng pin khi ngoại tuyến (**Quân**). |
| 8 | *Backend có nhận hoặc lưu Private Key của người dùng MetaMask không?* | **Tuyệt đối không.** `GET /health` xác nhận `custodial_wallet_keys_stored = false`, OpenAPI có `0` trường `private_key`/`mnemonic`. Mọi giao dịch người dùng được Backend trả về dạng `unsignedTransaction` để trình duyệt mở popup MetaMask tự ký (**Quân / Lâm**). |

---

## 5. Lưu ý Trước Khi Nộp Bài (`TC5` — Mục #17 & #23 Rubric)

1. **Xác nhận giới hạn số trang báo cáo & số slide với giảng viên (`TC5` mục #17):**
   - Trước khi in/nộp cuối cùng, kiểm tra lại thông báo lớp IS355.R11 (nếu giảng viên có quy định trần số trang Word hoặc số slide PowerPoint cụ thể) để co/giãn phụ lục của [`reports/final_report.docx`](../reports/final_report.docx) và [`reports/final_presentation.pptx`](../reports/final_presentation.pptx) cho khớp tuyệt đối.
2. **Quy định Video Demo dự phòng (`TC5` mục #23):**
   - Nhóm ưu tiên **Demo trực tiếp 100% trên máy** (không phụ thuộc video).
   - Nếu nhóm quyết định quay thêm video demo dự phòng để phát khi trình chiếu, **BẮT BUỘC gắn phụ đề/caption tiếng Việt rõ ràng** (cỡ chữ lớn, nền bán trong suốt độ tương phản cao) mô tả từng bước `Bước 1 → Bước 4`, `RBAC 200/403`, `Transfer NFT`, `Thanh lý HF < 1.0` và `Sepolia Etherscan`.
