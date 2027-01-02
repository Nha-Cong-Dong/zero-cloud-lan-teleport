"""Kiểm thử trình phân loại và đọc nhanh tài liệu sans-IO (`teleport.core.doc_preview`)."""

from __future__ import annotations

import io
import zipfile

import pytest

from teleport.core.doc_preview import (
    MAX_CELL_CHARS,
    MAX_PREVIEW_TOTAL_CHARS,
    classify_file_kind,
    is_readable_document,
    is_video_name,
    parse_document_preview,
)


def _zip_bytes(entries: dict[str, str | bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content.encode("utf-8") if isinstance(content, str) else content)
    return buf.getvalue()


@pytest.mark.parametrize(
    ("name", "is_dir", "expected"),
    [
        ("bao_cao.docx", False, "word"),
        ("ke_hoach.doc", False, "word"),
        ("doanh_thu.xlsx", False, "excel"),
        ("du_lieu.csv", False, "excel"),
        ("trinh_bay.pptx", False, "ppt"),
        ("hop_dong.pdf", False, "pdf"),
        ("clip.mp4", False, "video"),
        ("anh.png", False, "image"),
        ("nhac.mp3", False, "audio"),
        ("backup.zip", False, "archive"),
        ("ghi_chu.txt", False, "text"),
        ("main.py", False, "code"),
        ("ThuMuc", True, "folder"),
        ("unknown.bin", False, "file"),
    ],
)
def test_classify_file_kind(name: str, is_dir: bool, expected: str) -> None:
    assert classify_file_kind(name, is_dir=is_dir) == expected


def test_is_video_and_readable_document() -> None:
    assert is_video_name("0304.mp4")
    assert is_video_name("movie.MKV")
    assert not is_video_name("photo.jpg")
    assert is_readable_document("report.docx")
    assert is_readable_document("sheet.xlsx")
    assert is_readable_document("slides.pptx")
    assert is_readable_document("data.csv")
    assert is_readable_document("notes.md")
    assert not is_readable_document("video.mp4")


def test_parse_docx_extracts_headings_paragraphs_and_tables() -> None:
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Báo cáo tuần</w:t></w:r></w:p>'
        "<w:p><w:r><w:t>Nội dung kiểm thử Tiếng Việt.</w:t></w:r></w:p>"
        "<w:tbl><w:tr>"
        "<w:tc><w:p><w:r><w:t>Cột A</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>Cột B</w:t></w:r></w:p></w:tc>"
        "</w:tr><w:tr>"
        "<w:tc><w:p><w:r><w:t>100</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>200</w:t></w:r></w:p></w:tc>"
        "</w:tr></w:tbl>"
        "</w:body></w:document>"
    )
    raw = _zip_bytes({"word/document.xml": doc_xml})
    prev = parse_document_preview("bao_cao.docx", raw)
    assert prev.kind == "document"
    assert prev.file_kind == "word"
    assert len(prev.blocks) == 3
    assert prev.blocks[0].kind == "heading" and prev.blocks[0].text == "Báo cáo tuần"
    assert prev.blocks[1].kind == "paragraph" and "Tiếng Việt" in prev.blocks[1].text
    assert prev.blocks[2].kind == "table" and prev.blocks[2].rows == (("Cột A", "Cột B"), ("100", "200"))


def test_parse_xlsx_extracts_shared_strings_and_multiple_sheets() -> None:
    wb_xml = (
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="DoanhThu" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels_xml = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>'
    )
    ss_xml = (
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<si><t>Tháng</t></si><si><t>Số tiền</t></si><si><t>Tháng 1</t></si></sst>"
    )
    s1_xml = (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
        '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>500000</v></c></row>'
        "</sheetData></worksheet>"
    )
    raw = _zip_bytes(
        {
            "xl/workbook.xml": wb_xml,
            "xl/_rels/workbook.xml.rels": rels_xml,
            "xl/sharedStrings.xml": ss_xml,
            "xl/worksheets/sheet1.xml": s1_xml,
        }
    )
    prev = parse_document_preview("bang_tinh.xlsx", raw)
    assert prev.kind == "table"
    assert prev.file_kind == "excel"
    assert len(prev.sheets) == 1
    assert prev.sheets[0].name == "DoanhThu"
    assert prev.sheets[0].rows == (("Tháng", "Số tiền"), ("Tháng 1", "500000"))


def test_parse_pptx_and_csv_and_xxe_guard() -> None:
    slide1 = (
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        "<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>Giới thiệu dự án</a:t></a:r></a:p>"
        "</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
    )
    pptx = parse_document_preview("deck.pptx", _zip_bytes({"ppt/slides/slide1.xml": slide1}))
    assert pptx.kind == "slides"
    assert pptx.slides[0].index == 1
    assert pptx.slides[0].lines == ("Giới thiệu dự án",)

    csv_prev = parse_document_preview("data.csv", "Tên,Điểm\nAn,9.5\nBình,8.0\n".encode())
    assert csv_prev.kind == "table"
    assert csv_prev.sheets[0].rows == (("Tên", "Điểm"), ("An", "9.5"), ("Bình", "8.0"))

    # Chặn XML chứa <!ENTITY (XXE / billion laughs)
    evil_docx = _zip_bytes({"word/document.xml": '<!DOCTYPE a [<!ENTITY x "boom">]><w:document/>'})
    blocked = parse_document_preview("evil.docx", evil_docx)
    assert blocked.kind == "unsupported"


def test_parse_xlsx_shared_strings_amplification_bomb_bounded() -> None:
    """BUG-C05: Bom khuếch đại sharedStrings phải bị chặn chặt ở MAX_CELL_CHARS và MAX_PREVIEW_TOTAL_CHARS."""
    import time

    wb_xml = (
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Bomb" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels_xml = (
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>'
    )
    # 1 chuỗi 50.000 ký tự tham chiếu bởi 400 x 40 = 16.000 ô (~800 MB nếu không chặn)
    ss_xml = (
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<si><t>{'A' * 50_000}</t></si></sst>"
    )
    cols = [chr(ord("A") + i) if i < 26 else f"A{chr(ord('A') + i - 26)}" for i in range(40)]
    row_xmls = []
    for r in range(1, 401):
        cells = "".join(f'<c r="{c}{r}" t="s"><v>0</v></c>' for c in cols)
        row_xmls.append(f'<row r="{r}">{cells}</row>')
    s1_xml = (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        + "".join(row_xmls)
        + "</sheetData></worksheet>"
    )
    raw = _zip_bytes(
        {
            "xl/workbook.xml": wb_xml,
            "xl/_rels/workbook.xml.rels": rels_xml,
            "xl/sharedStrings.xml": ss_xml,
            "xl/worksheets/sheet1.xml": s1_xml,
        }
    )

    t0 = time.monotonic()
    prev = parse_document_preview("bomb.xlsx", raw)
    elapsed = time.monotonic() - t0

    assert elapsed < 2.0
    assert prev.kind == "table"
    assert prev.truncated is True
    assert len(prev.sheets) == 1
    assert prev.sheets[0].truncated is True
    total_chars = 0
    for row in prev.sheets[0].rows:
        for cell in row:
            assert len(cell) <= MAX_CELL_CHARS
            total_chars += len(cell)
    assert total_chars <= MAX_PREVIEW_TOTAL_CHARS


def test_parse_docx_table_pptx_csv_total_and_cell_char_caps() -> None:
    """BUG-C05: Trần MAX_PREVIEW_TOTAL_CHARS và MAX_CELL_CHARS áp dụng xuyên suốt docx/pptx/csv."""
    # 1. DOCX bảng lớn (100 hàng x 4 ô x 5.000 ký tự = 2.000.000 ký tự)
    cell_xml = f"<w:tc><w:p><w:r><w:t>{'X' * 5_000}</w:t></w:r></w:p></w:tc>"
    tr_xml = f"<w:tr>{cell_xml * 4}</w:tr>"
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body><w:tbl>{tr_xml * 100}</w:tbl></w:body></w:document>"
    )
    docx_prev = parse_document_preview("big_table.docx", _zip_bytes({"word/document.xml": doc_xml}))
    assert docx_prev.kind == "document"
    assert docx_prev.truncated is True
    docx_chars = 0
    for blk in docx_prev.blocks:
        docx_chars += len(blk.text)
        for row in blk.rows:
            for cell in row:
                assert len(cell) <= MAX_CELL_CHARS
                docx_chars += len(cell)
    assert docx_chars <= MAX_PREVIEW_TOTAL_CHARS

    # 2. PPTX nhiều trang chiếu vượt trần tổng ký tự
    slide_entries: dict[str, str | bytes] = {}
    p_xml = f"<a:p><a:r><a:t>{'P' * 2_000}</a:t></a:r></a:p>"
    slide_body = (
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        f"<p:cSld><p:spTree><p:sp><p:txBody>{p_xml * 10}</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
    )
    for idx in range(1, 30):
        slide_entries[f"ppt/slides/slide{idx}.xml"] = slide_body
    pptx_prev = parse_document_preview("huge.pptx", _zip_bytes(slide_entries))
    assert pptx_prev.kind == "slides"
    assert pptx_prev.truncated is True
    pptx_chars = sum(len(line) for s in pptx_prev.slides for line in s.lines)
    assert pptx_chars <= MAX_PREVIEW_TOTAL_CHARS

    # 3. CSV ô quá dài & vượt tổng ký tự
    csv_line = f"{'C' * 5_000},{'D' * 5_000}\n"
    csv_prev = parse_document_preview("big.csv", (csv_line * 60).encode("utf-8"))
    assert csv_prev.kind == "table"
    assert csv_prev.truncated is True
    csv_chars = 0
    for row in csv_prev.sheets[0].rows:
        for cell in row:
            assert len(cell) <= MAX_CELL_CHARS
            csv_chars += len(cell)
    assert csv_chars <= MAX_PREVIEW_TOTAL_CHARS
