"""
test_unstructured.py
--------------------
Testing script for Unstructured IO across multiple document types.

Requirements (local mode — free, no API key):
    pip install "unstructured[all-docs]"
    # For full PDF support also install:
    pip install "unstructured[pdf]" poppler-utils tesseract-ocr

Requirements (API mode — free tier + paid):
    pip install unstructured-client
    export UNSTRUCTURED_API_KEY="your-key-here"
    Get a free key at: https://unstructured.io/

This script defaults to LOCAL mode (no API key).
Pass --api-key to switch to the hosted API.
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
    framework: str = "Unstructured IO"
    mode: str = "local"
    success: bool = False
    elapsed_sec: float = 0.0
    num_pages: int = 0
    num_tables: int = 0
    num_chars: int = 0
    num_elements: int = 0           # Unstructured returns a list of Elements
    element_types: dict = field(default_factory=dict)   # type → count
    text_preview: str = ""
    table_preview: list = field(default_factory=list)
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
    import re
    dot_leaders = len(re.findall(r"\.{4,}", text))
    page_refs   = len(re.findall(r"\b(page|pg\.?)\s*\d+", text, re.I))
    return (dot_leaders + page_refs) >= 3


def _summarise_elements(elements: list) -> tuple[dict, int, int, list]:
    """Return (type_counts, num_chars, num_tables, first_table_rows)."""
    type_counts = {}
    full_text   = []
    tables      = []

    for el in elements:
        t = type(el).__name__
        type_counts[t] = type_counts.get(t, 0) + 1
        text = getattr(el, "text", "") or ""
        full_text.append(text)
        if t == "Table":
            # Unstructured stores HTML table in metadata
            tables.append(el)

    joined = "\n".join(full_text)
    first_table_rows = []
    if tables:
        try:
            from html.parser import HTMLParser

            class _TP(HTMLParser):
                def __init__(self):
                    super().__init__()
                    self.rows, self._row = [], []
                def handle_starttag(self, tag, attrs):
                    if tag == "tr": self._row = []
                def handle_endtag(self, tag):
                    if tag == "tr" and self._row: self.rows.append(self._row)
                def handle_data(self, data):
                    d = data.strip()
                    if d: self._row.append(d)

            html = getattr(tables[0].metadata, "text_as_html", "") or ""
            if html:
                p = _TP(); p.feed(html)
                first_table_rows = p.rows[:5]
        except Exception:
            first_table_rows = [[getattr(tables[0], "text", "")[:100]]]

    return type_counts, len(joined), len(tables), joined, first_table_rows


# ---------------------------------------------------------------------------
# Local mode — uses installed unstructured library directly
# ---------------------------------------------------------------------------

def parse_local(path: str) -> ParseResult:
    ext = Path(path).suffix.lower()
    r = ParseResult(file=path, doc_type=ext.lstrip(".").upper(), mode="local")
    t0 = time.perf_counter()
    try:
        from unstructured.partition.auto import partition

        # strategy="hi_res" gives best results but is slower;
        # strategy="fast" is quicker but may miss structure
        elements = partition(filename=path, strategy="hi_res")

        type_counts, num_chars, num_tables, full_text, table_rows = _summarise_elements(elements)

        r.num_elements  = len(elements)
        r.num_chars     = num_chars
        r.num_tables    = num_tables
        r.element_types = type_counts
        r.text_preview  = _preview(full_text)
        r.table_preview = table_rows
        r.toc_detected  = _looks_like_toc(full_text)

        # Page count from metadata
        pages = set()
        for el in elements:
            pn = getattr(getattr(el, "metadata", None), "page_number", None)
            if pn: pages.add(pn)
        r.num_pages = max(pages) if pages else 0

        r.success = True
        r.notes = (
            "Unstructured returned elements list. "
            "Note: known to eliminate separators and produce lower-quality extractions "
            "vs other frameworks in benchmark tests."
        )
    except ImportError:
        r.error = (
            "unstructured not installed.\n"
            "Run: pip install 'unstructured[all-docs]'"
        )
    except Exception as e:
        r.error = traceback.format_exc(limit=4)
    r.elapsed_sec = round(time.perf_counter() - t0, 3)
    return r


# ---------------------------------------------------------------------------
# API mode — uses hosted Unstructured API (free tier + paid)
# ---------------------------------------------------------------------------

def parse_api(path: str, api_key: str) -> ParseResult:
    ext = Path(path).suffix.lower()
    r = ParseResult(file=path, doc_type=ext.lstrip(".").upper(), mode="api")
    t0 = time.perf_counter()
    try:
        import unstructured_client
        from unstructured_client.models import shared, operations

        client = unstructured_client.UnstructuredClient(
            api_key_auth=api_key,
            server_url="https://api.unstructuredapp.io",
        )

        with open(path, "rb") as f:
            data = f.read()

        req = operations.PartitionRequest(
            partition_parameters=shared.PartitionParameters(
                files=shared.Files(content=data, file_name=Path(path).name),
                strategy=shared.Strategy.HI_RES,
                languages=["eng"],
            ),
        )
        resp = client.general.partition(request=req)
        elements_raw = resp.elements or []

        # API returns dicts, not objects
        full_text  = "\n".join(e.get("text", "") for e in elements_raw)
        type_counts = {}
        for e in elements_raw:
            t = e.get("type", "Unknown")
            type_counts[t] = type_counts.get(t, 0) + 1

        table_rows = []
        for e in elements_raw:
            if e.get("type") == "Table":
                table_rows = [[e.get("text", "")[:100]]]
                break

        r.num_elements  = len(elements_raw)
        r.num_chars     = len(full_text)
        r.num_tables    = type_counts.get("Table", 0)
        r.element_types = type_counts
        r.text_preview  = _preview(full_text)
        r.table_preview = table_rows
        r.toc_detected  = _looks_like_toc(full_text)
        r.success = True
    except ImportError:
        r.error = "unstructured-client not installed. Run: pip install unstructured-client"
    except Exception as e:
        r.error = traceback.format_exc(limit=4)
    r.elapsed_sec = round(time.perf_counter() - t0, 3)
    return r


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------

SUPPORTED = {
    ".pdf", ".docx", ".doc", ".pptx", ".ppt",
    ".xlsx", ".xls", ".html", ".htm",
    ".txt", ".csv", ".md",
    ".png", ".jpg", ".jpeg", ".tiff", ".tif",
    ".eml", ".msg", ".epub",
}


def parse_file(path: str, api_key: Optional[str] = None) -> ParseResult:
    ext = Path(path).suffix.lower()
    if ext not in SUPPORTED:
        r = ParseResult(file=path, doc_type=ext.upper())
        r.error = f"Unsupported file type: {ext}"
        return r

    if ext in {".png", ".jpg", ".jpeg", ".tiff", ".tif"}:
        r = parse_local(path) if not api_key else parse_api(path, api_key)
        r.notes = (
            "Image parsing attempted. "
            "All PDF parsers (including Unstructured) perform poorly on image-only "
            "documents. Use a vision model for MRI/ID card type files."
        )
        return r

    if api_key:
        return parse_api(path, api_key)
    return parse_local(path)


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def print_report(results: list[ParseResult]) -> None:
    SEP = "─" * 70
    print(f"\n{'PDF PARSING TEST REPORT — Unstructured IO':^70}")
    print(SEP)
    for r in results:
        status = "✅ OK" if r.success else "❌ FAIL"
        print(f"\n{status}  {Path(r.file).name}  [{r.doc_type}]  (mode={r.mode})")
        print(f"  Time        : {r.elapsed_sec}s")
        print(f"  Pages       : {r.num_pages}")
        print(f"  Elements    : {r.num_elements}")
        print(f"  Characters  : {r.num_chars:,}")
        print(f"  Tables      : {r.num_tables}")
        print(f"  ToC found   : {r.toc_detected}")
        if r.element_types:
            breakdown = ", ".join(f"{k}={v}" for k, v in sorted(r.element_types.items(), key=lambda x: -x[1]))
            print(f"  Elements by type: {breakdown}")
        if r.text_preview:
            print(f"  Preview     : {r.text_preview[:120]!r}")
        if r.table_preview:
            print(f"  Table[0]    : {r.table_preview[0]}")
        if r.notes:
            print(f"  Note        : {r.notes}")
        if r.error:
            print(f"  Error       :\n{r.error}")
    print(f"\n{SEP}")
    passed = sum(1 for r in results if r.success)
    print(f"  Passed {passed}/{len(results)}")
    print(SEP)


def save_json(results: list[ParseResult], out: str = "unstructured_results.json") -> None:
    with open(out, "w", encoding="utf-8") as f:
        json.dump([asdict(r) for r in results], f, indent=2, default=str)
    print(f"\n  Results saved → {out}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description="Test Unstructured IO on multiple document types.")
    ap.add_argument("files", nargs="*", help="Paths to files to parse")
    ap.add_argument("--api-key", default=os.getenv("UNSTRUCTURED_API_KEY", ""),
                    help="Unstructured API key (optional; omit for local mode)")
    args = ap.parse_args()

    if not args.files:
        print("Usage:  python test_unstructured.py file1.pdf file2.docx ...")
        print("  No API key needed for local mode.")
        print("  Pass --api-key <key> to use the hosted API.")
        return

    api_key = args.api_key or None
    results = [parse_file(p, api_key) for p in args.files]
    print_report(results)
    save_json(results)


if __name__ == "__main__":
    main()
