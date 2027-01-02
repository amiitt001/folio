# Contributing to Folio

Welcome! Folio is a local research app for Indian information technology and
data protection law. It indexes 214 numbered provisions across four government
PDFs and lets you ask questions, compare matching provisions, and follow a
citation back to the original PDF — all on your own machine, with no API key.

First-time contributors are very welcome. This guide gets you from clone to
pull request.

## Before you start (SWoC contributors)

Folio is a Social Winter of Code Season 7 project.

1. **Pick an open issue** labelled for SWoC, or open a new issue describing
   what you want to work on.
2. **Comment on the issue to claim it** — a short comment with your approach
   is enough.
3. **Wait for assignment** from the Project Admin before starting work or
   opening a pull request. This avoids two people building the same thing.
4. If you get stuck, comment on the issue — asking questions is encouraged.
   If you can no longer work on an assigned issue, say so on the issue so it
   can be reassigned.

## Setup

You need Python 3.12 (with virtual environment support) and Poppler
(`pdftotext`). On Ubuntu/Debian: `sudo apt install poppler-utils`.
On macOS: `brew install poppler`. Building `llama-cpp-python` from source may
also need a C/C++ compiler and CMake.

```sh
git clone https://github.com/amiitt001/folio.git
cd folio
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python parse.py
```

The parser should report `Total provisions: 214`. If it does not, something
is off with Poppler or the corpus — open an issue with your output.

## Run the app

```sh
python -m uvicorn app:app --host 127.0.0.1 --port 8765
```

On first startup Folio builds the search index in `data/desk.db`. Then open
http://127.0.0.1:8765.

Good first check: choose the Digital Personal Data Protection Act, 2023 and
ask *How can a Data Principal withdraw consent?* — DPDP § 6 (Consent) should
rank first.

Notes:

- The MiniLM model, tokenizer, and PDFs are bundled in the repo. The optional
  Qwen excerpt model downloads on first use to `model/qwen.gguf`; if that
  fails, the app still lists matching provisions and shows
  **Model unavailable**. Search itself needs no network and no API key.
- After changing a PDF, its settings in `corpus.toml`, the parser, or the embedding model, rebuild the index
  with a fresh data directory:
  `DATA=data-rebuilt python -m uvicorn app:app --host 127.0.0.1 --port 8765`

## Project layout

| File | Role |
| --- | --- |
| `app.py` | FastAPI routes: research desk, ask, matters (threads), PDF source |
| `engine.py` | MiniLM embeddings (ONNX), chunking, retrieval, Qwen excerpt selection |
| `parse.py` | Extracts numbered provisions from the corpus PDFs via `pdftotext` |
| `db.py` | SQLite schema and index setup |
| `views/desk.html` | Jinja2 template for the whole interface |
| `corpus/` | The four bundled government PDFs |
| `corpus.toml` | Settings for each document: name, file, source URL, how to read it |
| `settings.toml` | Optional remote model endpoint configuration |

## Adding a document

A new PDF needs an entry in `corpus.toml` and no code changes.

1. Put the PDF in `corpus/`. It needs selectable text (not a scan) and
   numbered provisions, such as `1. Short title.—`.
2. Add a table to `corpus.toml`. The name in brackets is the document ID used
   in citations:

   ```toml
   [CERT]
   name = "CERT-In Rules, 2013"
   path = "corpus/CERT.pdf"
   url = "https://example.gov.in/cert-in-rules.pdf"
   unit = "Rule"
   last = 20
   ```

   Only `name`, `path` and `url` are required. The comments at the top of
   `corpus.toml` explain every setting.
3. Run `python parse.py` and check the count for your document. If it is off:
   - Footnotes or dates counted as provisions: set `last`.
   - Text taken from the table of contents: set `start`.
   - Side notes mixed into the text: set `area`.
   - Wrong headings: list the right ones under `[CERT.titles]`.
4. Start the app. The new document is indexed on startup, and the existing
   index and research history are kept. Ask a question with your document
   selected, then open the citation and compare it with the PDF.

If you changed the settings after the document was indexed, rebuild with a
fresh data directory as described above.

To bundle the document with Folio, also update the provision totals in
`README.md`, this file and `.github/workflows/ci.yml`.

## Tests

There is no test suite yet — adding one is a great first contribution (see
the open issues). Until then, before opening a pull request please verify:

1. `python parse.py` still reports `Total provisions: 214`
   (IT 125, DPDP 43, DPR 23, ITR 23), unless your change intentionally alters
   parsing — then explain the new counts in the PR.
2. The app starts and the DPDP consent question above still ranks § 6 first.
3. If you touched `views/desk.html`, load the page and click through
   Research and Library views.

If you add tests, put them in `tests/` and make sure `pytest` passes without
network access or the Qwen model download.

## Code style

- Match the existing style: small modules, plain functions, no new framework.
- Keep dependencies light. Do not add a dependency without discussing it in
  the issue first — Folio must keep running offline on a modest laptop.
- No API keys or secrets in code or commits. The optional remote model key
  comes from the `MODEL_KEY` environment variable only.
- Legal text is quoted from source PDFs. Never paraphrase or "fix" provision
  text; citations must stay faithful to the original.

## Pull requests

1. Fork the repo and create a branch from `main`
   (e.g. `fix/library-search`, `test/parse-counts`).
2. Keep the PR focused on one issue. Link the issue in the PR description
   (`Closes #123`).
3. Describe what changed, how you verified it (commands + output), and add a
   screenshot for UI changes.
4. Be ready for review comments — they are about the code, not about you.

## Reporting bugs and ideas

Use the issue templates. For search-quality reports, include the exact
question, the document scope you selected, what ranked first, and what you
expected — that makes ranking bugs reproducible.

Thank you for helping make Indian law easier to research.
