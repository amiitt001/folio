# Folio

A local research desk for Indian information technology and data protection legislation, indexing **214 numbered provisions** across four bundled government PDFs:

| Key | Document | Provisions | Notes |
| --- | --- | ---: | --- |
| `IT` | Information Technology Act, 2000 | 125 | Historical copy; verify against subsequent amendments |
| `DPDP` | Digital Personal Data Protection Act, 2023 | 43 | Uses coordinate crop + mapped margin headings (`MARGINS`) |
| `DPR` | Digital Personal Data Protection Rules, 2025 | 23 | Skips front TOC before `1. Short title and commencement` |
| `ITR` | Intermediary Guidelines and Digital Media Ethics Code Rules, 2021 (Feb 2026) | 23 | — |

---

## Architecture

### End-to-End Flow

```text
  corpus/*.pdf + sources
           │
           ▼  parse.py (pdftotext -layout)
  214 sections (num, title, page, body)
           │
           ▼  engine.index() + MiniLM ONNX (700-char chunks)
  SQLite (data/desk.db): docs, sections, chunks, matters, notes
           │
           ▼  POST /ask -> engine.retrieve() (cosine similarity, top 4 sections)
  Top section's chunks (up to 3 x 800 chars)
           │
           ▼  engine.select() -> Qwen2.5-0.5B GGUF (LlamaGrammar digit choice)
  Saved answer in notes + clickable citation (?view=library&s=...) + PDF page link
```

### Components

1. **PDF Parser ([parse.py](parse.py))**
   - Runs `pdftotext -layout` via `subprocess` to extract page-numbered text (`\f` page delimiters) from the four PDFs listed in [sources](sources).
   - Handles layout quirks across sources:
     - `DPDP`: crops the main text column (`-x 115 -y 84 -W 369 -H 735`) and assigns editorial titles from `MARGINS`.
     - `IT` & `DPR`: skips front table-of-contents lines before section `1`.
     - Filters out page numbers, `CHAPTER` / `PART` / `THE GAZETTE OF INDIA` headers, and amendment footnotes (`Ins. by`, `Subs. by`, `Omitted by`, `For the words`), and stops before schedules/appendices.
   - Run standalone (`python parse.py`) to verify the `214` extracted provisions.

2. **SQLite Storage ([db.py](db.py))**
   - Stores data in `DATA/desk.db` (defaults to `data/desk.db`, WAL journal mode enabled in `setup()`):
     - `docs(doc, name, path, url)` — registered source PDFs
     - `sections(id, doc, num, title, page, body)` — parsed provisions (`unique(doc, num)`)
     - `chunks(id, sid, passage, vector)` — 700-character passages and `float32` MiniLM embeddings
     - `matters(id, name)` — research threads (initialized with `1: General research`)
     - `notes(id, matter, q, result, ms, created)` — saved questions, JSON answer payloads, and query latency

3. **Embeddings & Local CPU Inference ([engine.py](engine.py), [settings.toml](settings.toml))**
   - **Embeddings (`encode`):** Runs quantized `all-MiniLM-L6-v2` ONNX (`model/model_quantized.onnx` + `model/tokenizer.json`, `max_length=256`, `CPUExecutionProvider`) with attention-mask mean pooling and L2 normalization.
   - **Chunking & Indexing (`chunks`, `index`):** Splits section bodies into 700-character slices and embeds `"{heading} {passage}"`.
   - **Retrieval (`retrieve`):** Computes dot-product cosine similarity against stored chunk vectors (optionally filtered by `scope`), returning the top 4 distinct sections.
   - **Excerpt Selection (`select`, `answer`):** Splits the top-ranked section (`body`) into up to three 800-character candidate passages and uses local quantized `Qwen2.5-0.5B-Instruct` (`model/qwen.gguf` via `llama-cpp-python`, `n_ctx=2048`, `n_threads=4`, constrained by `LlamaGrammar`) to pick option `1`, `2`, or `3` on CPU with no external API key. Setting `endpoint` in [settings.toml](settings.toml) with `MODEL_KEY` opts into a compatible remote chat-completions server instead.

4. **Web Backend & UI ([app.py](app.py), [views/desk.html](views/desk.html))**
   - FastAPI app initializing `setup()` in `lifespan`:
     - `GET /` — renders the `research` view (thread list, question form with document scope, Q&A cards with clickable citations and other matches) or `library` view (document filter, substring search, full provision reader, `/source/{doc}#page=...` PDF link).
     - `GET /source/{doc}` — streams the original PDF via `FileResponse`.
     - `POST /matter` — creates or switches a research thread.
     - `POST /ask` — runs `answer()`, records elapsed milliseconds, persists the JSON result to `notes`, and redirects (`303`) back to the thread.

---

## Repository Layout

```text
.
├── app.py                  # FastAPI routes and Jinja2 rendering
├── db.py                   # SQLite schema and initial corpus setup
├── engine.py               # MiniLM embeddings, vector retrieval, Qwen2.5 selection
├── parse.py                # PDF provision parser (214 provisions)
├── settings.toml           # Local/remote LLM inference configuration
├── sources                 # Source document IDs and publisher URLs
├── requirements.txt        # Python dependencies
├── corpus/                 # Bundled IT, DPDP, DPR, ITR PDFs
├── model/                  # MiniLM ONNX + tokenizer (qwen.gguf placed here, gitignored)
└── views/desk.html         # Research and Library UI template
```

---

## Running Locally

Requires Python 3.12, `poppler-utils` (`pdftotext`), and `Qwen2.5-0.5B-Instruct` (`qwen.gguf`, `q4_k_m`) placed at `model/qwen.gguf` (excluded from git via `.gitignore` due to its ~469 MB size).

```sh
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python parse.py
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765`. First startup indexes all four PDFs into `data/desk.db`.

---

## Current Scope & Limitations

- **Source snapshot:** `IT.pdf` is a historical Puducherry government copy and requires manual verification against subsequent amendments.
- **Retrieval & grounding:** Uses single-stage dense vector retrieval (`retrieve`) without BM25/FTS5 lexical fusion, passage-level citation verification, or an unsupported-question refusal gate.
- **License:** Bundled model artifacts are under `Apache-2.0` (see [Apache-2.0.txt](Apache-2.0.txt)).
