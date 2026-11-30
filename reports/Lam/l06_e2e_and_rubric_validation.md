# L06 — Báo cáo Kiểm thử End-to-End, Tổng hợp Báo cáo Cuối kỳ & Nghiệm thu Rubric 50 Điểm

- **Công việc:** `L06` — Lâm (Giai đoạn 5 — Kiểm thử End-to-End, Báo cáo Word, Slide thuyết trình & Kịch bản Demo 4 thành viên)
- **Nhánh thực hiện:** `feature/l06-e2e-report-presentation` (tách từ `main @ 79dae78`)
- **Đầu ra bàn giao chính:**
  - **Báo cáo Word cuối kỳ (`Word > 14 pt`):** [`reports/final_report.docx`](../final_report.docx) (tạo tái lập qua [`scripts/generate_l06_final_report_docx.py`](../../scripts/generate_l06_final_report_docx.py))
  - **Slide thuyết trình (`Slide > 18 pt`, 18 slides):** [`reports/final_presentation.pptx`](../final_presentation.pptx) (tạo tái lập qua [`scripts/generate_l06_presentation_pptx.py`](../../scripts/generate_l06_presentation_pptx.py))
  - **Kịch bản Demo & phân công 4 thành viên:** [`docs/demo_script.md`](../../docs/demo_script.md)
  - **Bảng kế hoạch & Rubric 50 điểm đã cập nhật:** [`reports/Ke_hoach_Blockchain_L06_Checked.xlsx`](../Ke_hoach_Blockchain_L06_Checked.xlsx) (tạo qua [`scripts/update_rubric_excel.py`](../../scripts/update_rubric_excel.py))
  - **Kết quả kiểm thử Chrome E2E (JSON):** [`reports/Lam/l06_e2e_rehearsal_results.json`](l06_e2e_rehearsal_results.json) (chạy qua [`scripts/run_l06_e2e_browser.py`](../../scripts/run_l06_e2e_browser.py))
  - **Bộ kiểm thử tự động L06:** [`tests/test_l06_deliverables.py`](../../tests/test_l06_deliverables.py)

---

## 1. Kết quả Kiểm thử End-to-End Full-Stack trên Google Chrome (`158.0`)

Toàn bộ kịch bản chuẩn 4 bước và 2 kịch bản mở rộng được thực thi thật qua giao diện **Next.js (`http://127.0.0.1:3000`) ↔ FastAPI Uvicorn (`http://127.0.0.1:8000`) ↔ Hardhat `31337` (`http://127.0.0.1:8545`)** bằng Google Chrome `158.0` (`1440×900`, EIP-1193 wallet bridge ký giao dịch thật on-chain; popup tiện ích mở rộng MetaMask thật được giữ minh chứng riêng tại `Q07` [`q07_ui_01/08/09`](../Quan/screenshots/)):

| Chỉ số kiểm thử E2E (`l06_e2e_rehearsal_results.json`) | Kết quả thực tế | Tiêu chuẩn Rubric |
|---|---|---|
| Tổng giao dịch on-chain ký qua UI | **`17 / 17` thành công** (`status = 1`) | `>= 3` chức năng on-chain (`TC2`) |
| Số giao dịch thất bại / lỗi ngoài dự kiến | **`0` lỗi** (`0 <= 1`) | Tối đa `1` lỗi giao dịch (`TC2`) |
| Nợ Borrower A sau tua `+60 ngày` (trên UI) | **`508,2192 MyUSDT`** (`500` gốc + lãi) | Lãi tăng theo `block.timestamp` (`HI04`) |
| Số tiền Lender A rút về cuối chu kỳ (trên UI) | **`1008.219200... MyUSDT`** | `1000` gốc + lãi (`GĐ4`) |
| Trả `CollateralNFT #1` về Borrower A sau tất toán | **`true`** (`DebtToken = 0`) | Hoàn trả tài sản thế chấp (`HI02`) |
| Chuyển nhượng `LendingPositionNFT #2` (`A → B`) | **`true`** (`ownerOf(2) == Lender B`) | Nghiệp vụ 2 (`TC4`) |
| Thanh lý Borrower B sau giảm giá Oracle `-40%` (`HF = 0,96`) | **`true`** (`CollateralNFT #2 → Liquidator`, `DebtToken = 0`) | `HF < 1,0` + `liquidate()` (`HI05`) |
| Truy xuất Loan Agreement PDF qua CID trên `/documents/` | **Owner `200`** (*SHA-256 khớp tại trình duyệt*) vs. **Lender `403`** (*Không có quyền truy cập*) | Upload/Retrieve & RBAC (`TC3`) |

---

## 2. Bộ 13 Ảnh Chụp & Sơ đồ Minh chứng `L06` (`reports/Lam/screenshots/`)

| STT | Tệp ảnh | Nội dung minh chứng Rubric |
|---:|---|---|
| 0 | [`l06_00_system_architecture.png`](screenshots/l06_00_system_architecture.png) | Sơ đồ kiến trúc tổng thể 4 tầng và luồng Smart Contract (`TC1` mục #4) |
| 1 | [`l06_01_step1_lender_deposit_1000.png`](screenshots/l06_01_step1_lender_deposit_1000.png) | Bước 1: Lending Dashboard Live — gửi `1.000 MyUSDT`, `PositionNFT #1`, lãi realtime |
| 2 | [`l06_02_gas_usd_review_modal.png`](screenshots/l06_02_gas_usd_review_modal.png) | Bước 2a: Modal xem trước Gas (`units`, `gwei`, `ETH`, **`~$0.89 USD`**) & lãi 30 ngày |
| 3 | [`l06_03_step2_borrower_borrow_500.png`](screenshots/l06_03_step2_borrower_borrow_500.png) | Bước 2b: Borrowing Console Live — vay `500`, `DebtToken 500`, `Receipt #1`, `HF 1,60` Xanh |
| 4 | [`l06_04_ipfs_pdf_owner_200.png`](screenshots/l06_04_ipfs_pdf_owner_200.png) | RBAC `200`: Borrower A tải Loan Agreement PDF (`86.285 byte`, *SHA-256 khớp tại trình duyệt*) |
| 5 | [`l06_05_ipfs_pdf_unauthorized_403.png`](screenshots/l06_05_ipfs_pdf_unauthorized_403.png) | RBAC `403`: Lender A dán CID hồ sơ riêng tư bị chặn *"Không có quyền truy cập"* |
| 6 | [`l06_06_analytics_demo_toolbar.png`](screenshots/l06_06_analytics_demo_toolbar.png) | Bước 3a: `/analytics/` với 2 biểu đồ Recharts (`SIMULATED` vs `ON_CHAIN`) & `DemoToolbar` |
| 7 | [`l06_07_step3_after_60d_repay_unlocked.png`](screenshots/l06_07_step3_after_60d_repay_unlocked.png) | Bước 3b: Sau tua `+60 ngày` và tất toán — nợ `0`, `DebtToken 0`, mở khóa `CollateralNFT #1` |
| 8 | [`l06_08_step4_lender_withdraw_profit.png`](screenshots/l06_08_step4_lender_withdraw_profit.png) | Bước 4: Lender A rút `1.008,22 MyUSDT` gốc + lãi xác nhận on-chain |
| 9 | [`l06_09_ext_nft_transfer_owner_b.png`](screenshots/l06_09_ext_nft_transfer_owner_b.png) | Mở rộng 1: Lender B đăng nhập sở hữu `LendingPositionNFT #2` sau transfer từ Lender A |
| 10 | [`l06_10_ext_hf_warning_yellow.png`](screenshots/l06_10_ext_hf_warning_yellow.png) | Mở rộng 2a: Oracle `75%` → **Banner Vàng** (`HF 1,1999`) cảnh báo chạm ngưỡng thanh lý |
| 11 | [`l06_11_ext_hf_danger_liquidate.png`](screenshots/l06_11_ext_hf_danger_liquidate.png) | Mở rộng 2b: Oracle `-40%` (`60%`) → **Banner Đỏ** (`HF 0,9599 < 1,0`) mở quyền thanh lý |
| 12 | [`l06_12_ext_liquidated_confirmed.png`](screenshots/l06_12_ext_liquidated_confirmed.png) | Mở rộng 2c: Liquidator gọi `liquidate()` thành công, xóa nợ & thu giữ `CollateralNFT #2` |

---

## 3. Kiểm chứng Tự động Chuẩn Trình bày Tiêu chí 5 (10 Điểm)

| Kiểm tra tự động (`tests/test_l06_deliverables.py`) | Kết quả thực tế |
|---|---|
| Cỡ chữ toàn bộ `reports/final_report.docx` (`Word > 14 pt`) | **`793 / 793` text runs**, `min = 14.5 pt`, `max = 24.0 pt`, **`0` vi phạm** |
| Cỡ chữ toàn bộ `reports/final_presentation.pptx` (`Slide > 18 pt`) | **`18` slides**, **`281 / 281` text runs**, `min = 19.0 pt`, `max = 32.0 pt`, **`0` vi phạm** |
| Bảng chữ viết tắt, Caption hình/bảng, Tài liệu tham khảo | Đầy đủ trong cả Word (`Bảng 0a–12`, `Hình 1–14b`, `10` TLTK) & PowerPoint (`Bảng 1–7`, `Hình 1–14`) |
| Bảng Excel `Ke_hoach_Blockchain_L06_Checked.xlsx` | Cập nhật đủ **`23/23` công việc** và **`29/29` dòng Rubric** (`27` `Đã đạt`, `1` `Cần xác nhận GV` về giới hạn số trang/slide, `1` `Không áp dụng (Demo trực tiếp)` cho video dự phòng) |
