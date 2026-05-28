"""
test_dpt.py
-----------
Testing script for Andrew Ng's DPT (Document Pre-trained Transformer)
via the landing.ai Document AI / agentic document intelligence API.

Requirements:
    pip install agentic-doc requests openpyxl python-docx

API key:
    export LANDING_AI_API_KEY="your-key-here"
    Or pass --api-key <key> on the command line.
    Get access at: https://landing.ai/document-ai

Cost warning:
    DPT is the most expensive parser tested — approximately $10 per document
    in benchmarks. Monitor your usage carefully.
"""

import os
import sys
import json
import time
import base64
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
    framework: str = "Andrew Ng DPT"
    success: bool = False
    elapsed_sec: float = 0.0
    num_pages: int = 0
    num_tables: int = 0
    num_chars: int = 0
    text_preview: str = ""
    table_preview: list = field(default_factory=list)
    toc_detected: bool = False
    bounding_boxes_detected: bool = False
    visual_elements_detected: bool = False     # logos, stamps, signatures
    markdown_output: str = ""
    raw_chunks: list = field(default_factory=list)   # structured chunk list (first 3)
    error: Optional[str] = None
    notes: str = ""
    estimated_cost_usd: float = 0.0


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


def _estimate_cost(num_pages: int, cost_per_page: float = 0.10) -> float:
    """Rough estimate: ~$10 per ~100 pages based on benchmarks."""
    return round(num_pages * cost_per_page, 4)


# ---------------------------------------------------------------------------
# DPT parser via agentic-doc SDK
# ---------------------------------------------------------------------------

def parse_with_dpt(path: str, api_key: str) -> ParseResult:
    ext = Path(path).suffix.lower()
    r = ParseResult(file=path, doc_type=ext.lstrip(".").upper())
    t0 = time.perf_counter()
    try:
        from agentic_doc.parse import parse_document

        # parse_document returns a list of Chunk objects with rich metadata
        chunks = parse_document(
            file_path=path,
            api_key=api_key,
        )

        # --- Aggregate results ---
        full_text    = []
        tables       = []
        pages        = set()
        has_bbox     = False
        has_visuals  = False
        chunk_dicts  = []

        VISUAL_TYPES = {"logo", "stamp", "signature", "figure", "chart", "image"}

        for chunk in chunks:
            text = getattr(chunk, "text", "") or getattr(chunk, "content", "") or ""
            full_text.append(text)

            chunk_type = str(getattr(chunk, "chunk_type", "") or "").lower()
            if chunk_type == "table":
                tables.append(chunk)
            if chunk_type in VISUAL_TYPES:
                has_visuals = True

            # Bounding box presence
            grounding = getattr(chunk, "grounding", None)
            if grounding:
                has_bbox = True

            # Page number
            page_num = getattr(chunk, "page", None) or getattr(
                getattr(chunk, "metadata", None), "page_number", None
            )
            if page_num:
                pages.add(int(page_num))

            # Collect for preview (first 3 chunks)
            if len(chunk_dicts) < 3:
                chunk_dicts.append({
                    "type":     chunk_type,
                    "text":     text[:200],
                    "page":     page_num,
                    "has_bbox": bool(grounding),
                })

        joined = "\n".join(full_text)
        r.num_chars               = len(joined)
        r.num_tables              = len(tables)
        r.num_pages               = max(pages) if pages else 0
        r.text_preview            = _preview(joined)
        r.toc_detected            = _looks_like_toc(joined)
        r.bounding_boxes_detected = has_bbox
        r.visual_elements_detected = has_visuals
        r.raw_chunks              = chunk_dicts
        r.estimated_cost_usd      = _estimate_cost(r.num_pages)

        # First table preview
        if tables:
            t0_table = tables[0]
            cells_raw = getattr(t0_table, "cells", None) or []
            if cells_raw:
                # cells is typically list of dicts with row_index, col_index, text
                rows_dict: dict[int, list] = {}
                for cell in cells_raw:
                    row_i = cell.get("row_index", 0)
                    rows_dict.setdefault(row_i, []).append(cell.get("text", ""))
                r.table_preview = [v for _, v in sorted(rows_dict.items())][:5]
            else:
                r.table_preview = [[getattr(t0_table, "text", "")[:100]]]

        r.notes = (
            "DPT provides visual grounding with bounding boxes — highest structural "
            f"accuracy of all tested parsers. Estimated cost: ${r.estimated_cost_usd:.2f} "
            "(~$10/100 pages). RAG performance requires chunk-size tuning."
        )
        r.success = True

    except ImportError:
        r.error = (
            "agentic-doc not installed.\n"
            "Run: pip install agentic-doc\n"
            "Docs: https://github.com/landing-ai/agentic-doc"
        )
    except Exception as e:
        r.error = traceback.format_exc(limit=4)
    r.elapsed_sec = round(time.perf_counter() - t0, 3)
    return r


# ---------------------------------------------------------------------------
# Fallbacks for unsupported types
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
        r.notes = "DPT does not natively handle XLSX; used openpyxl fallback (no API cost)."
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
        r.success = True
        r.notes = "Plain text read directly (no API cost)."
    except Exception as e:
        r.error = traceback.format_exc(limit=3)
    r.elapsed_sec = round(time.perf_counter() - t0, 3)
    return r


def parse_image_note(path: str) -> ParseResult:
    r = ParseResult(file=path, doc_type="IMAGE")
    r.error = (
        "DPT can process some image inputs but all tested PDF parsers fail on "
        "image-only documents (MRI, ID cards). Use a dedicated vision model instead."
    )
    r.notes = "Vision model (GPT-4V / Claude / Gemini) recommended."
    r.elapsed_sec = 0.0
    return r


# ---------------------------------------------------------------------------
# Dispatcher
# DPT natively supports: PDF, DOCX, images (when wrapped in PDF)
# ---------------------------------------------------------------------------

DPT_NATIVE  = {".pdf", ".docx", ".doc"}
XLSX_TYPES  = {".xlsx", ".xls"}
TEXT_TYPES  = {".txt", ".csv", ".md"}
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".tiff", ".tif"}


def parse_file(path: str, api_key: str) -> ParseResult:
    ext = Path(path).suffix.lower()
    if ext in DPT_NATIVE:
        return parse_with_dpt(path, api_key)
    elif ext in XLSX_TYPES:
        return parse_xlsx_fallback(path)
    elif ext in TEXT_TYPES:
        return parse_txt_fallback(path)
    elif ext in IMAGE_TYPES:
        return parse_image_note(path)
    else:
        r = ParseResult(file=path, doc_type=ext.upper())
        r.error = f"Unsupported file type: {ext}"
        return r


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def print_report(results: list[ParseResult]) -> None:
    SEP = "─" * 70
    total_cost = sum(r.estimated_cost_usd for r in results)
    print(f"\n{'PDF PARSING TEST REPORT — Andrew Ng DPT':^70}")
    print(SEP)
    for r in results:
        status = "✅ OK" if r.success else "❌ FAIL"
        print(f"\n{status}  {Path(r.file).name}  [{r.doc_type}]")
        print(f"  Time        : {r.elapsed_sec}s")
        print(f"  Pages       : {r.num_pages}")
        print(f"  Characters  : {r.num_chars:,}")
        print(f"  Tables      : {r.num_tables}")
        print(f"  ToC found   : {r.toc_detected}")
        print(f"  Bounding box: {r.bounding_boxes_detected}")
        print(f"  Visuals     : {r.visual_elements_detected}")
        print(f"  Est. cost   : ${r.estimated_cost_usd:.4f}")
        if r.text_preview:
            print(f"  Preview     : {r.text_preview[:120]!r}")
        if r.table_preview:
            print(f"  Table[0]    : {r.table_preview[0]}")
        if r.raw_chunks:
            print(f"  Chunks[0]   : {r.raw_chunks[0]}")
        if r.notes:
            print(f"  Note        : {r.notes}")
        if r.error:
            print(f"  Error       :\n{r.error}")
    print(f"\n{SEP}")
    passed = sum(1 for r in results if r.success)
    print(f"  Passed {passed}/{len(results)}")
    print(f"  Total estimated API cost: ${total_cost:.4f}")
    print(f"  ⚠️  DPT is ~$10 per document — monitor usage at landing.ai dashboard")
    print(SEP)


def save_json(results: list[ParseResult], out: str = "dpt_results.json") -> None:
    with open(out, "w", encoding="utf-8") as f:
        json.dump([asdict(r) for r in results], f, indent=2, default=str)
    print(f"\n  Results saved → {out}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(
        description="Test Andrew Ng's DPT on multiple document types.\n"
                    "WARNING: ~$10/document cost. Use sparingly."
    )
    ap.add_argument("files", nargs="*", help="Paths to files to parse")
    ap.add_argument("--api-key", default=os.getenv("LANDING_AI_API_KEY", ""),
                    help="Landing AI API key (or set LANDING_AI_API_KEY env var)")
    args = ap.parse_args()

    if not args.files:
        print("Usage:  python test_dpt.py file1.pdf file2.docx ... [--api-key <key>]")
        print("  ⚠️  Cost warning: approximately $10 per document.")
        return

    if not args.api_key:
        print("ERROR: No API key provided.\n"
              "  Set LANDING_AI_API_KEY env var or pass --api-key <key>\n"
              "  Get access: https://landing.ai/document-ai")
        sys.exit(1)

    print(f"⚠️  Cost warning: ~$10 per document. Processing {len(args.files)} file(s).")
    confirm = input("Continue? [y/N] ").strip().lower()
    if confirm != "y":
        print("Aborted.")
        return

    results = [parse_file(p, args.api_key) for p in args.files]
    print_report(results)
    save_json(results)


if __name__ == "__main__":
    main()
