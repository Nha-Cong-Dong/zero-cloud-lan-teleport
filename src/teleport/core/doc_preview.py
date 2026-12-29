"""Trình trích xuất nội dung xem trước tài liệu thuần bộ nhớ (sans-IO) cho Desktop và Web Guest.

Hỗ trợ đọc nhanh không cần thư viện ngoài:
- Văn bản / mã nguồn / JSON / Markdown (`.txt`, `.md`, `.log`, `.json`, `.xml`, `.yml`, `.yaml`,
  `.ini`, `.cfg`, `.py`, `.js`, `.ts`, `.css`, `.html`, `.sql`, `.sh`, `.bat`, `.ps1`, ...)
- Bảng ngăn cách dấu phẩy / tab (`.csv`, `.tsv`)
- Word (`.docx`): đoạn văn, tiêu đề và bảng từ `word/document.xml`
- Excel (`.xlsx`): nhiều trang tính từ `xl/workbook.xml`, `xl/sharedStrings.xml`, `xl/worksheets/*`
- PowerPoint (`.pptx`): các trang chiếu theo thứ tự từ `ppt/slides/slide*.xml`

Mọi hàm chỉ nhận `bytes` và tên file (không chạm đĩa/mạng), giới hạn chặt dung lượng giải nén
XML (chống zip-bomb) và chặn thực thể XML ngoài (`<!ENTITY`).
"""

from __future__ import annotations

import csv
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from typing import Literal

MAX_PREVIEW_FILE_BYTES = 15 * 1024 * 1024  # 15 MiB cho file OOXML nén
MAX_TEXT_PREVIEW_BYTES = 512 * 1024  # 512 KiB cho văn bản thuần / CSV
MAX_XML_UNCOMPRESSED_BYTES = 8 * 1024 * 1024  # 8 MiB chống zip-bomb
MAX_TEXT_CHARS = 120_000
MAX_TABLE_ROWS = 400
MAX_TABLE_COLS = 40
MAX_SHEETS = 12
MAX_SLIDES = 80

WORD_EXTENSIONS: frozenset[str] = frozenset({".doc", ".docx", ".rtf", ".odt"})
EXCEL_EXTENSIONS: frozenset[str] = frozenset({".xls", ".xlsx", ".xlsm", ".ods", ".csv", ".tsv"})
PPT_EXTENSIONS: frozenset[str] = frozenset({".ppt", ".pptx", ".odp"})
PDF_EXTENSIONS: frozenset[str] = frozenset({".pdf"})
CODE_TEXT_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".txt",
        ".md",
        ".markdown",
        ".log",
        ".json",
        ".xml",
        ".yml",
        ".yaml",
        ".toml",
        ".ini",
        ".cfg",
        ".conf",
        ".env",
        ".py",
        ".js",
        ".mjs",
        ".cjs",
        ".ts",
        ".tsx",
        ".jsx",
        ".java",
        ".kt",
        ".kts",
        ".c",
        ".h",
        ".cpp",
        ".hpp",
        ".cs",
        ".go",
        ".rs",
        ".rb",
        ".php",
        ".html",
        ".htm",
        ".css",
        ".scss",
        ".sql",
        ".sh",
        ".bash",
        ".zsh",
        ".bat",
        ".cmd",
        ".ps1",
    }
)
VIDEO_EXTENSIONS: frozenset[str] = frozenset(
    {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".m4v", ".flv", ".mpg", ".mpeg", ".3gp"}
)
IMAGE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".jpg",
        ".jpeg",
        ".png",
        ".gif",
        ".bmp",
        ".webp",
        ".heic",
        ".heif",
        ".tif",
        ".tiff",
        ".svg",
        ".ico",
        ".avif",
    }
)
AUDIO_EXTENSIONS: frozenset[str] = frozenset(
    {".mp3", ".m4a", ".wav", ".flac", ".aac", ".ogg", ".opus", ".wma", ".aiff"}
)
ARCHIVE_EXTENSIONS: frozenset[str] = frozenset(
    {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".tgz", ".zst", ".cab"}
)

READABLE_DOC_EXTENSIONS: frozenset[str] = frozenset(
    {".docx", ".xlsx", ".xlsm", ".pptx", ".csv", ".tsv", *CODE_TEXT_EXTENSIONS}
)

FileKind = Literal[
    "folder",
    "image",
    "video",
    "audio",
    "pdf",
    "word",
    "excel",
    "ppt",
    "archive",
    "code",
    "text",
    "file",
]

PreviewKind = Literal["text", "code", "document", "table", "slides", "unsupported"]


@dataclass(frozen=True, slots=True)
class TableSheet:
    """Một trang tính / bảng dữ liệu đã trích xuất."""

    name: str
    rows: tuple[tuple[str, ...], ...]
    truncated: bool = False


@dataclass(frozen=True, slots=True)
class DocBlock:
    """Một khối nội dung của tài liệu Word (đoạn văn, tiêu đề hoặc bảng)."""

    kind: Literal["heading", "paragraph", "table"]
    text: str = ""
    rows: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True, slots=True)
class SlideContent:
    """Nội dung văn bản của một trang chiếu PowerPoint."""

    index: int
    lines: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DocumentPreview:
    """Kết quả đọc xem trước tài liệu (thuần dữ liệu, an toàn hiển thị)."""

    kind: PreviewKind
    title: str
    file_kind: FileKind
    text: str = ""
    blocks: tuple[DocBlock, ...] = ()
    sheets: tuple[TableSheet, ...] = ()
    slides: tuple[SlideContent, ...] = ()
    truncated: bool = False
    error: str = ""

    def to_dict(self) -> dict[str, object]:
        """Chuyển sang dict thuần JSON (dùng cho API `/api/preview/`)."""
        return {
            "kind": self.kind,
            "title": self.title,
            "file_kind": self.file_kind,
            "text": self.text,
            "blocks": [
                {"kind": b.kind, "text": b.text, "rows": [list(r) for r in b.rows]} for b in self.blocks
            ],
            "sheets": [
                {"name": s.name, "rows": [list(r) for r in s.rows], "truncated": s.truncated}
                for s in self.sheets
            ],
            "slides": [{"index": s.index, "lines": list(s.lines)} for s in self.slides],
            "truncated": self.truncated,
            "error": self.error,
        }


def _ext_of(name: str) -> str:
    leaf = name.replace("\\", "/").rsplit("/", 1)[-1]
    _, dot, ext = leaf.rpartition(".")
    return f".{ext.casefold()}" if dot else ""


def classify_file_kind(name: str, *, is_dir: bool = False) -> FileKind:
    """Phân loại chi tiết tệp theo đuôi để hiển thị biểu tượng đúng loại."""
    if is_dir:
        return "folder"
    ext = _ext_of(name)
    if ext in IMAGE_EXTENSIONS:
        return "image"
    if ext in VIDEO_EXTENSIONS:
        return "video"
    if ext in AUDIO_EXTENSIONS:
        return "audio"
    if ext in PDF_EXTENSIONS:
        return "pdf"
    if ext in WORD_EXTENSIONS:
        return "word"
    if ext in EXCEL_EXTENSIONS:
        return "excel"
    if ext in PPT_EXTENSIONS:
        return "ppt"
    if ext in ARCHIVE_EXTENSIONS:
        return "archive"
    if ext in {".txt", ".md", ".markdown", ".log"}:
        return "text"
    if ext in CODE_TEXT_EXTENSIONS:
        return "code"
    return "file"


def is_readable_document(name: str) -> bool:
    """True nếu trình đọc tích hợp có thể giải mã và hiển thị nội dung file."""
    return _ext_of(name) in READABLE_DOC_EXTENSIONS


def is_video_name(name: str) -> bool:
    """True nếu tên file có đuôi video phổ biến."""
    return _ext_of(name) in VIDEO_EXTENSIONS


def _decode_bytes(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", errors="replace")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1258", errors="replace")


def _safe_read_zip_member(zf: zipfile.ZipFile, member: str, budget: list[int]) -> bytes:
    info = zf.getinfo(member)
    limit = min(MAX_XML_UNCOMPRESSED_BYTES, budget[0])
    if limit <= 0 or info.file_size > limit:
        raise ValueError("xml_too_large")
    with zf.open(info) as zfh:
        data = zfh.read(limit + 1)
    if len(data) > limit:
        raise ValueError("xml_too_large")
    budget[0] -= len(data)
    # Loại byte null để chặn cả <!ENTITY / <!DOCTYPE ở XML mã hóa UTF-16LE/BE.
    folded = data.replace(b"\x00", b"").lower()
    if b"<!entity" in folded or b"<!doctype" in folded:
        raise ValueError("xml_entity_blocked")
    return data


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _parse_docx_bytes(name: str, data: bytes) -> DocumentPreview:
    budget = [MAX_XML_UNCOMPRESSED_BYTES]
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if "word/document.xml" not in zf.namelist():
                return DocumentPreview("unsupported", name, "word", error="invalid_docx")
            xml_bytes = _safe_read_zip_member(zf, "word/document.xml", budget)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError):
        return DocumentPreview("unsupported", name, "word", error="invalid_docx")

    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return DocumentPreview("unsupported", name, "word", error="invalid_docx")

    body = None
    for child in root:
        if _local_tag(child.tag) == "body":
            body = child
            break
    if body is None:
        return DocumentPreview("document", name, "word")

    blocks: list[DocBlock] = []
    char_count = 0
    truncated = False

    def _extract_paragraph_text(p_el: ET.Element) -> str:
        parts: list[str] = []
        for elem in p_el.iter():
            tag = _local_tag(elem.tag)
            if tag == "t" and elem.text:
                parts.append(elem.text)
            elif tag == "tab":
                parts.append("\t")
            elif tag in ("br", "cr"):
                parts.append("\n")
        return "".join(parts)

    def _is_heading(p_el: ET.Element) -> bool:
        for child in p_el:
            if _local_tag(child.tag) == "pPr":
                for prop in child:
                    if _local_tag(prop.tag) == "pStyle":
                        for k, v in prop.attrib.items():
                            if _local_tag(k) == "val" and v.lower().startswith(
                                ("heading", "title", "subtitle")
                            ):
                                return True
        return False

    for child in body:
        if char_count >= MAX_TEXT_CHARS or len(blocks) >= 2000:
            truncated = True
            break
        tag = _local_tag(child.tag)
        if tag == "p":
            txt = _extract_paragraph_text(child).strip()
            if not txt:
                continue
            char_count += len(txt)
            blocks.append(DocBlock("heading" if _is_heading(child) else "paragraph", text=txt))
        elif tag == "tbl":
            rows: list[tuple[str, ...]] = []
            for tr in child:
                if _local_tag(tr.tag) != "tr":
                    continue
                if len(rows) >= MAX_TABLE_ROWS:
                    truncated = True
                    break
                cells: list[str] = []
                for tc in tr:
                    if _local_tag(tc.tag) != "tc":
                        continue
                    if len(cells) >= MAX_TABLE_COLS:
                        truncated = True
                        break
                    c_lines = [_extract_paragraph_text(p).strip() for p in tc if _local_tag(p.tag) == "p"]
                    cell_text = "\n".join(line for line in c_lines if line)
                    char_count += len(cell_text)
                    cells.append(cell_text)
                if cells:
                    rows.append(tuple(cells))
            if rows:
                blocks.append(DocBlock("table", rows=tuple(rows)))

    return DocumentPreview("document", name, "word", blocks=tuple(blocks), truncated=truncated)


_CELL_COL_RE = re.compile(r"^([A-Za-z]+)")


def _col_index(cell_ref: str) -> int:
    m = _CELL_COL_RE.match(cell_ref)
    if not m:
        return -1
    idx = 0
    for ch in m.group(1).upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _parse_xlsx_bytes(name: str, data: bytes) -> DocumentPreview:
    budget = [MAX_XML_UNCOMPRESSED_BYTES]
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names_set = set(zf.namelist())
            shared_strings: list[str] = []
            if "xl/sharedStrings.xml" in names_set:
                ss_bytes = _safe_read_zip_member(zf, "xl/sharedStrings.xml", budget)
                ss_root = ET.fromstring(ss_bytes)
                for si in ss_root:
                    if _local_tag(si.tag) != "si":
                        continue
                    txt_parts = [el.text for el in si.iter() if _local_tag(el.tag) == "t" and el.text]
                    shared_strings.append("".join(txt_parts))

            sheet_entries: list[tuple[str, str]] = []
            if "xl/workbook.xml" in names_set:
                wb_root = ET.fromstring(_safe_read_zip_member(zf, "xl/workbook.xml", budget))
                rels: dict[str, str] = {}
                if "xl/_rels/workbook.xml.rels" in names_set:
                    rel_root = ET.fromstring(_safe_read_zip_member(zf, "xl/_rels/workbook.xml.rels", budget))
                    for rel in rel_root:
                        rid = rel.attrib.get("Id", "")
                        target = rel.attrib.get("Target", "").lstrip("/")
                        if rid and target:
                            rels[rid] = target if target.startswith("xl/") else f"xl/{target}"
                for elem in wb_root.iter():
                    if _local_tag(elem.tag) == "sheet":
                        s_name = elem.attrib.get("name", f"Sheet {len(sheet_entries) + 1}")
                        rid = ""
                        for k, v in elem.attrib.items():
                            if _local_tag(k) == "id":
                                rid = v
                                break
                        target = rels.get(rid, "")
                        if target and target in names_set:
                            sheet_entries.append((s_name, target))
            if not sheet_entries:
                ws_files = sorted(
                    n for n in names_set if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
                )
                sheet_entries = [(f"Sheet {i + 1}", path) for i, path in enumerate(ws_files)]

            truncated = len(sheet_entries) > MAX_SHEETS
            sheets: list[TableSheet] = []
            for s_name, target in sheet_entries[:MAX_SHEETS]:
                ws_root = ET.fromstring(_safe_read_zip_member(zf, target, budget))
                sheet_rows: list[list[str]] = []
                sheet_trunc = False
                max_cols = 0
                for row_el in ws_root.iter():
                    if _local_tag(row_el.tag) != "row":
                        continue
                    if len(sheet_rows) >= MAX_TABLE_ROWS:
                        sheet_trunc = True
                        break
                    row_vals: dict[int, str] = {}
                    fallback_col = 0
                    for c_el in row_el:
                        if _local_tag(c_el.tag) != "c":
                            continue
                        ref = c_el.attrib.get("r", "")
                        col = _col_index(ref)
                        if col < 0:
                            col = fallback_col
                        fallback_col = col + 1
                        if col >= MAX_TABLE_COLS:
                            sheet_trunc = True
                            continue
                        ctype = c_el.attrib.get("t", "")
                        val = ""
                        if ctype == "inlineStr":
                            val = "".join(
                                el.text for el in c_el.iter() if _local_tag(el.tag) == "t" and el.text
                            )
                        else:
                            v_el = next((el for el in c_el if _local_tag(el.tag) == "v"), None)
                            if v_el is not None and v_el.text is not None:
                                raw_v = v_el.text
                                if ctype == "s":
                                    try:
                                        val = shared_strings[int(raw_v)]
                                    except (ValueError, IndexError):
                                        val = raw_v
                                elif ctype == "b":
                                    val = "TRUE" if raw_v == "1" else "FALSE"
                                else:
                                    val = raw_v
                        if val:
                            row_vals[col] = val
                            max_cols = max(max_cols, col + 1)
                    if row_vals:
                        width = max(row_vals.keys()) + 1
                        sheet_rows.append([row_vals.get(i, "") for i in range(width)])
                norm_rows = tuple(tuple(r + [""] * max(0, max_cols - len(r))) for r in sheet_rows)
                sheets.append(TableSheet(name=s_name, rows=norm_rows, truncated=sheet_trunc))
                truncated = truncated or sheet_trunc
    except (zipfile.BadZipFile, ET.ParseError, KeyError, ValueError, OSError):
        return DocumentPreview("unsupported", name, "excel", error="invalid_xlsx")

    return DocumentPreview("table", name, "excel", sheets=tuple(sheets), truncated=truncated)


_SLIDE_NUM_RE = re.compile(r"ppt/slides/slide(\d+)\.xml$")


def _parse_pptx_bytes(name: str, data: bytes) -> DocumentPreview:
    budget = [MAX_XML_UNCOMPRESSED_BYTES]
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            slide_files: list[tuple[int, str]] = []
            for member in zf.namelist():
                m = _SLIDE_NUM_RE.match(member)
                if m:
                    slide_files.append((int(m.group(1)), member))
            slide_files.sort(key=lambda x: x[0])
            truncated = len(slide_files) > MAX_SLIDES
            slides: list[SlideContent] = []
            for slide_num, member in slide_files[:MAX_SLIDES]:
                root = ET.fromstring(_safe_read_zip_member(zf, member, budget))
                lines: list[str] = []
                for p_el in root.iter():
                    if _local_tag(p_el.tag) != "p":
                        continue
                    txt = "".join(
                        el.text for el in p_el.iter() if _local_tag(el.tag) == "t" and el.text
                    ).strip()
                    if txt:
                        lines.append(txt)
                slides.append(SlideContent(index=slide_num, lines=tuple(lines)))
    except (zipfile.BadZipFile, ET.ParseError, KeyError, ValueError, OSError):
        return DocumentPreview("unsupported", name, "ppt", error="invalid_pptx")

    return DocumentPreview("slides", name, "ppt", slides=tuple(slides), truncated=truncated)


def _parse_csv_bytes(name: str, data: bytes, *, delimiter: str) -> DocumentPreview:
    truncated = len(data) > MAX_TEXT_PREVIEW_BYTES
    text = _decode_bytes(data[:MAX_TEXT_PREVIEW_BYTES])
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows: list[list[str]] = []
    max_cols = 0
    for r in reader:
        if len(rows) >= MAX_TABLE_ROWS:
            truncated = True
            break
        if len(r) > MAX_TABLE_COLS:
            r = r[:MAX_TABLE_COLS]
            truncated = True
        max_cols = max(max_cols, len(r))
        rows.append(r)
    norm_rows = tuple(tuple(r + [""] * max(0, max_cols - len(r))) for r in rows)
    sheet = TableSheet(name=name, rows=norm_rows, truncated=truncated)
    return DocumentPreview("table", name, "excel", sheets=(sheet,), truncated=truncated)


def parse_document_preview(name: str, data: bytes) -> DocumentPreview:
    """Giải mã dữ liệu tài liệu từ `bytes` sang `DocumentPreview` thuần bộ nhớ."""
    file_kind = classify_file_kind(name)
    ext = _ext_of(name)
    if ext in (".docx", ".xlsx", ".xlsm", ".pptx") and len(data) > MAX_PREVIEW_FILE_BYTES:
        return DocumentPreview("unsupported", name, file_kind, error="file_too_large")
    if ext == ".docx":
        return _parse_docx_bytes(name, data)
    if ext in (".xlsx", ".xlsm"):
        return _parse_xlsx_bytes(name, data)
    if ext == ".pptx":
        return _parse_pptx_bytes(name, data)
    if ext == ".csv":
        return _parse_csv_bytes(name, data, delimiter=",")
    if ext == ".tsv":
        return _parse_csv_bytes(name, data, delimiter="\t")
    if ext in CODE_TEXT_EXTENSIONS:
        truncated = len(data) > MAX_TEXT_PREVIEW_BYTES
        text = _decode_bytes(data[:MAX_TEXT_PREVIEW_BYTES])
        if len(text) > MAX_TEXT_CHARS:
            text = text[:MAX_TEXT_CHARS]
            truncated = True
        kind: PreviewKind = "text" if file_kind == "text" else "code"
        return DocumentPreview(kind, name, file_kind, text=text, truncated=truncated)
    return DocumentPreview("unsupported", name, file_kind, error="unsupported_format")
