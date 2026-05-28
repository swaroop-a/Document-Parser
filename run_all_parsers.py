"""
run_all_parsers.py
------------------
Unified benchmark runner — runs all five parsing frameworks against the
same set of documents and produces a side-by-side comparison report.

Usage:
    python run_all_parsers.py file1.pdf file2.docx ... [OPTIONS]

Options:
    --llama-key   <key>    LlamaCloud API key  (or LLAMA_CLOUD_API_KEY env var)
    --landing-key <key>    Landing AI API key  (or LANDING_AI_API_KEY env var)
    --unstructured-key <k> Unstructured key    (or UNSTRUCTURED_API_KEY env var)
    --skip        <names>  Comma-separated frameworks to skip, e.g. --skip dpt,unstructured
    --output      <dir>    Output directory for JSON results (default: ./results)

Frameworks run:
    1. PDFPlumber      — free, open source, no API key
    2. Docling (IBM)   — free, open source, no API key
    3. LlamaParse      — freemium, API key required
    4. Unstructured IO — freemium/local, optional API key
    5. Andrew Ng DPT   — paid (~$10/doc), API key required
"""

import os
import sys
import json
import time
import argparse
import importlib
from pathlib import Path
from dataclasses import asdict
from typing import Optional


# ---------------------------------------------------------------------------
# Dynamic imports of each framework script
# ---------------------------------------------------------------------------

def _import_script(name: str):
    """Import one of the sibling test_*.py files by module name."""
    import importlib.util
    here = Path(__file__).parent
    script = here / f"test_{name}.py"
    if not script.exists():
        raise FileNotFoundError(f"Script not found: {script}")
    spec = importlib.util.spec_from_file_location(name, script)
    mod  = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# Per-framework runner
# ---------------------------------------------------------------------------

FRAMEWORKS = {
    "pdfplumber":    {"label": "PDFPlumber",       "needs_key": False},
    "docling":       {"label": "Docling (IBM)",     "needs_key": False},
    "llamaparse":    {"label": "LlamaParse",        "needs_key": True,  "key_arg": "llama_key"},
    "unstructured":  {"label": "Unstructured IO",   "needs_key": False, "key_arg": "unstructured_key"},
    "dpt":           {"label": "Andrew Ng DPT",     "needs_key": True,  "key_arg": "landing_key"},
}


def run_framework(name: str, files: list[str], keys: dict, skip: set) -> list[dict]:
    if name in skip:
        print(f"\n  ⏭  Skipping {FRAMEWORKS[name]['label']}")
        return []

    meta = FRAMEWORKS[name]
    print(f"\n{'='*70}")
    print(f"  Running: {meta['label']}")
    print(f"{'='*70}")

    try:
        mod = _import_script(name)
    except FileNotFoundError as e:
        print(f"  ERROR: {e}")
        return []

    results = []
    for path in files:
        print(f"  → {Path(path).name}")
        try:
            if name == "pdfplumber":
                r = mod.parse_file(path)
            elif name == "docling":
                r = mod.parse_file(path)
            elif name == "llamaparse":
                api_key = keys.get("llama_key", "")
                if not api_key:
                    from dataclasses import dataclass
                    r = mod.ParseResult(file=path, doc_type="?")
                    r.error = "No LlamaCloud API key provided (--llama-key or LLAMA_CLOUD_API_KEY)"
                else:
                    r = mod.parse_file(path, api_key)
            elif name == "unstructured":
                api_key = keys.get("unstructured_key") or None
                r = mod.parse_file(path, api_key)
            elif name == "dpt":
                api_key = keys.get("landing_key", "")
                if not api_key:
                    r = mod.ParseResult(file=path, doc_type="?")
                    r.error = "No Landing AI API key provided (--landing-key or LANDING_AI_API_KEY)"
                else:
                    r = mod.parse_file(path, api_key)
            else:
                continue

            results.append(asdict(r))
        except Exception as e:
            results.append({
                "file": path, "framework": meta["label"],
                "success": False, "error": str(e),
            })

    return results


# ---------------------------------------------------------------------------
# Comparison report
# ---------------------------------------------------------------------------

def print_comparison(all_results: dict[str, list[dict]], files: list[str]) -> None:
    SEP  = "─" * 80
    SEP2 = "═" * 80

    print(f"\n{SEP2}")
    print(f"{'SIDE-BY-SIDE COMPARISON REPORT':^80}")
    print(SEP2)

    for path in files:
        fname = Path(path).name
        print(f"\n📄  {fname}")
        print(SEP)
        print(f"  {'Framework':<22} {'OK':>3}  {'Pages':>5}  {'Chars':>8}  {'Tables':>6}  {'Time(s)':>7}  {'Cost($)':>8}")
        print(f"  {'─'*22} {'─'*3}  {'─'*5}  {'─'*8}  {'─'*6}  {'─'*7}  {'─'*8}")

        for fw_name, results in all_results.items():
            label = FRAMEWORKS[fw_name]["label"]
            match = next((r for r in results if r.get("file") == path), None)
            if not match:
                print(f"  {label:<22} {'—':>3}  {'—':>5}  {'—':>8}  {'—':>6}  {'—':>7}  {'—':>8}")
                continue

            ok      = "✅" if match.get("success") else "❌"
            pages   = match.get("num_pages", 0)
            chars   = match.get("num_chars", 0)
            tables  = match.get("num_tables", 0)
            elapsed = match.get("elapsed_sec", 0.0)
            cost    = match.get("estimated_cost_usd", 0.0)
            cost_s  = f"${cost:.4f}" if cost else "—"

            print(f"  {label:<22} {ok:>3}  {pages:>5}  {chars:>8,}  {tables:>6}  {elapsed:>7.2f}  {cost_s:>8}")

            if match.get("error"):
                short_err = str(match["error"]).splitlines()[0][:60]
                print(f"  {'':22}    ⚠ {short_err}")

        print()

    print(SEP2)
    print(f"\n{'SUMMARY':^80}")
    print(SEP)
    for fw_name, results in all_results.items():
        label   = FRAMEWORKS[fw_name]["label"]
        passed  = sum(1 for r in results if r.get("success"))
        total   = len(results)
        avg_t   = (sum(r.get("elapsed_sec", 0) for r in results) / total) if total else 0
        total_c = sum(r.get("estimated_cost_usd", 0) for r in results)
        cost_s  = f"${total_c:.4f}" if total_c else "free"
        print(f"  {label:<22}  {passed}/{total} passed   avg {avg_t:.2f}s   total cost {cost_s}")
    print(SEP2)


def save_all_json(all_results: dict[str, list[dict]], out_dir: str) -> None:
    Path(out_dir).mkdir(parents=True, exist_ok=True)

    # One file per framework
    for fw_name, results in all_results.items():
        out = Path(out_dir) / f"{fw_name}_results.json"
        with open(out, "w") as f:
            json.dump(results, f, indent=2, default=str)

    # Combined
    combined = Path(out_dir) / "all_results.json"
    with open(combined, "w") as f:
        json.dump(all_results, f, indent=2, default=str)

    print(f"\n  Results saved to: {out_dir}/")
    print(f"  Combined file  : {combined}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(
        description="Benchmark all 5 parsing frameworks on the same documents.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("files", nargs="*", help="Files to parse")
    ap.add_argument("--llama-key",        default=os.getenv("LLAMA_CLOUD_API_KEY", ""))
    ap.add_argument("--landing-key",      default=os.getenv("LANDING_AI_API_KEY", ""))
    ap.add_argument("--unstructured-key", default=os.getenv("UNSTRUCTURED_API_KEY", ""))
    ap.add_argument("--skip",   default="", help="Comma-separated framework names to skip")
    ap.add_argument("--output", default="./results", help="Output directory")
    args = ap.parse_args()

    if not args.files:
        print("Usage:  python run_all_parsers.py file1.pdf file2.docx ... [options]")
        print("\nOptions:")
        print("  --llama-key   <key>   LlamaCloud API key")
        print("  --landing-key <key>   Landing AI (DPT) API key")
        print("  --skip dpt,unstructured  Skip expensive or unavailable frameworks")
        print("  --output ./results    Where to save JSON output")
        return

    skip = {s.strip().lower() for s in args.skip.split(",") if s.strip()}
    keys = {
        "llama_key":        args.llama_key,
        "landing_key":      args.landing_key,
        "unstructured_key": args.unstructured_key,
    }

    # Warn about DPT cost
    if "dpt" not in skip and args.landing_key:
        print(f"⚠️  DPT cost warning: ~$10/document × {len(args.files)} file(s) = "
              f"~${10 * len(args.files):.0f} estimated.")
        confirm = input("Continue with DPT? [y/N] ").strip().lower()
        if confirm != "y":
            skip.add("dpt")
            print("  DPT skipped.")

    all_results: dict[str, list[dict]] = {}
    for fw_name in FRAMEWORKS:
        all_results[fw_name] = run_framework(fw_name, args.files, keys, skip)

    print_comparison(all_results, args.files)
    save_all_json(all_results, args.output)


if __name__ == "__main__":
    main()
