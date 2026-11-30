"""Generate the L06 Presentation Slide Deck (`reports/final_presentation.pptx`).

Strictly enforces Rubric TC5 (10 points) formatting requirements:
  - EVERY SINGLE text run across all slides, tables, captions, and footers is strictly > 18 pt
    (minimum 19 pt everywhere; body 19-20 pt, table cells 19 pt, headings 28-38 pt).
  - High-contrast 16:9 widescreen palette (Light #F8FAFC with #0F172A/#122B50 text; Navy #122B50
    headers/cover with #FFFFFF text).
  - Numbered captions on EVERY figure and table, abbreviations slide, 4-member speaker assignment,
    embedded real charts/Sepolia/IPFS/MetaMask/L06 Chrome E2E screenshots, and References slide.
  - Built-in automated typography audit asserting `min_font_pt > 18.0`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Sequence

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PPTX = PROJECT_ROOT / "reports" / "final_presentation.pptx"

NAVY = RGBColor(0x12, 0x2B, 0x50)
BLUE = RGBColor(0x1D, 0x4E, 0xD8)
TEAL = RGBColor(0x0F, 0x76, 0x6E)
AMBER = RGBColor(0xB4, 0x53, 0x09)
RED = RGBColor(0xB9, 0x1C, 0x1C)
SLATE_BG = RGBColor(0xF8, 0xFA, 0xFC)
CARD_BG = RGBColor(0xFF, 0xFF, 0xFF)
ROW_ALT = RGBColor(0xEE, 0xF2, 0xF6)
BORDER = RGBColor(0xCB, 0xD5, 0xE1)
TEXT_DARK = RGBColor(0x0F, 0x17, 0x2A)
TEXT_MUTED = RGBColor(0x33, 0x41, 0x55)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
LIGHT_CYAN = RGBColor(0xBF, 0xDB, 0xFE)

FONT_NAME = "Arial"


def _set_run(run: Any, text: str, *, size_pt: float = 19.0, bold: bool = False, italic: bool = False, color: RGBColor = TEXT_DARK) -> None:
    assert size_pt > 18.0, f"Rubric TC5 violation: Slide font {size_pt}pt must be strictly > 18 pt!"
    run.text = text
    run.font.name = FONT_NAME
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color


def _set_bg(slide: Any, color: RGBColor) -> None:
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = color


def _add_rect(slide: Any, left: float, top: float, width: float, height: float, fill_color: RGBColor, border_color: RGBColor | None = None) -> Any:
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    if border_color is not None:
        shape.line.color.rgb = border_color
        shape.line.width = Pt(1.2)
    else:
        shape.line.fill.background()
    return shape


def _add_textbox(slide: Any, left: float, top: float, width: float, height: float, text: str, *, size_pt: float = 19.0, bold: bool = False, italic: bool = False, color: RGBColor = TEXT_DARK, align: Any = PP_ALIGN.LEFT) -> Any:
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.06)
    tf.margin_right = Inches(0.06)
    tf.margin_top = Inches(0.04)
    tf.margin_bottom = Inches(0.04)
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    _set_run(r, text, size_pt=size_pt, bold=bold, italic=italic, color=color)
    return tb


def _add_bullets(slide: Any, left: float, top: float, width: float, height: float, items: Sequence[tuple[str, str]], *, size_pt: float = 19.5, space_after_pt: float = 9.0) -> Any:
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.06)
    tf.margin_right = Inches(0.06)
    tf.margin_top = Inches(0.04)
    tf.margin_bottom = Inches(0.04)
    for idx, (lead, body) in enumerate(items):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.LEFT
        p.space_after = Pt(space_after_pt)
        r0 = p.add_run()
        _set_run(r0, "• ", size_pt=size_pt, bold=True, color=BLUE)
        if lead:
            r1 = p.add_run()
            _set_run(r1, lead, size_pt=size_pt, bold=True, color=NAVY)
        if body:
            r2 = p.add_run()
            _set_run(r2, body, size_pt=size_pt, bold=False, color=TEXT_DARK)
    return tb


def _add_chrome(slide: Any, title: str, speaker: str, slide_num: int, total_slides: int) -> None:
    _set_bg(slide, SLATE_BG)
    # Top navy header bar
    _add_rect(slide, 0, 0, 13.333, 1.02, NAVY)
    _add_textbox(slide, 0.45, 0.14, 10.6, 0.72, title, size_pt=25.0, bold=True, color=WHITE)
    # Speaker tag
    _add_rect(slide, 11.15, 0.22, 1.8, 0.56, BLUE)
    _add_textbox(slide, 11.15, 0.26, 1.8, 0.48, speaker, size_pt=19.0, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
    # Bottom footer bar
    _add_rect(slide, 0, 7.02, 13.333, 0.48, RGBColor(0xE2, 0xE8, 0xF0))
    _add_textbox(slide, 0.45, 7.04, 9.6, 0.42, "IS355.R11 — DeFi Lending DApp (Hùng • Hiếu • Quân • Lâm)", size_pt=19.0, color=TEXT_MUTED)
    _add_textbox(slide, 11.2, 7.04, 1.75, 0.42, f"{slide_num} / {total_slides}", size_pt=19.0, bold=True, color=NAVY, align=PP_ALIGN.RIGHT)


def _add_table(slide: Any, left: float, top: float, width: float, height: float, caption: str, headers: Sequence[str], rows: Sequence[Sequence[str]], *, col_widths: Sequence[float] | None = None, font_pt: float = 19.0) -> None:
    _add_textbox(slide, left, top, width, 0.42, caption, size_pt=19.0, bold=True, italic=True, color=NAVY)
    tbl_shape = slide.shapes.add_table(1 + len(rows), len(headers), Inches(left), Inches(top + 0.44), Inches(width), Inches(height - 0.44))
    tbl = tbl_shape.table
    if col_widths:
        for i, w in enumerate(col_widths):
            tbl.columns[i].width = Inches(w)

    for c_idx, h_text in enumerate(headers):
        cell = tbl.cell(0, c_idx)
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = cell.text_frame.paragraphs[0]
        p.alignment = PP_ALIGN.LEFT
        r = p.add_run()
        _set_run(r, h_text, size_pt=font_pt, bold=True, color=WHITE)

    for r_idx, row in enumerate(rows):
        bg = ROW_ALT if r_idx % 2 == 1 else CARD_BG
        for c_idx, val in enumerate(row):
            cell = tbl.cell(r_idx + 1, c_idx)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT
            r = p.add_run()
            _set_run(r, str(val), size_pt=font_pt, bold=(c_idx == 0), color=TEXT_DARK)


def _add_picture_card(slide: Any, img_path: Path, left: float, top: float, width: float, height: float, caption: str) -> None:
    if not img_path.is_file():
        raise FileNotFoundError(f"Slide image not found: {img_path}")
    _add_rect(slide, left, top, width, height, CARD_BG, BORDER)
    from PIL import Image
    with Image.open(img_path) as im:
        iw, ih = im.size
    avail_w = width - 0.16
    avail_h = height - 0.62
    scale = min(avail_w / iw, avail_h / ih)
    pic_w, pic_h = iw * scale, ih * scale
    pic_x = left + (width - pic_w) / 2.0
    pic_y = top + 0.08 + (avail_h - pic_h) / 2.0
    slide.shapes.add_picture(str(img_path), Inches(pic_x), Inches(pic_y), width=Inches(pic_w), height=Inches(pic_h))
    _add_textbox(slide, left + 0.08, top + height - 0.50, width - 0.16, 0.46, caption, size_pt=19.0, italic=True, color=TEXT_MUTED, align=PP_ALIGN.CENTER)


def audit_pptx_font_sizes(pptx_path: Path, min_required_pt: float = 18.0) -> dict[str, Any]:
    prs = Presentation(str(pptx_path))
    sizes: list[float] = []
    violations: list[str] = []

    def check_tf(tf: Any, loc: str) -> None:
        for p in tf.paragraphs:
            for r in p.runs:
                if not r.text.strip():
                    continue
                pt = r.font.size.pt if r.font.size is not None else None
                if pt is None:
                    violations.append(f"{loc}: unset font size on '{r.text[:35]}'")
                else:
                    sizes.append(pt)
                    if pt <= min_required_pt:
                        violations.append(f"{loc}: {pt}pt <= {min_required_pt}pt on '{r.text[:35]}'")

    for s_idx, slide in enumerate(prs.slides, 1):
        for sh_idx, shape in enumerate(slide.shapes):
            if shape.has_text_frame:
                check_tf(shape.text_frame, f"slide[{s_idx}].shape[{sh_idx}]")
            if shape.has_table:
                for r_i, row in enumerate(shape.table.rows):
                    for c_i, cell in enumerate(row.cells):
                        check_tf(cell.text_frame, f"slide[{s_idx}].tbl[{r_i},{c_i}]")

    return {
        "slide_count": len(prs.slides),
        "total_text_runs_checked": len(sizes),
        "min_font_pt": min(sizes) if sizes else None,
        "max_font_pt": max(sizes) if sizes else None,
        "strictly_above_18pt": len(violations) == 0 and bool(sizes),
        "violations_count": len(violations),
        "violations": violations[:20],
    }


def build_presentation() -> dict[str, Any]:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]
    total_slides = 18

    # =========================================================================
    # SLIDE 1: COVER (Hùng)
    # =========================================================================
    s1 = prs.slides.add_slide(blank)
    _set_bg(s1, NAVY)
    _add_rect(s1, 0, 0, 0.35, 7.5, BLUE)
    _add_textbox(s1, 0.85, 0.55, 11.8, 0.55, "ĐẠI HỌC QUỐC GIA TP.HCM — TRƯỜNG ĐẠI HỌC CÔNG NGHỆ THÔNG TIN", size_pt=20.0, bold=True, color=LIGHT_CYAN)
    _add_textbox(s1, 0.85, 1.12, 11.8, 0.50, "ĐỒ ÁN MÔN HỌC: CÔNG NGHỆ BLOCKCHAIN & ỨNG DỤNG (IS355.R11)", size_pt=21.0, bold=True, color=WHITE)
    _add_rect(s1, 0.85, 1.82, 11.6, 2.25, RGBColor(0x1E, 0x3A, 0x8A), LIGHT_CYAN)
    _add_textbox(s1, 1.15, 2.02, 11.0, 1.15, "BÀI TẬP 10: HỆ THỐNG TÍN DỤNG &\nCHO VAY PHI TẬP TRUNG (DEFI LENDING DAPP)", size_pt=32.0, bold=True, color=WHITE)
    _add_textbox(s1, 1.15, 3.28, 11.0, 0.65, "Smart Contract (Sepolia & Hardhat)  •  Web3.py + MetaMask Non-Custodial  •  IPFS AES-256-GCM + RBAC", size_pt=19.5, italic=True, color=LIGHT_CYAN)
    _add_textbox(s1, 0.85, 4.55, 11.6, 1.5, "Nhóm thực hiện (4 thành viên — 23 công việc gốc):\n•  Hùng (Token/NFT, IPFS Core, Benchmark & Unbanked)     •  Hiếu (Smart Contract lõi & Liquidation)\n•  Quân (Sepolia, Web3.py, PDF/IPFS RBAC & Bảo mật)        •  Lâm (Giao diện 4 phân hệ, MetaMask & E2E)", size_pt=20.0, color=WHITE)
    _add_textbox(s1, 0.85, 6.45, 11.6, 0.5, "TP. Hồ Chí Minh — Tháng 11/2026   |   Đối chiếu đủ 5 Tiêu chí Rubric (50 điểm)", size_pt=19.5, italic=True, color=LIGHT_CYAN)

    # =========================================================================
    # SLIDE 2: BẢNG CHỮ VIẾT TẮT (Hùng)
    # =========================================================================
    s2 = prs.slides.add_slide(blank)
    _add_chrome(s2, "Danh mục Chữ viết tắt Trọng tâm (TC5)", "Hùng", 2, total_slides)
    _add_table(
        s2, 0.45, 1.18, 12.43, 5.65,
        "Bảng 1: Các thuật ngữ viết tắt sử dụng xuyên suốt báo cáo và buổi trình diễn",
        ["Ký hiệu", "Thuật ngữ đầy đủ", "Ý nghĩa trong hệ thống DeFi Lending"],
        [
            ["LTV / HF", "Loan-to-Value / Health Factor", "Trần vay <= 70% tài sản thế chấp; thanh lý khi HF < 1,0 (ngưỡng 80%)."],
            ["APR / APY", "Annual Percentage Rate / Yield", "APR: lãi đơn tính theo block.timestamp; APY: lãi kép quy đổi ngày tham khảo."],
            ["WAD / BPS", "10^18 Fixed-Point / Basis Points", "Chuẩn số học 18 thập phân (1e18) và tỷ lệ cơ bản (10.000 BPS = 100%)."],
            ["ERC-20 / 721", "Fungible Token / Non-Fungible Token", "MyUSDT & DebtToken (ERC-20); Collateral, Receipt & Position NFT (ERC-721)."],
            ["IPFS / CID", "InterPlanetary File System / Content ID", "Lưu trữ phân tán bất biến 3 hồ sơ bằng mã định danh nội dung CIDv1."],
            ["AES-256-GCM", "Authenticated Encryption (AEAD)", "Mã hóa hồ sơ riêng tư (khóa 256-bit, nonce 96-bit, HKDF, AAD)."],
            ["RBAC / EIP-191", "Role-Based Access Control / personal_sign", "Xác thực chữ ký ví không tốn gas và kiểm tra quyền 401/403 tại Backend."],
        ],
        col_widths=[2.2, 4.3, 5.93],
        font_pt=19.0,
    )

    # =========================================================================
    # SLIDE 3: BỐI CẢNH & PHÂN CÔNG 23 CÔNG VIỆC (Hùng)
    # =========================================================================
    s3 = prs.slides.add_slide(blank)
    _add_chrome(s3, "Bối cảnh Bài toán & Phân công 23 Công việc (4 Thành viên)", "Hùng", 3, total_slides)
    _add_bullets(s3, 0.45, 1.18, 12.43, 1.65, [
        ("Bài toán thực tiễn: ", "1,4 tỷ người trưởng thành toàn cầu chưa có tài khoản ngân hàng (World Bank Global Findex); vay truyền thống đòi sao kê, CIC và mất 5–14 ngày."),
        ("Giải pháp DeFi Lending: ", "Số hóa tài sản thế chấp thành CollateralNFT, giải ngân MyUSDT 24/7 minh bạch qua Smart Contract kèm hợp đồng PDF mã hóa trên IPFS."),
    ], size_pt=19.5)
    _add_table(
        s3, 0.45, 2.95, 12.43, 3.85,
        "Bảng 2: Phân công dây chuyền 23 công việc gốc gắn với 5 Tiêu chí Rubric (50 điểm)",
        ["Thành viên", "Công việc", "Đầu ra chính đã kiểm chứng"],
        [
            ["Hùng", "H01–H04 (4 việc)", "MyUSDT, 3 NFT + DebtToken, IPFS Client/RBAC, Benchmark Gas/IPFS & Unbanked."],
            ["Hiếu", "HI01–HI06 (6 việc)", "Công thức APR/APY/HF, LendingPool, LTV 70%, PriceOracle, 119 Hardhat tests."],
            ["Quân", "Q01–Q07 (7 việc)", "Sepolia Testnet (7 contract + 4 tx), Web3.py, PDF/Credit/Audit, FastAPI RBAC & Q07."],
            ["Lâm", "L01–L06 (6 việc)", "Wireframe, 4 màn hình Next.js, MetaMask Live, Chrome E2E, Báo cáo & Slide."],
        ],
        col_widths=[1.9, 2.5, 8.03],
        font_pt=19.0,
    )

    # =========================================================================
    # SLIDE 4: KIẾN TRÚC TỔNG THỂ (Hùng)
    # =========================================================================
    s4 = prs.slides.add_slide(blank)
    _add_chrome(s4, "Kiến trúc Tổng thể 4 Tầng Hệ thống (TC1 – TC4)", "Hùng", 4, total_slides)
    _add_picture_card(
        s4,
        PROJECT_ROOT / "reports/Lam/screenshots/l06_00_system_architecture.png",
        0.45, 1.15, 12.43, 5.75,
        "Hình 1: Luồng tương tác 4 tầng — Next.js + MetaMask ↔ FastAPI/Web3.py ↔ IPFS AES-256-GCM ↔ 7 Smart Contracts.",
    )

    # =========================================================================
    # SLIDE 5: TOKEN ERC-20 & 3 NFT (Hùng — TC4)
    # =========================================================================
    s5 = prs.slides.add_slide(blank)
    _add_chrome(s5, "Hệ sinh thái Token ERC-20 & 3 NFT Tách biệt (TC4)", "Hùng", 5, total_slides)
    _add_table(
        s5, 0.45, 1.18, 12.43, 4.45,
        "Bảng 3: Phân tách vai trò ERC-20 và 3 ERC-721 đáp ứng đủ 2 nghiệp vụ bắt buộc TC4",
        ["Hợp đồng", "Chuẩn", "Vai trò & Quy tắc kiểm soát quyền (onlyPool)"],
        [
            ["MyUSDT.sol", "ERC-20", "Stablecoin 18 decimals; faucet() tối đa 1.000/lần cho Demo."],
            ["DebtToken.sol", "ERC-20 (Khóa)", "Nghiệp vụ 1: Chỉ LendingPool mint() khi vay & burn() khi trả/thanh lý."],
            ["CollateralNFT.sol", "ERC-721", "Tài sản thực số hóa kèm định giá valuation() theo chuẩn WAD."],
            ["CollateralReceiptNFT", "ERC-721 (Khóa)", "Biên nhận thế chấp mint khi khóa tài sản, tất toán khi hết nợ."],
            ["LendingPositionNFT", "ERC-721 (Transfer)", "Nghiệp vụ 2: Chuyển nhượng A → B (57.902 gas), đổi chủ quyền rút gốc + lãi."],
        ],
        col_widths=[3.1, 2.4, 6.93],
        font_pt=19.0,
    )
    _add_rect(s5, 0.45, 5.82, 12.43, 1.0, RGBColor(0xEF, 0xF6, 0xFF), BLUE)
    _add_textbox(s5, 0.65, 5.95, 12.0, 0.78, "Kiểm chứng TC4: Người dùng thường không thể tự mint DebtToken/ReceiptNFT; chuyển PositionNFT từ Lender A sang B làm Lender A bị chặn 403 NotPositionOwner và chỉ Lender B được rút vốn.", size_pt=19.0, bold=True, color=NAVY)

    # =========================================================================
    # SLIDE 6: SMART CONTRACT LÕI & 2 RÀNG BUỘC (Hiếu — TC1)
    # =========================================================================
    s6 = prs.slides.add_slide(blank)
    _add_chrome(s6, "Smart Contract LendingPool: 3 Nghiệp vụ & 2 Ràng buộc (TC1)", "Hiếu", 6, total_slides)
    _add_rect(s6, 0.45, 1.22, 6.05, 5.55, CARD_BG, BORDER)
    _add_rect(s6, 0.45, 1.22, 6.05, 0.65, NAVY)
    _add_textbox(s6, 0.65, 1.30, 5.65, 0.50, "3 Nghiệp vụ Cốt lõi (TC1)", size_pt=21.0, bold=True, color=WHITE)
    _add_bullets(s6, 0.62, 2.02, 5.75, 4.6, [
        ("depositCollateral(): ", "Khóa CollateralNFT hoặc ERC-20 vào LendingPool; tự động mint CollateralReceiptNFT biên nhận."),
        ("borrow(amount, cid): ", "Kiểm tra LTV <= 70%, lưu IPFS agreementCid on-chain, mint DebtToken và giải ngân MyUSDT."),
        ("repay(amount): ", "Tính gốc + lãi theo timestamp, trả lãi trước gốc, burn DebtToken và hoàn trả tài sản thế chấp khi nợ = 0."),
    ], size_pt=19.5, space_after_pt=14.0)

    _add_rect(s6, 6.83, 1.22, 6.05, 5.55, CARD_BG, BORDER)
    _add_rect(s6, 6.83, 1.22, 6.05, 0.65, TEAL)
    _add_textbox(s6, 7.03, 1.30, 5.65, 0.50, "2 Ràng buộc An toàn Vốn (TC1)", size_pt=21.0, bold=True, color=WHITE)
    _add_bullets(s6, 7.00, 2.02, 5.75, 4.6, [
        ("Ràng buộc 1 — LTV <= 70%: ", "MaxBorrow = (Collateral × 7000) / 10000. Vay 750 trên tài sản 1.000 bị revert ExceedsMaxLTV."),
        ("Ràng buộc 2 — Thanh khoản rỗi: ", "Available = MyUSDT.balanceOf(Pool) - reserved. Rút 800 khi Pool còn 500 rỗi bị chặn InsufficientPoolLiquidity."),
        ("An toàn kỹ thuật: ", "OpenZeppelin ReentrancyGuard, Solidity 0.8.24 chống tràn số & Custom Errors dịch tiếng Việt."),
    ], size_pt=19.5, space_after_pt=14.0)

    # =========================================================================
    # SLIDE 7: LÃI SUẤT TIMESTAMP, HEALTH FACTOR & LIQUIDATION (Hiếu)
    # =========================================================================
    s7 = prs.slides.add_slide(blank)
    _add_chrome(s7, "Lãi suất Timestamp (APR/APY), Health Factor & Thanh lý", "Hiếu", 7, total_slides)
    _add_bullets(s7, 0.45, 1.18, 12.43, 2.35, [
        ("Lãi đơn APR không hồi tố: ", "Interest = Math.mulDiv(Principal, aprBps × Δt, 31.536.000 × 10.000). Chốt index trước mỗi biến động thanh khoản; APY ghép ngày chỉ để tham khảo."),
        ("Health Factor chuẩn WAD (1e18): ", "HF_WAD = (Collateral × 8000 × 1e18) / (TotalDebt × 10000). Khi TotalDebt = 0 thì HF = ∞."),
        ("Thanh lý chủ động: ", "Giá giảm KHÔNG tự thanh lý — chỉ khi HF < 1,0 và Liquidator ký liquidate() mới thu nợ + nhận tài sản kèm thưởng 5%."),
    ], size_pt=19.0, space_after_pt=8.0)
    _add_table(
        s7, 0.45, 3.65, 12.43, 3.15,
        "Bảng 4: Đối chiếu các ngưỡng cảnh báo Health Factor và quyền gọi liquidate()",
        ["Kịch bản", "Tài sản / Nợ", "HF_WAD", "Cấp cảnh báo UI", "Cho phép liquidate()?"],
        [
            ["Demo chuẩn (LTV 50%)", "1.000 / 500", "1,60", "Xanh lá (An toàn)", "KHÔNG (revert)"],
            ["Giảm giá -25% (Oracle 75%)", "750 / 500", "1,20", "Vàng/Cam (Cảnh báo)", "KHÔNG (revert)"],
            ["Biên chính xác HF = 1,0", "1.000 / 800", "1,00", "Vàng/Cam (Sát ngưỡng)", "KHÔNG (revert)"],
            ["Giảm giá -40% (Oracle 60%)", "600 / 500", "0,96", "Đỏ (Liquidation Active)", "CÓ (Thưởng +5%)"],
        ],
        col_widths=[3.4, 2.1, 1.5, 3.0, 2.43],
        font_pt=19.0,
    )

    # =========================================================================
    # SLIDE 8: KIỂM THỬ TỰ ĐỘNG SMART CONTRACT & KỊCH BẢN 4 BƯỚC (Hiếu)
    # =========================================================================
    s8 = prs.slides.add_slide(blank)
    _add_chrome(s8, "Kiểm thử Tự động Smart Contract & Kịch bản Chuẩn 4 Bước", "Hiếu", 8, total_slides)
    _add_table(
        s8, 0.45, 1.18, 12.43, 3.15,
        "Bảng 5: Kết quả thực thi toàn bộ bộ kiểm thử tự động trên nhánh chính",
        ["Bộ kiểm thử", "Phạm vi kiểm chứng", "Kết quả"],
        [
            ["Hardhat Solidity Tests (HI01–HI05, H01–H02)", "LTV, lãi nhiều kỳ, biên HF = 1,0, quyền onlyPool/Oracle, thanh lý", "119 / 119 PASS"],
            ["Pytest Backend & RBAC (Q02–Q07, H03–H04, M2)", "Web3.py, Sepolia chunked/EIP-4444, AES-GCM, CORS, 401/403", "84 / 84 PASS"],
            ["Frontend Unit + L05 API Smoke", "Công thức WAD/HF, luồng ký ví, chặn demo Sepolia, 9 Q05 HTTP", "89/89 & 9/9 PASS"],
            ["Diễn tập 3 vòng Q07 + Chrome E2E L06", "78/78 tx tự động + 17/17 tx qua UI Chrome thật, reset 0,53s", "0 lỗi (<= 1 PASS)"],
        ],
        col_widths=[4.8, 5.23, 2.4],
        font_pt=19.0,
    )
    _add_rect(s8, 0.45, 4.62, 12.43, 2.15, CARD_BG, BLUE)
    _add_textbox(s8, 0.65, 4.74, 12.0, 0.46, "Luồng Demo Chuẩn 4 Bước (100% On-chain — Không hardcode số liệu):", size_pt=20.0, bold=True, color=NAVY)
    _add_textbox(
        s8, 0.65, 5.22, 12.0, 1.45,
        "Bước 1: Lender A nạp 1.000 MyUSDT (PositionNFT #1)   →   Bước 2: Borrower A thế chấp CollateralNFT #1 & vay 500 MyUSDT (sinh PDF CID, DebtToken 500)\n"
        "Bước 3: Tua +60 ngày (lãi nhảy ~508,22 MyUSDT), Borrower trả đủ mở khóa NFT #1   →   Bước 4: Lender A rút 1.008,22 MyUSDT gốc + lãi!",
        size_pt=19.0, color=TEXT_DARK,
    )

    # =========================================================================
    # SLIDE 9: SEPOLIA TESTNET THẬT (Quân — TC1 BẮT BUỘC)
    # =========================================================================
    s9 = prs.slides.add_slide(blank)
    _add_chrome(s9, "Minh chứng Triển khai & Kiểm thử Sống trên Sepolia (TC1)", "Quân", 9, total_slides)
    _add_picture_card(
        s9, PROJECT_ROOT / "reports/Quan/screenshots/sepolia_01_lending_pool_contract.png",
        0.45, 1.18, 6.05, 4.35, "Hình 2: LendingPool (0x2BC0...a0c1) sống trên Sepolia."
    )
    _add_picture_card(
        s9, PROJECT_ROOT / "reports/Quan/screenshots/sepolia_06_tx_borrow.png",
        6.83, 1.18, 6.05, 4.35, "Hình 3: Smoke-test borrow() block 12224611 (Success)."
    )
    _add_rect(s9, 0.45, 5.68, 12.43, 1.18, CARD_BG, TEAL)
    _add_textbox(
        s9, 0.65, 5.76, 12.0, 1.02,
        "• 7/7 hợp đồng (MyUSDT, 3 NFT, DebtToken, LendingPool, PriceOracle) triển khai sống trên Sepolia (Chain ID 11155111) kèm 4/4 smoke receipts thành công.\n"
        "• Đã khắc phục lỗi RPC miễn phí (>10.000 block & EIP-4444): 4/4 endpoint trả HTTP 200 và khôi phục Credit Report Sepolia (credit_score = 760).",
        size_pt=19.0, color=TEXT_DARK,
    )

    # =========================================================================
    # SLIDE 10: IPFS 3 NHÓM DỮ LIỆU, AES-256-GCM & RBAC (Quân — TC3)
    # =========================================================================
    s10 = prs.slides.add_slide(blank)
    _add_chrome(s10, "Lưu trữ IPFS (3 Nhóm), Mã hóa AES-256-GCM & RBAC (TC3)", "Quân", 10, total_slides)
    _add_bullets(s10, 0.45, 1.18, 6.1, 5.6, [
        ("3 nhóm dữ liệu chuẩn TC3: ", "Loan Agreement PDF (PRIVATE), Credit Report JSON thang 300–850 (PRIVATE), Audit Logs JSON/CSV (PUBLIC, gắn nhãn SIMULATED/ON_CHAIN)."),
        ("Mã hóa AES-256-GCM: ", "HKDF-SHA256 dẫn xuất khóa riêng mỗi tài liệu + nonce 96-bit + AAD chủ ví. Khóa chủ giữ tuyệt đối tại Backend."),
        ("Ma trận RBAC 20/20 PASS: ", "Guest → 401; ví lạ / Lender truy xuất hồ sơ Borrower → 403; Chính chủ & Admin → 200 kèm header X-Content-SHA256."),
        ("Pin sống & dự phòng: ", "4/4 recursive pin trên IPFS Kubo v0.43.2 và tự động fallback Kubo --offline (9–29 ms) → local_store."),
    ], size_pt=19.0, space_after_pt=10.0)
    _add_picture_card(
        s10, PROJECT_ROOT / "reports/Quan/screenshots/ipfs_02_private_ciphertext_gateway.png",
        6.78, 1.18, 6.1, 5.6,
        "Hình 4: Mở CID trên Kubo Gateway chỉ thấy bản mã AES-256-GCM (không lộ '%PDF-' hay khóa)."
    )

    # =========================================================================
    # SLIDE 11: BẢO MẬT NON-CUSTODIAL & METAMASK THẬT (Quân — Q07)
    # =========================================================================
    s11 = prs.slides.add_slide(blank)
    _add_chrome(s11, "Bảo mật Non-Custodial, MetaMask Gas & Xử lý Ngoại lệ (Q07)", "Quân", 11, total_slides)
    _add_picture_card(
        s11, PROJECT_ROOT / "reports/Quan/screenshots/q07_ui_08_metamask_approve_gas_popup.png",
        0.45, 1.18, 6.05, 4.35, "Hình 5: Popup MetaMask thật hiển thị giới hạn & Phí Gas."
    )
    _add_picture_card(
        s11, PROJECT_ROOT / "reports/Quan/screenshots/q07_ui_09_metamask_reject_ui_toast.png",
        6.83, 1.18, 6.05, 4.35, "Hình 6: Bấm Hủy (Reject) → UI báo thân thiện, không crash."
    )
    _add_rect(s11, 0.45, 5.68, 12.43, 1.18, CARD_BG, NAVY)
    _add_textbox(
        s11, 0.65, 5.76, 12.0, 1.02,
        "• Không lưu khóa ví: GET /health xác nhận custodial_wallet_keys_stored = false; 0 trường private_key/mnemonic trong OpenAPI.\n"
        "• 7/7 ca ngoại lệ PASS: Vay 75% LTV (400), rút vượt thanh khoản (409), thiếu số dư, Reject/Out-of-Gas, chặn tua giờ/Oracle trên Sepolia (403).",
        size_pt=19.0, color=TEXT_DARK,
    )

    # =========================================================================
    # SLIDE 12: DEMO BƯỚC 1 & 2 — LENDING & BORROWING LIVE (Lâm — TC2)
    # =========================================================================
    s12 = prs.slides.add_slide(blank)
    _add_chrome(s12, "Demo Trực tiếp Bước 1 & 2: Lending & Borrowing Live (TC2)", "Lâm", 12, total_slides)
    _add_picture_card(
        s12, PROJECT_ROOT / "reports/Lam/screenshots/l06_01_step1_lender_deposit_1000.png",
        0.45, 1.18, 6.05, 4.45, "Hình 7: Bước 1 — Nạp 1.000 MyUSDT, PositionNFT #1 & lãi realtime."
    )
    _add_picture_card(
        s12, PROJECT_ROOT / "reports/Lam/screenshots/l06_03_step2_borrower_borrow_500.png",
        6.83, 1.18, 6.05, 4.45, "Hình 8: Bước 2 — Vay 500 MyUSDT, HF 1,60 Xanh, DebtToken 500."
    )
    _add_textbox(
        s12, 0.45, 5.80, 12.43, 1.05,
        "Chế độ Live kết nối trực tiếp Hardhat 31337: hiển thị đầy đủ Supply APY/APR, bộ đếm lãi nhảy mỗi giây, thanh trượt khóa trần LTV 70%, số dư DebtToken, CollateralReceiptNFT #1 và CID Loan Agreement on-chain.",
        size_pt=19.0, bold=True, color=NAVY,
    )

    # =========================================================================
    # SLIDE 13: GAS USD PREVIEW & RBAC PDF 200 / 403 (Lâm — TC2 & TC3)
    # =========================================================================
    s13 = prs.slides.add_slide(blank)
    _add_chrome(s13, "Truy xuất PDF IPFS Chính chủ (200) vs. Chặn RBAC (403)", "Lâm", 13, total_slides)
    _add_picture_card(
        s13, PROJECT_ROOT / "reports/Lam/screenshots/l06_04_ipfs_pdf_owner_200.png",
        0.45, 1.18, 6.05, 4.45, "Hình 9: Borrower A (chính chủ) tải PDF 200, SHA-256 khớp trình duyệt."
    )
    _add_picture_card(
        s13, PROJECT_ROOT / "reports/Lam/screenshots/l06_05_ipfs_pdf_unauthorized_403.png",
        6.83, 1.18, 6.05, 4.45, "Hình 10: Lender A dán cùng CID bị chặn 403 'Không có quyền truy cập'."
    )
    _add_textbox(
        s13, 0.45, 5.80, 12.43, 1.05,
        "Kiểm chứng trên Google Chrome 158 thật: Header CORS X-Content-SHA256 giúp trình duyệt tự băm Web Crypto xác minh nguyên vẹn tệp PDF 86.064 byte; ví trái quyền bị Backend từ chối trong ~20,3 ms.",
        size_pt=19.0, bold=True, color=NAVY,
    )

    # =========================================================================
    # SLIDE 14: DEMO BƯỚC 3-4, TRANSFER NFT & THANH LÝ (Lâm — TC4 & 9+)
    # =========================================================================
    s14 = prs.slides.add_slide(blank)
    _add_chrome(s14, "Kịch bản Mở rộng: Transfer PositionNFT & Thanh lý HF < 1,0", "Lâm", 14, total_slides)
    _add_picture_card(
        s14, PROJECT_ROOT / "reports/Lam/screenshots/l06_09_ext_nft_transfer_owner_b.png",
        0.45, 1.18, 6.05, 4.45, "Hình 11: Lender B nhận LendingPositionNFT #2 & quyền rút vốn."
    )
    _add_picture_card(
        s14, PROJECT_ROOT / "reports/Lam/screenshots/l06_11_ext_hf_danger_liquidate.png",
        6.83, 1.18, 6.05, 4.45, "Hình 12: Oracle -40% → HF 0,96 Đỏ & Liquidator ký liquidate()."
    )
    _add_textbox(
        s14, 0.45, 5.80, 12.43, 1.05,
        "Toàn bộ 4 bước chuẩn (nợ sau 60 ngày 508,22 → trả mở khóa NFT #1 → Lender rút 1.008,22 MyUSDT) cùng Transfer NFT #2 và Thanh lý HF 0,96 đều PASS 100% (0 lỗi giao dịch).",
        size_pt=19.0, bold=True, color=NAVY,
    )

    # =========================================================================
    # SLIDE 15: BENCHMARK GAS & HIỆU NĂNG IPFS (Hùng — H04)
    # =========================================================================
    s15 = prs.slides.add_slide(blank)
    _add_chrome(s15, "Benchmark Chi phí Gas & Hiệu năng Pipeline IPFS (H04)", "Hùng", 15, total_slides)
    _add_picture_card(
        s15, PROJECT_ROOT / "reports/Hung/charts/h04_gas_benchmark.png",
        0.45, 1.18, 6.05, 4.45, "Hình 13: gasUsed 7 nghiệp vụ cốt lõi (Local vs. Sepolia)."
    )
    _add_picture_card(
        s15, PROJECT_ROOT / "reports/Hung/charts/h04_ipfs_latency_benchmark.png",
        6.83, 1.18, 6.05, 4.45, "Hình 14: Độ trễ PDF, SHA-256, AES-GCM, IPFS & RBAC."
    )
    _add_textbox(
        s15, 0.45, 5.80, 12.43, 1.05,
        "• Trọn vòng 4 bước: 1.375.627 gas (~0,0275 ETH @ 20 Gwei L1 → chỉ 0,0000688 ETH @ 0,05 Gwei L2); Transfer NFT nhẹ nhất (57.902 gas).\n"
        "• Chi phí SHA-256 + AES-256-GCM chỉ 0,33 ms (~1% chu trình sinh & đẩy PDF 32,4 ms); Kubo --offline tải API 9–29 ms.",
        size_pt=19.0, color=TEXT_DARK,
    )

    # =========================================================================
    # SLIDE 16: CHUYÊN ĐỀ TÀI CHÍNH TOÀN DIỆN (Hùng — H04)
    # =========================================================================
    s16 = prs.slides.add_slide(blank)
    _add_chrome(s16, "Phân tích Tài chính Toàn diện (Unbanked): Lợi ích & Giới hạn", "Hùng", 16, total_slides)
    _add_table(
        s16, 0.45, 1.18, 12.43, 3.25,
        "Bảng 6: So sánh quy trình vay Ngân hàng truyền thống và DApp DeFi Lending",
        ["Tiêu chí", "Ngân hàng truyền thống", "DeFi Lending DApp (IS355.R11)"],
        [
            ["Định danh & CIC", "Bắt buộc tài khoản, sao kê lương, CIC", "Ví MetaMask + tài sản số hóa (CollateralNFT)"],
            ["Thời gian giải ngân", "5 – 14 ngày làm việc", "~12 – 15 giây (1 block PoS), 24/7 toàn cầu"],
            ["Minh bạch & Hồ sơ", "Hợp đồng giấy, biểu phí nội bộ", "Solidity bất biến + PDF SHA-256 + IPFS CID"],
            ["Giới hạn cốt lõi", "Có thể vay tín chấp theo lương", "Bắt buộc thế chấp vượt mức (LTV <= 70%)"],
        ],
        col_widths=[2.9, 4.5, 5.03],
        font_pt=19.0,
    )
    _add_rect(s16, 0.45, 4.68, 12.43, 2.1, RGBColor(0xFE, 0xF3, 0xC7), AMBER)
    _add_textbox(
        s16, 0.65, 4.78, 12.0, 1.9,
        "Nhìn nhận khách quan (KHÔNG xóa bỏ mọi rào cản):\n"
        "• Rủi ro/Giới hạn: Yêu cầu thế chấp vượt mức (chưa hỗ trợ người 0 đồng tài sản), nguy cơ thanh lý khi giá giảm mạnh, phí Gas L1 cao với vay vi mô và rủi ro tự quản seed phrase.\n"
        "• Giải pháp mở rộng: Triển khai Layer 2 (~0,05 Gwei, giảm ~400x phí), Chainlink Oracle phi tập trung & tận dụng Credit Report on-chain.",
        size_pt=19.0, color=TEXT_DARK,
    )

    # =========================================================================
    # SLIDE 17: ĐỐI CHIẾU RUBRIC 50 ĐIỂM (Lâm — TC5)
    # =========================================================================
    s17 = prs.slides.add_slide(blank)
    _add_chrome(s17, "Tổng kết Đối chiếu 5 Tiêu chí Rubric (50 Điểm)", "Lâm", 17, total_slides)
    _add_table(
        s17, 0.45, 1.18, 12.43, 5.55,
        "Bảng 7: Tổng hợp bằng chứng nghiệm thu theo 5 Tiêu chí Rubric (không tự quy đổi điểm số)",
        ["Tiêu chí (10đ)", "Hạng mục trọng tâm", "Minh chứng thực tế trong Repository"],
        [
            ["TC1: Smart Contract", "3 hàm lõi, 2 ràng buộc, Sepolia bắt buộc", "7/7 hợp đồng & 4/4 tx sống trên Sepolia, 119 Hardhat tests."],
            ["TC2: Web3 & UI", ">=3 thao tác on-chain, <=1 lỗi, AES-GCM", "4 màn hình Live, MetaMask thật, 0 lỗi (78/78 + 17/17 tx)."],
            ["TC3: IPFS & RBAC", "3 nhóm hồ sơ, Upload/Retrieve, 401/403", "Kubo v0.43.2 + --offline, AES-GCM, ảnh 200/403 trên Chrome."],
            ["TC4: Token & NFT", "MyUSDT, DebtToken, PositionNFT, Receipt", "Mint/burn DebtToken & Transfer PositionNFT A→B thành công."],
            ["TC5: Báo cáo/Slide", "Font >14pt/>18pt, caption, viết tắt, TLTK", "final_report.docx (min 14,5pt), slide (min 19pt), demo_script."],
        ],
        col_widths=[2.8, 4.3, 5.33],
        font_pt=19.0,
    )

    # =========================================================================
    # SLIDE 18: KẾT LUẬN & TÀI LIỆU THAM KHẢO (Cả nhóm)
    # =========================================================================
    s18 = prs.slides.add_slide(blank)
    _set_bg(s18, NAVY)
    _add_rect(s18, 0, 0, 0.35, 7.5, BLUE)
    _add_textbox(s18, 0.8, 0.45, 11.8, 0.65, "KẾT LUẬN & TÀI LIỆU THAM KHẢO CHÍNH THỨC", size_pt=28.0, bold=True, color=WHITE)
    _add_rect(s18, 0.8, 1.25, 11.75, 4.65, RGBColor(0x1E, 0x3A, 0x8A), LIGHT_CYAN)
    refs_text = (
        "Tài liệu tham khảo chính:\n"
        "[1] OpenZeppelin Contracts v5.0 — ERC-20, ERC-721, ReentrancyGuard & Math.mulDiv (docs.openzeppelin.com)\n"
        "[2] Solidity v0.8.24 & EIP-20 / EIP-721 / EIP-191 / EIP-1559 (docs.soliditylang.org, eips.ethereum.org)\n"
        "[3] Web3.py & Hardhat Documentation — Gas Estimation, Receipts & EVM Time Control (web3py.readthedocs.io)\n"
        "[4] Protocol Labs — IPFS Documentation, Kubo RPC API & CIDv1 Specification (docs.ipfs.tech)\n"
        "[5] NIST SP 800-38D — Galois/Counter Mode (AES-256-GCM) Authenticated Encryption\n"
        "[6] World Bank Global Findex Database 2021 (Demirgüç-Kunt et al., 2022) & Schär (2021) DeFi Review\n"
        "[7] Aave Protocol V3 Technical Paper (2022) — LTV, Health Factor & Liquidation Mechanics"
    )
    _add_textbox(s18, 1.05, 1.42, 11.25, 4.35, refs_text, size_pt=19.0, color=WHITE)
    _add_textbox(s18, 0.8, 6.22, 11.75, 0.8, "CẢM ƠN THẦY VÀ CÁC BẠN ĐÃ LẮNG NGHE!  —  MỜI CÂU HỎI PHẢN BIỆN & DEMO TRỰC TIẾP", size_pt=21.0, bold=True, color=LIGHT_CYAN, align=PP_ALIGN.CENTER)

    OUTPUT_PPTX.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUTPUT_PPTX))
    audit = audit_pptx_font_sizes(OUTPUT_PPTX, min_required_pt=18.0)
    if not audit["strictly_above_18pt"]:
        raise RuntimeError(f"Slide typography audit FAILED: {audit}")
    return {"output_path": str(OUTPUT_PPTX.relative_to(PROJECT_ROOT)), "typography_audit": audit}


if __name__ == "__main__":
    result = build_presentation()
    print(json.dumps(result, indent=2, ensure_ascii=False))
