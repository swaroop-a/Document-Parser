"""
test_pdfplumber.py
------------------
Testing script for PDFPlumber across multiple document types.
Install: pip install pdfplumber python-docx openpyxl Pillow
"""

import os
import json
import time
import traceback
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional

import pdfplumber

# Optional imports for non-PDF types
try:
    from docx import Document as DocxDocument
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False

try:
    import openpyxl
    XLSX_AVAILABLE = True
except ImportError:
    XLSX_AVAILABLE = False

try:
    from PIL import Image
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False


# ---------------------------------------------------------------------------
# Result container
# ---------------------------------------------------------------------------

@dataclass
class ParseResult:
    file: str
    doc_type: str
    framework: str = "PDFPlumber"
    success: bool = False
    elapsed_sec: float = 0.0
    num_pages: int = 0
    num_tables: int = 0
    num_chars: int = 0
    text_preview: str = ""          # first 400 chars of extracted text
    table_preview: list = field(default_factory=list)  # first table rows (max 5)
    toc_detected: bool = False
    error: Optional[str] = None
    notes: str = ""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _preview(text: str, limit: int = 400) -> str:
    text = text.strip()
    return text[:limit] + ("…" if len(text) > limit else "")


def _looks_like_toc(text: str) -> bool:
    """Heuristic: lots of dot leaders or 'page N' patterns → likely a ToC."""
    import re
    dot_leaders = len(re.findall(r"\.{4,}", text))
    page_refs   = len(re.findall(r"\b(page|pg\.?)\s*\d+", text, re.I))
    return (dot_leaders + page_refs) >= 3


# ---------------------------------------------------------------------------
# Per-type parsers
# ---------------------------------------------------------------------------

def parse_pdf(path: str) -> ParseResult:
    r = ParseResult(file=path, doc_type="PDF")
    t0 = time.perf_counter()
    try:
        with pdfplumber.open(path) as pdf:
            r.num_pages = len(pdf.pages)
            all_text = []
            all_tables = []
            for page in pdf.pages:
                text = page.extract_text() or ""
                all_text.append(text)
                tables = page.extract_tables() or []
                all_tables.extend(tables)

            full_text = "\n".join(all_text)
            r.num_chars  = len(full_text)
            r.num_tables = len(all_tables)
            r.text_preview  = _preview(full_text)
            r.toc_detected  = _looks_like_toc(full_text)
            if all_tables:
                r.table_preview = all_tables[0][:5]   # first 5 rows of first table
            r.success = True
    except Exception as e:
        r.error = traceback.format_exc(limit=3)
    r.elapsed_sec = round(time.perf_counter() - t0, 3)
    return r


def parse_docx(path: str) -> ParseResult:
    r = ParseResult(file=path, doc_type="DOCX")
    t0 = time.perf_counter()
    if not DOCX_AVAILABLE:
        r.error = "python-docx not installed. Run: pip install python-docx"
        r.elapsed_sec = 0.0
        return r
    try:
        doc = DocxDocument(path)
        paragraphs = [p.text for p in doc.paragraphs]
        full_text  = "\n".join(paragraphs)
        tables     = doc.tables
        r.num_pages  = 1          # DOCX has no native page count
        r.num_chars  = len(full_text)
        r.num_tables = len(tables)
        r.text_preview  = _preview(full_text)
        r.toc_detected  = _looks_like_toc(full_text)
        if tables:
            rows = [[cell.text for cell in row.cells] for row in tables[0].rows]
            r.table_preview = rows[:5]
        r.success = True
        r.notes = "PDFPlumber is PDF-only; used python-docx fallback for DOCX."
    except Exception as e:
        r.error = traceback.format_exc(limit=3)
    r.elapsed_sec = round(time.perf_counter() - t0, 3)
    return r


def parse_xlsx(path: str) -> ParseResult:
    r = ParseResult(file=path, doc_type="XLSX")
    t0 = time.perf_counter()
    if not XLSX_AVAILABLE:
        r.error = "openpyxl not installed. Run: pip install openpyxl"
        r.elapsed_sec = 0.0
        return r
    try:
        wb = openpyxl.load_workbook(path, data_only=True)
        all_text  = []
        all_rows  = []
        for sheet in wb.worksheets:
            for row in sheet.iter_rows(values_only=True):
                row_strs = [str(c) if c is not None else "" for c in row]
                all_text.append("\t".join(row_strs))
                all_rows.append(row_strs)

        full_text     = "\n".join(all_text)
        r.num_pages   = len(wb.sheetnames)
        r.num_chars   = len(full_text)
        r.num_tables  = len(wb.sheetnames)
        r.text_preview  = _preview(full_text)
        r.table_preview = all_rows[:5]
        r.success = True
        r.notes = "PDFPlumber is PDF-only; used openpyxl fallback for XLSX."
    except Exception as e:
        r.error = traceback.format_exc(limit=3)
    r.elapsed_sec = round(time.perf_counter() - t0, 3)
    return r


def parse_txt(path: str) -> ParseResult:
    r = ParseResult(file=path, doc_type="TXT")
    t0 = time.perf_counter()
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        r.num_pages   = 1
        r.num_chars   = len(text)
        r.text_preview  = _preview(text)
        r.toc_detected  = _looks_like_toc(text)
        r.success = True
        r.notes = "PDFPlumber is PDF-only; plain text read directly."
    except Exception as e:
        r.error = traceback.format_exc(limit=3)
    r.elapsed_sec = round(time.perf_counter() - t0, 3)
    return r


def parse_image(path: str) -> ParseResult:
    r = ParseResult(file=path, doc_type="IMAGE")
    t0 = time.perf_counter()
    r.error = (
        "PDFPlumber cannot parse images. "
        "Use a vision model (GPT-4V / Claude / Gemini) for image-dominant documents."
    )
    r.notes = "Known limitation — all PDF parsers fail on image-only files."
    r.elapsed_sec = round(time.perf_counter() - t0, 3)
    return r


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------

PARSERS = {
    ".pdf":  parse_pdf,
    ".docx": parse_docx,
    ".xlsx": parse_xlsx,
    ".xls":  parse_xlsx,
    ".txt":  parse_txt,
    ".csv":  parse_txt,
    ".png":  parse_image,
    ".jpg":  parse_image,
    ".jpeg": parse_image,
    ".tiff": parse_image,
}


def parse_file(path: str) -> ParseResult:
    ext = Path(path).suffix.lower()
    handler = PARSERS.get(ext)
    if handler is None:
        r = ParseResult(file=path, doc_type=ext.upper())
        r.error = f"Unsupported file type: {ext}"
        return r
    return handler(path)


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def print_report(results: list[ParseResult]) -> None:
    SEP = "─" * 70
    print(f"\n{'PDF PARSING TEST REPORT — PDFPlumber':^70}")
    print(SEP)
    for r in results:
        status = "✅ OK" if r.success else "❌ FAIL"
        print(f"\n{status}  {Path(r.file).name}  [{r.doc_type}]")
        print(f"  Time      : {r.elapsed_sec}s")
        print(f"  Pages     : {r.num_pages}")
        print(f"  Characters: {r.num_chars:,}")
        print(f"  Tables    : {r.num_tables}")
        print(f"  ToC found : {r.toc_detected}")
        if r.text_preview:
            print(f"  Preview   : {r.text_preview[:120]!r}")
        if r.table_preview:
            print(f"  Table[0]  : {r.table_preview[0]}")
        if r.notes:
            print(f"  Note      : {r.notes}")
        if r.error:
            print(f"  Error     :\n{r.error}")
    print(f"\n{SEP}")
    passed = sum(1 for r in results if r.success)
    print(f"  Passed {passed}/{len(results)}")
    print(SEP)


def save_json(results: list[ParseResult], out: str = "pdfplumber_results.json") -> None:
    with open(out, "w", encoding="utf-8") as f:
        json.dump([asdict(r) for r in results], f, indent=2, default=str)
    print(f"\n  Results saved → {out}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(paths: list[str]) -> list[ParseResult]:
    if not paths:
        print("Usage:  python test_pdfplumber.py file1.pdf file2.docx ...")
        print("  Pass one or more file paths as arguments.")
        return []

    results = [parse_file(p) for p in paths]
    print_report(results)
    save_json(results)
    return results


if __name__ == "__main__":
    import sys
    main(sys.argv[1:])
