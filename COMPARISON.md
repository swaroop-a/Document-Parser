# PDF Parsing Frameworks — Comparison Table

> **Note:** All tools tested failed on image-dominant documents (MRI scans, ID cards). For those, use a multimodal vision model (GPT-4V, Claude, Gemini) as a fallback.

---

## Overall Rankings

| Rank | Tool | Open Source | Cost Model | Best For | Weaknesses |
|------|------|-------------|------------|----------|------------|
| 🥇 1 | **Andrew Ng's DPT** *(Document Pre-trained Transformer)* | ❌ Closed | 💸 Paid API (~$10/doc) | High-precision structure, large financial reports, visual grounding + bounding boxes, hierarchy & logo detection | Extremely expensive; needs chunk-size tuning for RAG; overkill for simple docs |
| 🥈 2 | **PDFPlumber** | ✅ Open source | 🆓 Free (no API key) | Exact numerical extraction, table of contents structure, RAG stability, budget projects | Classical/lightweight — no ML; struggles with complex layouts; no vision capabilities |
| 🥉 3 | **LlamaParse** *(by LlamaIndex)* | ❌ Closed | 🔓 Freemium (free tier + paid) | Complex one-page documents, medical reports & papers, clean table extraction | Times out on large files without "verbose" mode; less reliable on multi-page docs |
| 4 | **Docling** *(by IBM)* | ✅ Open source | 🆓 Free (no API key) | General document conversion, one-page documents, budget projects | "Messy" outputs on complex layouts; poor ToC handling; illogical extraction ordering |
| 5 | **Unstructured IO** | ❌ Closed | 🔓 Freemium (free tier + paid) | General-purpose parsing | Weakest overall; eliminates separators; low-quality extractions; no standout use case |
| — | **Vision Models** *(GPT-4V, Claude, Gemini)* | ❌ Closed | 💸 Paid API (variable) | Image-heavy docs (MRI, ID cards), minimal-text scans | High latency; higher cost per page |

---

## Ranking by Use Case

### 1. High-precision structure & large financial reports

| Place | Tool | Reason |
|-------|------|--------|
| 🥇 Winner | Andrew Ng's DPT | Breaks tables into structured cells; visual grounding with bounding boxes; one of the few to win in RAG after chunk-size tuning |
| 🥈 Runner-up | PDFPlumber | Neatest ToC output; only tool to return exact numerical values correctly in initial RAG testing |

### 2. One-page complex documents (medical reports / papers)

| Place | Tool | Reason |
|-------|------|--------|
| 🥇 Winner | LlamaParse | Excellent at complicated one-pagers; extracts information into clean, well-formatted tables |
| 🥈 Runner-up | Docling | Good results for one-page content, though extraction logic can be lacking |

### 3. RAG (Retrieval-Augmented Generation) stability

| Place | Tool | Reason |
|-------|------|--------|
| 🥇 Winner | PDFPlumber | Most stable throughout all testing; consistent results where advanced tools often failed |
| 🥈 Runner-up | Andrew Ng's DPT | Powerful, but only outperformed others after significant parameter optimisation (chunk size, k value) |

### 4. Budget-conscious projects

| Place | Tool | Reason |
|-------|------|--------|
| 🥇 Best options | PDFPlumber / Docling / LlamaParse | Free or freemium; no mandatory paid API |
| ⚠️ Avoid | Andrew Ng's DPT | ~$10 per document makes it prohibitively expensive for most projects |

### 5. Image-heavy documents (MRI scans, ID cards)

| Result | Detail |
|--------|--------|
| ❌ All PDF parsers failed | None of the tested frameworks performed well on image-dominant documents with minimal text |
| ✅ Recommended fallback | Use **Vision Models** (GPT-4V, Claude, Gemini) — accept the higher latency and cost |

---

## Access & Cost Summary

| Tool | Open Source | API Key Required | Estimated Cost |
|------|-------------|-----------------|----------------|
| Andrew Ng's DPT | ❌ No | ✅ Yes (mandatory) | ~$10 per document |
| PDFPlumber | ✅ Yes | ❌ No | Free |
| LlamaParse | ❌ No | ✅ Yes (for scale) | Free tier available |
| Docling (IBM) | ✅ Yes | ❌ No | Free |
| Unstructured IO | ❌ No | ✅ Yes (for full features) | Free tier available |
| Vision Models | ❌ No | ✅ Yes (mandatory) | Variable; higher cost |

---

## Key Takeaways

- **No single "magic box"** solution exists — the best tool depends on your use case, document complexity, and budget.
- **PDFPlumber** is the most reliable all-rounder for structured data and RAG pipelines at zero cost.
- **LlamaParse** shines specifically on complex one-pagers and table-heavy documents.
- **Andrew Ng's DPT** is the most technically advanced but comes at a steep price.
- **Docling** is a solid free option for general use, despite occasional messy outputs.
- **Unstructured IO** underperformed consistently and has no standout advantage in these tests.
- For **image-only documents**, skip PDF parsers entirely and use a vision model.