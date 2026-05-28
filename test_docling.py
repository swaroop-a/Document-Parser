"""
test_docling.py
---------------
Testing script for Docling (IBM) across multiple document types.

Requirements:
    pip install docling openpyxl

Docling is fully open-source and free — no API key required.
GitHub: https://github.com/DS4SD/docling
"""

import os
import sys
import json
import time
import traceback
import argparse
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Optional


# ---------------------------------------------------------------------------
# Result container
# ---------------------------------------------------------------------------

@dataclass
class ParseResult:
    file: str
    doc_type: str
    framework: str = "Docling"
    success: bool = False
    elapsed_sec: float = 0.0
    num_pages: int = 0
    num_tables: int = 0
    num_chars: int = 0
    text_preview: str = ""
    table_preview: list = field(default_factory=list)
    toc_detected: bool = False
    markdown_output: str = ""
    error: Optional[str] = None
    notes: str = ""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _preview(text: str, limit: int = 400) -> str:
    text = text.strip()
    return text[:limit] + ("…" if len(text) > limit else "")


def _looks_like_toc(text: str) -> bool:
    import re
    dot_leaders = len(re.findall(r"\.{4,}", text))
    page_refs   = len(re.findall(r"\b(page|pg\.?)\s*\d+", text, re.I))
    return (dot_leaders + page_refs) >= 3


def _count_md_tables(md: str) -> int:
    import re
    return len(re.findall(r"(?m)^\|.+\|$", md))


def _extract_first_md_table(md: str) -> list:
    import re
    rows = []
    in_table = False
    for line in md.splitlines():
        if re.match(r"^\|", line):
            in_table = True
            if re.match(r"^\|[-| :]+\|$", line):
                continue
            cells = [c.strip() for c in line.strip("|").split("|")]
            rows.append(cells)
        elif in_table:
            break
    return rows[:5]


# ---------------------------------------------------------------------------
# Docling parser (PDF, DOCX, PPTX, HTML natively)
# ---------------------------------------------------------------------------

def parse_with_docling(path: str) -> ParseResult:
    ext = Path(path).suffix.lower()
    r = ParseResult(file=path, doc_type=ext.lstrip(".").upper())
    t0 = time.perf_counter()
    try:
        from docling.document_converter import DocumentConverter

        converter = DocumentConverter()
        result    = converter.convert(path)
        doc       = result.document

        # Export to markdown (Docling's primary rich output)
        md = doc.export_to_markdown()

        full_text    = md
        r.num_chars  = len(full_text)
        r.num_tables = _count_md_tables(md)
        r.num_pages  = getattr(doc, "num_pages", 0) or len(doc.pages) if hasattr(doc, "pages") else 0
        r.text_preview    = _preview(full_text)
        r.markdown_output = md[:2000]
        r.toc_detected    = _looks_like_toc(full_text)
        r.table_preview   = _extract_first_md_table(md)
        r.success = True

        # Warn about known "soup" issue with complex ToC layouts
        if r.toc_detected:
            r.notes = (
                "ToC detected. Docling may produce 'messy' or illogical ordering "
                "in complex ToC layouts — review markdown_output carefully."
            )
    except Exception as e:
        r.error = traceback.format_exc(limit=4)
    r.elapsed_sec = round(time.perf_counter() - t0, 3)
    return r


# ---------------------------------------------------------------------------
# Fallbacks for types Docling doesn't handle well
# ---------------------------------------------------------------------------

def parse_xlsx_fallback(path: str) -> ParseResult:
    r = ParseResult(file=path, doc_type="XLSX")
    t0 = time.perf_counter()
    try:
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True)
        rows_all, text_lines = [], []
        for sheet in wb.worksheets:
            for row in sheet.iter_rows(values_only=True):
                row_s = [str(c) if c is not None else "" for c in row]
                text_lines.append("\t".join(row_s))
                rows_all.append(row_s)
        full_text = "\n".join(text_lines)
        r.num_pages   = len(wb.sheetnames)
        r.num_chars   = len(full_text)
        r.num_tables  = len(wb.sheetnames)
        r.text_preview  = _preview(full_text)
        r.table_preview = rows_all[:5]
        r.success = True
        r.notes = "Docling does not natively support XLSX; used openpyxl fallback."
    except Exception as e:
        r.error = traceback.format_exc(limit=3)
    r.elapsed_sec = round(time.perf_counter() - t0, 3)
    return r


def parse_txt_fallback(path: str) -> ParseResult:
    r = ParseResult(file=path, doc_type="TXT")
    t0 = time.perf_counter()
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
        r.num_pages    = 1
        r.num_chars    = len(text)
        r.text_preview = _preview(text)
        r.toc_detected = _looks_like_toc(text)
        r.success = True
        r.notes = "Plain text read directly."
    except Exception as e:
        r.error = traceback.format_exc(limit=3)
    r.elapsed_sec = round(time.perf_counter() - t0, 3)
    return r


def parse_image_fallback(path: str) -> ParseResult:
    """Docling has some image support but struggles with image-only docs."""
    r = ParseResult(file=path, doc_type="IMAGE")
    t0 = time.perf_counter()
    try:
        # Attempt via Docling — it uses layout models internally
        result = parse_with_docling(path)
        result.notes = (
            "Docling attempted image parsing. "
            "Results are unreliable for image-only documents (MRI, ID cards). "
            "Use a vision model for best results."
        )
        return result
    except Exception as e:
        r.error = traceback.format_exc(limit=3)
        r.notes = "Vision model (GPT-4V / Claude / Gemini) recommended for image-only files."
    r.elapsed_sec = round(time.perf_counter() - t0, 3)
    return r


# ---------------------------------------------------------------------------
# Dispatcher
# Docling natively supports: PDF, DOCX, PPTX, HTML
# ---------------------------------------------------------------------------

DOCLING_NATIVE = {".pdf", ".docx", ".doc", ".pptx", ".ppt", ".html", ".htm"}
XLSX_TYPES     = {".xlsx", ".xls"}
TEXT_TYPES     = {".txt", ".csv", ".md"}
IMAGE_TYPES    = {".png", ".jpg", ".jpeg", ".tiff", ".tif"}


def parse_file(path: str) -> ParseResult:
    ext = Path(path).suffix.lower()
    if ext in DOCLING_NATIVE:
        return parse_with_docling(path)
    elif ext in XLSX_TYPES:
        return parse_xlsx_fallback(path)
    elif ext in TEXT_TYPES:
        return parse_txt_fallback(path)
    elif ext in IMAGE_TYPES:
        return parse_image_fallback(path)
    else:
        r = ParseResult(file=path, doc_type=ext.upper())
        r.error = f"Unsupported file type: {ext}"
        return r


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def print_report(results: list[ParseResult]) -> None:
    SEP = "─" * 70
    print(f"\n{'PDF PARSING TEST REPORT — Docling (IBM)':^70}")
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


def save_json(results: list[ParseResult], out: str = "docling_results.json") -> None:
    with open(out, "w", encoding="utf-8") as f:
        json.dump([asdict(r) for r in results], f, indent=2, default=str)
    print(f"\n  Results saved → {out}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description="Test Docling (IBM) on multiple document types.")
    ap.add_argument("files", nargs="*", help="Paths to files to parse")
    args = ap.parse_args()

    if not args.files:
        print("Usage:  python test_docling.py file1.pdf file2.docx ...")
        print("  No API key required — Docling is fully open-source.")
        return

    results = [parse_file(p) for p in args.files]
    print_report(results)
    save_json(results)


if __name__ == "__main__":
    main()
