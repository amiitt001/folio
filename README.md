<p align="center"><img src="assets/folio.svg" width="104" height="104" alt="Folio logo"></p>
<h1 align="center">Folio</h1>
<p align="center">
  <img src="assets/tech/python.svg" width="32" height="32" alt="Python" title="Python"> &nbsp;
  <img src="assets/tech/fastapi.svg" width="32" height="32" alt="FastAPI" title="FastAPI"> &nbsp;
  <img src="assets/tech/sqlite.svg" width="32" height="32" alt="SQLite" title="SQLite"> &nbsp;
  <img src="assets/tech/numpy.svg" width="32" height="32" alt="NumPy" title="NumPy"> &nbsp;
  <img src="assets/tech/huggingface.svg" width="32" height="32" alt="Hugging Face" title="Hugging Face"> &nbsp;
  <img src="assets/tech/html5.svg" width="32" height="32" alt="HTML5" title="HTML5"> &nbsp;
  <img src="assets/tech/css3.svg" width="32" height="32" alt="CSS3" title="CSS3">
</p>

Folio is a local research app for Indian information technology and data protection law. Ask a question in plain English, compare matching provisions, and follow a citation to the page where the provision begins in the original PDF.

Folio indexes **214 numbered provisions across four government PDFs**. Search runs on your CPU without an API key. An optional language model selects an excerpt from the retrieved text so you can read the source’s own wording.

## Research workflow

1. **Ask a question.** In **Research**, choose the Digital Personal Data Protection Act, 2023 and ask *How can a Data Principal withdraw consent?*
2. **Compare matches.** In the bundled index, this question ranks **DPDP § 6 — Consent** first. Open the citation to read the full provision and check the PDF for context.
3. **Follow up.** Keep related questions in a named research thread. Use **Library** to search for a specific phrase or browse provisions by document.

## Tech stack

| Layer | Technology | Role |
| --- | --- | --- |
| Web server | Python 3.12, FastAPI, Uvicorn | Serve the app, handle questions and deliver PDFs |
| Interface | Jinja2, HTML, CSS | Render research threads, search results and the document reader |
| PDF extraction | Poppler (`pdftotext`), Python regular expressions | Extract numbered provisions and track their starting pages |
| Semantic search | all-MiniLM-L6-v2, ONNX Runtime, Hugging Face Tokenizers, NumPy | Embed questions and passages locally and rank them by cosine similarity |
| Excerpt selection | Qwen2.5-0.5B-Instruct, llama-cpp-python | Choose a passage from the highest-ranked provision on CPU |
| Storage | SQLite in WAL mode | Store provisions, embeddings, threads and saved results |

Python dependencies are pinned in [requirements.txt](requirements.txt).

## Quick start

Install Python 3.12 with virtual environment support and Poppler. On Ubuntu or Debian, install `poppler-utils`. On macOS, run `brew install poppler`. Building `llama-cpp-python` from source may also require a C/C++ compiler and CMake.

From the repository root on Linux or macOS, run the following commands.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python parse.py
python -m uvicorn app:app --host 127.0.0.1 --port 8765
```

The parser should report `Total provisions: 214`. On first startup, Folio builds the search index in `data/desk.db`. Once startup completes, open [Folio](http://127.0.0.1:8765).

### Enable local excerpts

The PDFs, MiniLM model and tokenizer are included in the repository. On the first local excerpt selection, Folio automatically downloads `qwen2.5-0.5b-instruct-q4_k_m.gguf` from [Qwen2.5-0.5B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/main) via `huggingface-hub` and saves it to `model/qwen.gguf`.

For offline environments, you can place the file manually:

1. Download the **Q4_K_M** file from [Qwen2.5-0.5B-Instruct-GGUF](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/main).
2. Rename the file to `qwen.gguf` and place it at `model/qwen.gguf`.
3. Leave `endpoint` empty in [settings.toml](settings.toml) and submit a new question.

Folio loads Qwen on demand. If the download fails or the model cannot be loaded, the research view displays **Model unavailable** and still lists matching provisions.

### Strict offline mode

To keep Folio strictly offline before your first launch, set `offline = true` in [settings.toml](settings.toml):

```toml
offline = true
```

`settings.toml` is loaded once at startup and `offline` must be a boolean (`true` or `false`); omitting the field defaults to `false`. Restart the server after changing [settings.toml](settings.toml).

When `offline = true`:

- **Remote endpoints are ignored.** Even if `endpoint` is configured, Folio will not contact it.
- **Automatic model downloads are disabled.** Folio will not download `qwen.gguf` from Hugging Face.
- **Local research still works.** Bundled MiniLM search, matching provisions, citations, saved threads and local PDF access remain available.
- **Optional local excerpts.** To enable excerpt selection offline, manually place the **Q4_K_M** file at `model/qwen.gguf` (as described above) and restart if needed.
- **Missing or failing local model.** If `model/qwen.gguf` is missing, cannot be loaded, or fails during inference, Folio shows an offline-specific status message instead of falling back to a remote endpoint or download, leaves the excerpt quote blank, and keeps all matching provisions and citations usable.

Offline mode governs Folio's own automatic research network activity. It does not block external **Publisher** links that you choose to open manually in the Library view. Initial Python dependency installation is also a separate setup step that may require internet access.

### Configure a remote model

To use a remote selector, set `endpoint` in [settings.toml](settings.toml) to a full OpenAI-compatible chat completions URL. Set `model` to the provider’s model ID and supply the API key through the `MODEL_KEY` environment variable. Restart the server after changing these settings.

**Privacy:** Remote selection sends the question and candidate excerpts to the configured provider. Embedding, retrieval and thread storage stay local.

## Document coverage

| ID | Bundled document | Provisions |
| --- | --- | ---: |
| IT | [Information Technology Act, 2000](corpus/IT.pdf) · historical copy | 125 |
| DPDP | [Digital Personal Data Protection Act, 2023](corpus/DPDP.pdf) | 43 |
| DPR | [Digital Personal Data Protection Rules, 2025](corpus/DPR.pdf) | 23 |
| ITR | [Intermediary Guidelines and Digital Media Ethics Code Rules, 2021](corpus/ITR.pdf) · February 2026 copy | 23 |

[corpus.toml](corpus.toml) lists the government URLs for these snapshots and how each PDF is read. To add a document, see [Adding a document](CONTRIBUTING.md#adding-a-document). Folio does not track amendments automatically. Check the original PDF and current official text before relying on a result, especially for the historical IT Act copy.

## How search works

- **Indexing.** [parse.py](parse.py) extracts provision numbers, headings, text and page references. [engine.py](engine.py) splits each provision into 700-character passages and embeds each passage with its heading.
- **Ranking.** Folio compares the question embedding with stored passage vectors, optionally restricting the search to one document. It returns up to four distinct provisions.
- **Selection.** The model sees previews of the first three 800-character excerpts from the top provision and chooses one by number. This can miss relevant text later in a long provision. Folio has no minimum relevance threshold, so even an unrelated question can return matches.
- **History.** [app.py](app.py) saves each question and result in SQLite and renders the thread through [views/desk.html](views/desk.html).

### Rebuilding the index

[db.py](db.py) skips document IDs already present in the database, so a newly added document is indexed on the next start. After changing a PDF, its settings in [corpus.toml](corpus.toml), the parser or the embedding model, start Folio with a fresh data directory to rebuild the index while preserving your existing research history.

```sh
DATA=data-rebuilt python -m uvicorn app:app --host 127.0.0.1 --port 8765
```

The new database starts with empty research history. Restart without the `DATA` override to return to the default database.

## Model license

The bundled MiniLM artifacts are distributed under the [Apache License 2.0](Apache-2.0.txt).

## For contributors

Folio is a Social Winter of Code Season 7 project, and first-time
contributors are welcome.

- Read [CONTRIBUTING.md](CONTRIBUTING.md) for setup, how to run the app,
  and the pull request process.
- Pick an open issue, **comment to claim it, and wait for assignment**
  before starting work.
- Good first contributions: parser/retrieval tests, documentation,
  search-quality reports with reproducible questions, and small UI fixes
  in `views/desk.html`.
- Please keep Folio local-first: no required API keys, light dependencies,
  and citations that stay faithful to the source PDFs.

Questions are welcome on the issue you are working on.
