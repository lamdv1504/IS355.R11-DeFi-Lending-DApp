"""Automated verification tests for L06 deliverables (Word > 14 pt, Slide > 18 pt, E2E JSON, Excel Rubric)."""

from __future__ import annotations

import json
from pathlib import Path

import openpyxl
from docx import Document

from scripts.generate_l06_final_report_docx import audit_docx_font_sizes
from scripts.generate_l06_presentation_pptx import audit_pptx_font_sizes

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_l06_final_report_docx_meets_tc5_typography_and_structure() -> None:
    docx_path = PROJECT_ROOT / "reports" / "final_report.docx"
    assert docx_path.is_file(), "Missing reports/final_report.docx"

    audit = audit_docx_font_sizes(docx_path, min_required_pt=14.0)
    assert audit["strictly_above_14pt"] is True, f"Word font violations: {audit['violations']}"
    assert audit["min_font_pt"] is not None and audit["min_font_pt"] > 14.0
    assert audit["total_text_runs_checked"] >= 500

    doc = Document(str(docx_path))
    full_text = "\n".join(p.text for p in doc.paragraphs)
    for required_section in (
        "DANH MỤC CHỮ VIẾT TẮT",
        "CHƯƠNG 1.",
        "CHƯƠNG 2.",
        "CHƯƠNG 3.",
        "CHƯƠNG 4.",
        "CHƯƠNG 5.",
        "CHƯƠNG 6.",
        "TÀI LIỆU THAM KHẢO",
        "Unbanked",
        "Sepolia",
        "AES-256-GCM",
    ):
        assert required_section in full_text, f"Missing required section/topic in Word report: {required_section}"
    assert len(doc.tables) >= 12
    assert len(doc.inline_shapes) >= 12


def test_l06_presentation_pptx_meets_tc5_typography_and_slide_count() -> None:
    pptx_path = PROJECT_ROOT / "reports" / "final_presentation.pptx"
    assert pptx_path.is_file(), "Missing reports/final_presentation.pptx"

    audit = audit_pptx_font_sizes(pptx_path, min_required_pt=18.0)
    assert audit["strictly_above_18pt"] is True, f"Slide font violations: {audit['violations']}"
    assert audit["min_font_pt"] is not None and audit["min_font_pt"] > 18.0
    assert audit["slide_count"] == 18


def test_l06_demo_script_covers_4_members_and_full_scenarios() -> None:
    script_path = PROJECT_ROOT / "docs" / "demo_script.md"
    assert script_path.is_file(), "Missing docs/demo_script.md"
    content = script_path.read_text(encoding="utf-8")
    for keyword in ("Hùng", "Hiếu", "Quân", "Lâm", "Bước 1", "Bước 2", "Bước 3", "Bước 4", "LendingPositionNFT", "liquidate", "Sepolia"):
        assert keyword in content, f"Missing '{keyword}' in docs/demo_script.md"


def test_l06_e2e_rehearsal_results_and_all_screenshots_exist() -> None:
    results_path = PROJECT_ROOT / "reports" / "Lam" / "l06_e2e_rehearsal_results.json"
    assert results_path.is_file()
    data = json.loads(results_path.read_text(encoding="utf-8"))

    assert data["total_ui_transactions_signed"] >= 10
    assert data["succeeded_transactions"] == data["total_ui_transactions_signed"]
    assert data["failed_transactions"] == 0
    assert data["unexpected_errors_count"] == 0
    assert len(data["screenshots"]) == 12

    screenshots_dir = PROJECT_ROOT / "reports" / "Lam" / "screenshots"
    assert (screenshots_dir / "l06_00_system_architecture.png").is_file()
    for fname in data["screenshots"]:
        assert (screenshots_dir / fname).is_file(), f"Missing screenshot {fname}"

    final_state = data["final_onchain_state"]
    assert final_state["collateral_nft_1_returned_to_borrower_a"] is True
    assert final_state["collateral_nft_2_seized_by_liquidator"] is True
    assert final_state["position_nft_2_transferred_to_lender_b"] is True
    assert final_state["borrower_a_debt_token_wad"] == "0"
    assert final_state["borrower_b_debt_token_wad"] == "0"


def test_l06_rubric_excel_workbook_populated_honestly() -> None:
    xlsx_path = PROJECT_ROOT / "reports" / "Ke_hoach_Blockchain_L06_Checked.xlsx"
    assert xlsx_path.is_file()
    wb = openpyxl.load_workbook(str(xlsx_path), data_only=False)

    ws_tasks = wb["23 cong viec goc"]
    completed_tasks = sum(
        1 for r in range(2, 25) if str(ws_tasks.cell(r, 11).value or "").strip() == "Hoàn thành"
    )
    assert completed_tasks == 23

    ws_rubric = wb["Rubric 50 diem"]
    statuses = [str(ws_rubric.cell(r, 7).value or "").strip() for r in range(7, 36)]
    assert len(statuses) == 29
    assert all(s and s != "Chưa kiểm thử" for s in statuses)
    assert statuses.count("Đã đạt") == 27
