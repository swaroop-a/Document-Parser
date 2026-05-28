"""
test_llamaparse.py
------------------
Testing script for LlamaParse across multiple document types.

Requirements:
    pip install llama-parse llama-index-core python-docx openpyxl

API key:
    Set env var:  export LLAMA_CLOUD_API_KEY="llx-..."
    Or pass --api-key <key> on the command line.
    Get a free key at: https://cloud.llamaindex.ai/
"""

import os
import sys
import json
import time
import asyncio
import argparse
import traceback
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
    framework: str = "LlamaParse"
    success: bool = False
    elapsed_sec: float = 0.0
    num_pages: int = 0
    num_tables: int = 0
    num_chars: int = 0
    text_preview: str = ""
    table_preview: list = field(default_factory=list)
    toc_detected: bool = False
    markdown_output: str = ""       # LlamaParse returns rich markdown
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
    """Count markdown table blocks (lines starting with |)."""
    import re
    return len(re.findall(r"(?m)^\|.+\|$", md))


def _extract_first_md_table(md: str) -> list:
    """Return rows of the first markdown table as lists of strings."""
    import re
    table_lines = []
    in_table = False
    rows = []
    for line in md.splitlines():
        if re.match(r"^\|", line):
            in_table = True
            # Skip separator rows like |---|---|
            if re.match(r"^\|[-| :]+\|$", line):
                continue
            cells = [c.strip() for c in line.strip("|").split("|")]
            rows.append(cells)
        elif in_table:
            break
    return rows[:5]


# ---------------------------------------------------------------------------
# LlamaParse core (supports PDF, DOCX, PPTX, HTML, images natively)
# ---------------------------------------------------------------------------

def _get_parser(api_key: str, verbose: bool = True):
    """Instantiate LlamaParse with recommended settings."""
    from llama_parse import LlamaParse
    return LlamaParse(
        api_key=api_key,
        result_type="markdown",     # rich structured output
        verbose=verbose,            # IMPORTANT: prevents timeout on large files
        num_workers=1,
        language="en",
    )


def parse_with_llamaparse(path: str, api_key: str) -> ParseResult:
    """Use LlamaParse for any natively supported type."""
    ext = Path(path).suffix.lower()
    r = ParseResult(file=path, doc_type=ext.lstrip(".").upper())
    t0 = time.perf_counter()
    try:
        parser = _get_parser(api_key)
        documents = parser.load_data(path)

        pages_text = [doc.text for doc in documents]
        full_text  = "\n\n".join(pages_text)

        r.num_pages    = len(documents)
        r.num_chars    = len(full_text)
        r.num_tables   = _count_md_tables(full_text)
        r.text_preview = _preview(full_text)
        r.markdown_output = full_text[:2000]    # first 2k chars of markdown
        r.toc_detected = _looks_like_toc(full_text)
        r.table_preview = _extract_first_md_table(full_text)
        r.success = True
    except Exception as e:
        r.error = traceback.format_exc(limit=4)
    r.elapsed_sec = round(time.perf_counter() - t0, 3)
    return r


# ---------------------------------------------------------------------------
# Fallbacks for types LlamaParse doesn't accept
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
        r.notes = "LlamaParse does not accept XLSX; used openpyxl fallback."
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
        r.notes = "Plain text read directly — LlamaParse would accept this but fallback is faster."
    except Exception as e:
        r.error = traceback.format_exc(limit=3)
    r.elapsed_sec = round(time.perf_counter() - t0, 3)
    return r


# ---------------------------------------------------------------------------
# Dispatcher
# LLAMAPARSE natively supports: PDF, DOCX, PPTX, HTML, images (png/jpg/tiff)
# ---------------------------------------------------------------------------

LLAMAPARSE_NATIVE = {".pdf", ".docx", ".doc", ".pptx", ".ppt",
                     ".html", ".htm", ".png", ".jpg", ".jpeg", ".tiff", ".tif"}
XLSX_TYPES        = {".xlsx", ".xls"}
TEXT_TYPES        = {".txt", ".csv", ".md"}


def parse_file(path: str, api_key: str) -> ParseResult:
    ext = Path(path).suffix.lower()
    if ext in LLAMAPARSE_NATIVE:
        r = parse_with_llamaparse(path, api_key)
        if ext in {".png", ".jpg", ".jpeg", ".tiff", ".tif"}:
            r.notes = (
                "LlamaParse can attempt image parsing but typically performs poorly "
                "on image-only documents (MRI, ID cards). Vision models recommended."
            )
        return r
    elif ext in XLSX_TYPES:
        return parse_xlsx_fallback(path)
    elif ext in TEXT_TYPES:
        return parse_txt_fallback(path)
    else:
        r = ParseResult(file=path, doc_type=ext.upper())
        r.error = f"Unsupported file type for LlamaParse: {ext}"
        return r


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def print_report(results: list[ParseResult]) -> None:
    SEP = "─" * 70
    print(f"\n{'PDF PARSING TEST REPORT — LlamaParse':^70}")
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


def save_json(results: list[ParseResult], out: str = "llamaparse_results.json") -> None:
    with open(out, "w", encoding="utf-8") as f:
        json.dump([asdict(r) for r in results], f, indent=2, default=str)
    print(f"\n  Results saved → {out}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description="Test LlamaParse on multiple document types.")
    ap.add_argument("files", nargs="*", help="Paths to files to parse")
    ap.add_argument("--api-key", default=os.getenv("LLAMA_CLOUD_API_KEY", ""),
                    help="LlamaCloud API key (or set LLAMA_CLOUD_API_KEY env var)")
    args = ap.parse_args()

    if not args.files:
        print("Usage:  python test_llamaparse.py file1.pdf file2.docx ... [--api-key llx-...]")
        return

    if not args.api_key:
        print("ERROR: No API key provided.\n"
              "  Set LLAMA_CLOUD_API_KEY env var or pass --api-key <key>\n"
              "  Free key: https://cloud.llamaindex.ai/")
        sys.exit(1)

    results = [parse_file(p, args.api_key) for p in args.files]
    print_report(results)
    save_json(results)


if __name__ == "__main__":
    main()
