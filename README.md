# Folio

A local research desk for Indian information technology and data protection legislation, covering four bundled government PDFs (`214` numbered provisions):

- **IT:** Information Technology Act, 2000 (historical copy; verify against subsequent amendments)
- **DPDP:** Digital Personal Data Protection Act, 2023
- **DPR:** Digital Personal Data Protection Rules, 2025
- **ITR:** Intermediary Guidelines and Digital Media Ethics Code Rules, 2021 (Feb 2026)

## Architecture

- **PDF Parser ([parse.py](parse.py)):** Extracts section numbers, headings (including DPDP margin headings), and section text using `pdftotext -layout`, filtering out page headers and amendment footnotes.
- **Database ([db.py](db.py)):** SQLite schema storing `docs`, `sections`, `chunks`, `matters` (research threads), and `notes` (questions and answers).
- **Local Embeddings & CPU Inference ([engine.py](engine.py)):** Quantized `all-MiniLM-L6-v2` ONNX embeddings for semantic search and quantized `Qwen2.5-0.5B-Instruct` (`model/qwen.gguf`) for local CPU passage selection without an external API key.
- **Web Interface ([app.py](app.py), [views/desk.html](views/desk.html)):** FastAPI backend and HTML UI with clickable citations pointing to the indexed provisions and source PDF pages.

## Running Locally

Requires Python 3.12, `poppler-utils` (`pdftotext`), and `model/qwen.gguf` (placed in `model/`, not tracked in git due to file size).

```sh
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765`.
