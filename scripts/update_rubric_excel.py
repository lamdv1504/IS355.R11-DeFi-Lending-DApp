"""Update `Kế_hoạch_Blockchain.xlsx` with verified L06 statuses & repo links.

Writes `reports/Ke_hoach_Blockchain_L06_Checked.xlsx` preserving all 12 sheets,
styles, and Excel formulas (`='23 cong viec goc'!K*`, `=COUNTIF(G7:G35,"Đã đạt")`).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import openpyxl

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = PROJECT_ROOT / "reports" / "Ke_hoach_Blockchain_L06_Checked.xlsx"
DEFAULT_SOURCE = DEFAULT_OUTPUT

TASK_UPDATES: dict[str, tuple[str, str]] = {
    "H01": ("Hoàn thành", "contracts/tokens/MyUSDT.sol; reports/Hung/h01_myusdt_validation.md"),
    "H02": ("Hoàn thành", "contracts/tokens/{CollateralNFT,CollateralReceiptNFT,DebtToken,LendingPositionNFT}.sol; reports/Hung/h02_token_validation.md"),
    "H03": ("Hoàn thành", "src/ipfs/ipfs_client.py; reports/Hung/h03_ipfs_validation.md; reports/Quan/q03_q04_ipfs_e2e_validation.md"),
    "H04": ("Hoàn thành", "scripts/benchmark_h04.py; scripts/benchmark_h04_browser_ui.py; reports/financial_inclusion_and_benchmark.md"),
    "HI01": ("Hoàn thành", "docs/Hieu/smart_contract_spec.md; contracts/libraries/{ProtocolConstants,ProtocolMath}.sol"),
    "HI02": ("Hoàn thành", "contracts/LendingPool.sol; reports/Hieu/hi02_lending_pool_validation.md"),
    "HI03": ("Hoàn thành", "contracts/LendingPool.sol; reports/Hieu/hi03_constraints_validation.md"),
    "HI04": ("Hoàn thành", "contracts/libraries/InterestMath.sol; reports/Hieu/hi04_timestamp_interest_validation.md"),
    "HI05": ("Hoàn thành", "contracts/PriceOracle.sol; reports/Hieu/hi05_oracle_liquidation_validation.md"),
    "HI06": ("Hoàn thành", "tests/test_lending_pool.py; scripts/run_demo_scenario.py; reports/Hieu/hi06_tests_and_demo_validation.md"),
    "Q01": ("Hoàn thành", ".env.example; backend/config/{settings,blockchain}.py; reports/Quan/q01_environment_validation.md"),
    "Q02": ("Hoàn thành", "backend/services/web3_service.py; reports/Quan/q02_web3_service_validation.md"),
    "Q03": ("Hoàn thành", "backend/services/agreement_generator.py; reports/Quan/q03_q04_ipfs_e2e_validation.md"),
    "Q04": ("Hoàn thành", "backend/services/credit_and_audit_ipfs.py; reports/Quan/q03_q04_ipfs_e2e_validation.md"),
    "Q05": ("Hoàn thành", "backend/main.py; backend/api/*.py; reports/Quan/q05_api_rbac_validation.md"),
    "Q06": ("Hoàn thành", "scripts/{deploy_and_seed,deploy_sepolia}.py; scripts/start_all.{bat,sh}; deployments/sepolia.json"),
    "Q07": ("Hoàn thành", "tests/test_q07_security_and_exceptions.py; scripts/run_q07_verification.py; reports/security_and_demo_checklist.md"),
    "L01": ("Hoàn thành", "docs/Lam/ui_wireframes.md; docs/Lam/l01_api_contract.md; docs/Lam/wireframes/*"),
    "L02": ("Hoàn thành", "frontend/src/app/page.tsx; frontend/src/components/live-lending-dashboard.tsx; reports/Lam/l02_frontend_validation.md"),
    "L03": ("Hoàn thành", "frontend/src/app/borrow/page.tsx; frontend/src/components/live-borrowing-console.tsx; reports/Lam/l03_frontend_validation.md"),
    "L04": ("Hoàn thành", "frontend/src/app/{documents,analytics}/page.tsx; reports/Lam/l04_frontend_validation.md"),
    "L05": ("Hoàn thành", "frontend/src/lib/wallet-client.ts; frontend/src/components/wallet-provider.tsx; reports/Lam/l05_frontend_validation.md"),
    "L06": ("Hoàn thành", "reports/final_report.docx; reports/final_presentation.pptx; docs/demo_script.md; reports/Lam/l06_e2e_and_rubric_validation.md"),
}

# Rows 7..35 on sheet 'Rubric 50 diem' (29 items in exact order)
RUBRIC_UPDATES: list[tuple[str, str]] = [
    ("Đã đạt", "contracts/LendingPool.sol; 119/119 Hardhat tests; 4 smoke tx Sepolia"),
    ("Đã đạt", "Revert ExceedsMaxLTV & InsufficientPoolLiquidity; tests/test_lending_pool.py (10/10 PASS)"),
    ("Đã đạt", "deployments/sepolia.json (7/7 hợp đồng sống, 4/4 smoke receipts); reports/Quan/screenshots/sepolia_01..07.png"),
    ("Đã đạt", "docs/Hieu/smart_contract_spec.md; Hình 1 & Chương 2 reports/final_report.docx; Slide 4–8"),
    ("Đã đạt", "89/89 FE tests; 9/9 verify_l05_frontend_api.py; L06 Chrome E2E 17/17 tx & Q07 MetaMask"),
    ("Đã đạt", "Q07 3 vòng = 78/78 tx (0 lỗi) & L06 Chrome E2E (0 lỗi <= 1): reports/security_and_demo_checklist.md, reports/Lam/l06_e2e_rehearsal_results.json"),
    ("Đã đạt", "AES-256-GCM + HKDF + nonce 12B; /health custodial_wallet_keys_stored=false; 0 key trong OpenAPI"),
    ("Đã đạt", "Lending Dashboard (APY, gửi, lãi realtime 1s) & Borrowing Console (slider LTV 70%, 3 cấp HF, Gas ETH/USD): l06_01..03.png"),
    ("Đã đạt", "4/4 recursive pin sống Kubo v0.43.2 + Kubo --offline fallback: reports/Quan/q03_q04_ipfs_e2e_validation.md & security_and_demo_checklist.md"),
    ("Đã đạt", "Upload & Retrieve qua CID khớp SHA-256 trên Chrome thật: l06_04_ipfs_pdf_owner_200.png & h04_browser_ui_benchmark.json"),
    ("Đã đạt", "Ma trận RBAC 20/20 HTTP (401/403/200) + ảnh Chrome Lender 403: l06_05_ipfs_pdf_unauthorized_403.png & ipfs_02_private_ciphertext_gateway.png"),
    ("Đã đạt", "Chính chủ Borrower A tải PDF 86.064B HTTP 200 & 'SHA-256 khớp tại trình duyệt': l06_04_ipfs_pdf_owner_200.png"),
    ("Đã đạt", "Triển khai 1 ERC-20 (MyUSDT) + 3 NFT (Collateral, Receipt, Position) trên Local & Sepolia"),
    ("Đã đạt", "Mint DebtToken = 500 khi vay → burn = 0 khi trả/thanh lý: l06_03/07.png & sepolia_06/07.png"),
    ("Đã đạt", "Transfer LendingPositionNFT #2 A → B (57.902 gas), Lender B sở hữu & rút vốn, Lender A bị chặn 403: l06_09_ext_nft_transfer_owner_b.png"),
    ("Đã đạt", "Đã rà soát sạch chính tả tiếng Việt trên reports/final_report.docx, reports/final_presentation.pptx & docs/demo_script.md"),
    ("Cần xác nhận GV", "Cấu trúc chuẩn 6 chương Word + 18 slide PowerPoint; kiểm tra lại trần trang/slide cụ thể của giảng viên lớp IS355.R11 trước khi nộp"),
    ("Đã đạt", "100% Bảng 0a–12 và Hình 1–14b trong final_report.docx & mọi hình/bảng trên 18 slide đều có caption và đánh số"),
    ("Đã đạt", "Bảng 1 (20 thuật ngữ DeFi/LTV/HF/APR/APY/IPFS/RBAC/AES-GCM/NFT) trong final_report.docx & Slide 2"),
    ("Đã đạt", "10 tài liệu tham khảo chính thức (OpenZeppelin, Solidity, EIP, Web3.py, IPFS, NIST, World Bank, Aave) ở cuối báo cáo & Slide 18"),
    ("Đã đạt", "Kiểm chứng tự động 100% text runs: Word min = 14,5 pt (> 14 pt), Slide min = 19,0 pt (> 18 pt)"),
    ("Đã đạt", "Độ tương phản rõ ràng: nền trắng/sáng #FFFFFF/#F8FAFC, chữ #0F172A/#122B50, header Navy chữ trắng #FFFFFF"),
    ("Không áp dụng (Demo trực tiếp)", "Nhóm demo trực tiếp trên máy; nếu quay video dự phòng bắt buộc gắn phụ đề/caption theo mục 5 docs/demo_script.md"),
    ("Đã đạt", "Luồng 1000 → thế chấp → vay 500 → tua 60d trả 508,22 → rút 1008,22: scripts/run_demo_scenario.py & l06_01..08.png"),
    ("Đã đạt", "Oracle giảm 75% (Banner Vàng HF 1,20) → 60% (Banner Đỏ HF 0,96) → Liquidator ký liquidate(): l06_10..12.png"),
    ("Đã đạt", "Mint CollateralReceiptNFT #1 khi khóa tài sản, tất toán mở khóa CollateralNFT #1 khi hết nợ: l06_03/07.png"),
    ("Đã đạt", "Web3.py build unsigned tx; MetaMask ký client: q07_ui_01/08/09 & l06_02_gas_usd_review_modal.png"),
    ("Đã đạt", "APR tính theo block.timestamp không hồi tố, APY chú thích tham khảo; Audit Logs tách rõ SIMULATED vs ON_CHAIN: l06_06.png"),
    ("Đã đạt", "Chuyên đề Unbanked đầy đủ lợi ích, rủi ro, giới hạn over-collateralization & giải pháp Layer 2: Mục 5.3 final_report.docx & Slide 16"),
]


def update_workbook(source_path: Path = DEFAULT_SOURCE, output_path: Path = DEFAULT_OUTPUT) -> dict[str, int]:
    wb = openpyxl.load_workbook(str(source_path))

    ws_tasks = wb["23 cong viec goc"]
    updated_tasks = 0
    for r in range(2, ws_tasks.max_row + 1):
        task_id = str(ws_tasks.cell(r, 1).value or "").strip()
        if task_id in TASK_UPDATES:
            status, link = TASK_UPDATES[task_id]
            ws_tasks.cell(r, 11).value = status
            ws_tasks.cell(r, 12).value = link
            updated_tasks += 1

    ws_rubric = wb["Rubric 50 diem"]
    updated_rubric = 0
    achieved = 0
    for idx, (status, note) in enumerate(RUBRIC_UPDATES):
        row_num = 7 + idx
        ws_rubric.cell(row_num, 7).value = status
        ws_rubric.cell(row_num, 8).value = note
        updated_rubric += 1
        if status == "Đã đạt":
            achieved += 1

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(output_path))
    return {
        "updated_tasks": updated_tasks,
        "updated_rubric_rows": updated_rubric,
        "achieved_count": achieved,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    print(update_workbook(args.source, args.output))
