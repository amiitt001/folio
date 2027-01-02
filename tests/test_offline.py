"""Regression tests for strict offline mode in engine.py and app.py."""

import asyncio
import io
import json
import sqlite3
import subprocess
import sys
import types
import urllib.request
from pathlib import Path

import pytest

from fastapi.templating import Jinja2Templates
import app
import db
import engine

REPO_ROOT = Path(__file__).resolve().parent.parent

SCHEMA = """
create table docs(doc text primary key,name text,path text,url text);
create table sections(
    id integer primary key,
    doc text,
    num text,
    title text,
    page int,
    body text,
    unique(doc, num)
);
create table chunks(
    id integer primary key,
    sid int,
    passage text,
    vector blob
);
create table matters(id integer primary key,name text unique);
create table notes(
    id integer primary key,
    matter int,
    q text,
    result text,
    ms int,
    created text default current_timestamp
);
insert into matters values(1,'General research');
"""

LONG_CONSENT_BODY = (
    "Consent of the Data Principal shall be free, specific, informed, unconditional and unambiguous. "
    + ("A" * 780)
    + " The Data Principal shall have the right to withdraw her consent at any time with comparable ease. "
    + ("B" * 780)
    + " Consequences of withdrawal shall be borne by the Data Principal."
)


class FakeGrammar:
    @classmethod
    def from_string(cls, grammar, verbose=False):
        return ("grammar", grammar, verbose)


class FakeLlama:
    def __init__(self, *, response_text="2", error=None, calls=None):
        self.response_text = response_text
        self.error = error
        self.calls = calls if calls is not None else []

    def __call__(self, grammar, prompt, temperature=0, max_tokens=1):
        self.calls.append((grammar, prompt, temperature, max_tokens))
        if self.error is not None:
            raise self.error
        return {"choices": [{"text": self.response_text}]}


def _install_fake_llama_cpp(monkeypatch, llama_factory):
    mod = types.ModuleType("llama_cpp")
    mod.Llama = llama_factory
    mod.LlamaGrammar = FakeGrammar
    monkeypatch.setitem(sys.modules, "llama_cpp", mod)
    return mod


def _install_fake_hf_hub(monkeypatch, download_fn):
    mod = types.ModuleType("huggingface_hub")
    mod.hf_hub_download = download_fn
    monkeypatch.setitem(sys.modules, "huggingface_hub", mod)
    return mod


def _install_forbidden_network(monkeypatch):
    calls = {"urlopen": 0, "hf_download": 0}

    def forbid_urlopen(*args, **kwargs):
        calls["urlopen"] += 1
        pytest.fail("urllib.request.urlopen must not be called in offline mode")

    def forbid_download(*args, **kwargs):
        calls["hf_download"] += 1
        pytest.fail("huggingface_hub.hf_hub_download must not be called in offline mode")

    monkeypatch.setattr(urllib.request, "urlopen", forbid_urlopen)
    _install_fake_hf_hub(monkeypatch, forbid_download)
    return calls


def _make_memory_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.execute(
        "insert into docs values(?,?,?,?)",
        ("DPDP", "Digital Personal Data Protection Act, 2023", "corpus/DPDP.pdf", "https://example.invalid/dpdp.pdf"),
    )
    engine.index(
        conn,
        "DPDP",
        {
            "6": ("Consent", 4, LONG_CONSENT_BODY),
            "8": (
                "General obligations of Data Fiduciary",
                6,
                "In the event of a personal data breach, the Data Fiduciary shall intimate the Board.",
            ),
        },
    )
    return conn


def _asgi_request(method, path, *, query_string=b"", body=b"", headers=None):
    sent = []
    sent_body = False

    async def receive():
        nonlocal sent_body
        if sent_body:
            return {"type": "http.request", "body": b"", "more_body": False}
        sent_body = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "query_string": query_string,
        "headers": headers or [],
    }
    asyncio.run(app.app(scope, receive, send))
    start = sent[0]
    payload = b"".join(m.get("body", b"") for m in sent[1:])
    return start["status"], dict(start.get("headers", [])), payload


@pytest.fixture(autouse=True)
def isolate_engine_state(monkeypatch):
    original_config = dict(engine.config)
    original_llm = engine.llm
    original_data = db.DATA
    try:
        yield
    finally:
        monkeypatch.undo()
        engine.config = original_config
        engine.llm = original_llm
        db.DATA = original_data


@pytest.fixture()
def isolated_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture()
def sample_db():
    conn = _make_memory_db()
    yield conn
    conn.close()


def _create_fake_model_file(base_dir):
    model_path = base_dir / "model" / "qwen.gguf"
    model_path.parent.mkdir(parents=True, exist_ok=True)
    model_path.write_bytes(b"fake-gguf")
    return model_path


def _options_for_consent():
    return list(engine.chunks(LONG_CONSENT_BODY, 800))[:3]


# --- 1. Offline enabled, local model missing ---


def test_offline_missing_local_model(monkeypatch, isolated_cwd, sample_db):
    calls = _install_forbidden_network(monkeypatch)
    monkeypatch.setattr(
        engine, "config", dict(model="Qwen2.5-0.5B-Instruct", endpoint="", timeout=35, offline=True)
    )
    monkeypatch.setattr(engine, "llm", None)
    # Block importing huggingface_hub entirely to prove offline mode exits before import.
    monkeypatch.setitem(sys.modules, "huggingface_hub", None)

    with pytest.raises(engine.OfflineModeError) as exc_info:
        engine.select("How can consent be withdrawn?", ["first", "second"])
    assert "Offline mode is enabled" in str(exc_info.value)
    assert "model/qwen.gguf" in str(exc_info.value)

    _install_fake_hf_hub(
        monkeypatch,
        lambda *a, **kw: (calls.__setitem__("hf_download", calls["hf_download"] + 1), pytest.fail("hf_hub_download called")),
    )
    result = engine.answer(sample_db, "How can a Data Principal withdraw consent?", scope="DPDP")
    assert set(result.keys()) == {"hits", "quote", "status"}
    assert result["quote"] == ""
    assert "Offline mode is enabled" in result["status"]
    assert "model/qwen.gguf" in result["status"]
    assert result["hits"]
    assert result["hits"][0]["doc"] == "DPDP"
    assert result["hits"][0]["num"] == "6"
    assert calls == {"urlopen": 0, "hf_download": 0}


# --- 2. Offline enabled, local model installed ---


def test_offline_installed_local_model(monkeypatch, isolated_cwd, sample_db):
    calls = _install_forbidden_network(monkeypatch)
    model_path = _create_fake_model_file(isolated_cwd)
    loaded = []
    infer_calls = []

    def fake_llama_cls(model_path, n_ctx, n_threads, verbose):
        loaded.append((model_path, n_ctx, n_threads, verbose))
        return FakeLlama(response_text="2", calls=infer_calls)

    _install_fake_llama_cpp(monkeypatch, fake_llama_cls)
    monkeypatch.setattr(
        engine, "config", dict(model="Qwen2.5-0.5B-Instruct", endpoint="", timeout=35, offline=True)
    )
    monkeypatch.setattr(engine, "llm", None)

    result = engine.answer(sample_db, "How can a Data Principal withdraw consent?", scope="DPDP")
    options = _options_for_consent()
    assert result["status"] == "Source extract"
    assert result["quote"] == options[1]
    assert loaded == [(str(Path("model/qwen.gguf")), 2048, 4, False)]
    assert model_path.exists()
    assert len(infer_calls) == 1
    assert calls == {"urlopen": 0, "hf_download": 0}


# --- 3. Offline enabled, configured remote endpoint, local model missing ---


def test_offline_ignores_endpoint_when_model_missing(monkeypatch, isolated_cwd, sample_db):
    calls = _install_forbidden_network(monkeypatch)
    monkeypatch.setattr(
        engine,
        "config",
        dict(
            model="Qwen2.5-0.5B-Instruct",
            endpoint="https://example.invalid/v1/chat/completions",
            timeout=35,
            offline=True,
        ),
    )
    monkeypatch.setattr(engine, "llm", None)

    result = engine.answer(sample_db, "How can a Data Principal withdraw consent?", scope="DPDP")
    assert result["quote"] == ""
    assert "Offline mode is enabled" in result["status"]
    assert "model/qwen.gguf" in result["status"]
    assert result["hits"]
    assert calls == {"urlopen": 0, "hf_download": 0}


# --- 4. Offline enabled, configured remote endpoint, installed local model ---


def test_offline_ignores_endpoint_and_uses_installed_local_model(monkeypatch, isolated_cwd, sample_db):
    calls = _install_forbidden_network(monkeypatch)
    _create_fake_model_file(isolated_cwd)
    infer_calls = []
    _install_fake_llama_cpp(monkeypatch, lambda **kwargs: FakeLlama(response_text="1", calls=infer_calls))
    monkeypatch.setattr(
        engine,
        "config",
        dict(
            model="Qwen2.5-0.5B-Instruct",
            endpoint="https://example.invalid/v1/chat/completions",
            timeout=35,
            offline=True,
        ),
    )
    monkeypatch.setattr(engine, "llm", None)

    result = engine.answer(sample_db, "How can a Data Principal withdraw consent?", scope="DPDP")
    options = _options_for_consent()
    assert result["status"] == "Source extract"
    assert result["quote"] == options[0]
    assert len(infer_calls) == 1
    assert calls == {"urlopen": 0, "hf_download": 0}


# --- 5. Offline enabled, installed model fails to load ---


def test_offline_installed_model_load_failure_no_fallback(monkeypatch, isolated_cwd, sample_db):
    calls = _install_forbidden_network(monkeypatch)
    _create_fake_model_file(isolated_cwd)

    def broken_llama(**kwargs):
        raise RuntimeError("corrupt GGUF")

    _install_fake_llama_cpp(monkeypatch, broken_llama)
    monkeypatch.setattr(
        engine,
        "config",
        dict(
            model="Qwen2.5-0.5B-Instruct",
            endpoint="https://example.invalid/v1/chat/completions",
            timeout=35,
            offline=True,
        ),
    )
    monkeypatch.setattr(engine, "llm", None)

    result = engine.answer(sample_db, "How can a Data Principal withdraw consent?", scope="DPDP")
    assert result["quote"] == ""
    assert "Offline mode is enabled" in result["status"]
    assert "could not be loaded" in result["status"]
    assert engine.llm is None
    assert result["hits"]
    assert calls == {"urlopen": 0, "hf_download": 0}


# --- 6. Offline enabled, local inference fails ---


@pytest.mark.parametrize(
    "response_text,error",
    [
        ("1", RuntimeError("inference boom")),
        ("not-a-digit", None),
    ],
)
def test_offline_local_inference_failure_no_fallback(monkeypatch, isolated_cwd, sample_db, response_text, error):
    calls = _install_forbidden_network(monkeypatch)
    _create_fake_model_file(isolated_cwd)
    _install_fake_llama_cpp(
        monkeypatch, lambda **kwargs: FakeLlama(response_text=response_text, error=error)
    )
    monkeypatch.setattr(
        engine,
        "config",
        dict(
            model="Qwen2.5-0.5B-Instruct",
            endpoint="https://example.invalid/v1/chat/completions",
            timeout=35,
            offline=True,
        ),
    )
    monkeypatch.setattr(engine, "llm", None)

    result = engine.answer(sample_db, "How can a Data Principal withdraw consent?", scope="DPDP")
    assert result["quote"] == ""
    assert "Offline mode is enabled" in result["status"]
    assert "selection failed" in result["status"]
    assert result["hits"]
    assert calls == {"urlopen": 0, "hf_download": 0}


# --- 7. Offline enabled, already initialized local selector ---


def test_offline_reuses_initialized_local_selector(monkeypatch, isolated_cwd, sample_db):
    calls = _install_forbidden_network(monkeypatch)
    infer_calls = []
    _install_fake_llama_cpp(monkeypatch, lambda **kwargs: pytest.fail("Llama should not be reloaded"))
    monkeypatch.setattr(engine, "llm", FakeLlama(response_text="2", calls=infer_calls))
    monkeypatch.setattr(
        engine,
        "config",
        dict(
            model="Qwen2.5-0.5B-Instruct",
            endpoint="https://example.invalid/v1/chat/completions",
            timeout=35,
            offline=True,
        ),
    )

    # Note: model/qwen.gguf intentionally does not exist in isolated_cwd.
    result = engine.answer(sample_db, "How can a Data Principal withdraw consent?", scope="DPDP")
    assert result["status"] == "Source extract"
    assert result["quote"] == _options_for_consent()[1]
    assert len(infer_calls) == 1
    assert calls == {"urlopen": 0, "hf_download": 0}


# --- 8. Offline disabled, configured remote endpoint ---


def test_offline_disabled_uses_remote_endpoint(monkeypatch, isolated_cwd):
    seen = []

    def fake_urlopen(req, timeout):
        seen.append((req.full_url, timeout, req.headers.get("Authorization")))
        body = json.dumps({"choices": [{"message": {"content": "2"}}]}).encode()
        return io.BytesIO(body)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setenv("MODEL_KEY", "test-key")
    monkeypatch.setattr(
        engine,
        "config",
        dict(
            model="Qwen2.5-0.5B-Instruct",
            endpoint="https://example.invalid/v1/chat/completions",
            timeout=12,
            offline=False,
        ),
    )

    choice = engine.select("consent withdrawal", ["a", "b"])
    assert choice == 2
    assert seen == [("https://example.invalid/v1/chat/completions", 12, "Bearer test-key")]


# --- 9. Offline disabled, missing model uses existing download behavior ---


def test_offline_disabled_downloads_missing_model(monkeypatch, isolated_cwd):
    cached = isolated_cwd / "cache" / "qwen.gguf"
    cached.parent.mkdir(parents=True)
    cached.write_bytes(b"downloaded-gguf")
    downloads = []
    infer_calls = []

    def fake_download(repo_id, filename):
        downloads.append((repo_id, filename))
        return str(cached)

    _install_fake_hf_hub(monkeypatch, fake_download)
    _install_fake_llama_cpp(monkeypatch, lambda **kwargs: FakeLlama(response_text="1", calls=infer_calls))
    monkeypatch.setattr(
        engine, "config", dict(model="Qwen2.5-0.5B-Instruct", endpoint="", timeout=35, offline=False)
    )
    monkeypatch.setattr(engine, "llm", None)

    choice = engine.select("consent", ["first", "second"])
    assert choice == 1
    assert downloads == [("Qwen/Qwen2.5-0.5B-Instruct-GGUF", "qwen2.5-0.5b-instruct-q4_k_m.gguf")]
    assert (isolated_cwd / "model" / "qwen.gguf").read_bytes() == b"downloaded-gguf"
    assert len(infer_calls) == 1


# --- 10. Missing offline key preserves default behavior ---


def test_missing_offline_setting_defaults_to_existing_behavior(monkeypatch, isolated_cwd):
    seen_remote = []

    def fake_urlopen(req, timeout):
        seen_remote.append(req.full_url)
        return io.BytesIO(json.dumps({"choices": [{"message": {"content": "1"}}]}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        engine,
        "config",
        dict(model="Qwen2.5-0.5B-Instruct", endpoint="https://example.invalid/chat", timeout=20),
    )
    assert engine.select("consent", ["one", "two"]) == 1
    assert seen_remote == ["https://example.invalid/chat"]

    cached = isolated_cwd / "cached-default.gguf"
    cached.write_bytes(b"gguf")
    downloads = []
    _install_fake_hf_hub(monkeypatch, lambda repo, name: (downloads.append((repo, name)), str(cached))[1])
    _install_fake_llama_cpp(monkeypatch, lambda **kwargs: FakeLlama(response_text="2"))
    monkeypatch.setattr(engine, "config", dict(model="Qwen2.5-0.5B-Instruct", endpoint="", timeout=20))
    monkeypatch.setattr(engine, "llm", None)
    assert engine.select("consent", ["one", "two"]) == 2
    assert downloads == [("Qwen/Qwen2.5-0.5B-Instruct-GGUF", "qwen2.5-0.5b-instruct-q4_k_m.gguf")]


# --- 11. Invalid non-boolean offline configuration is rejected ---


@pytest.mark.parametrize("bad_value", ["false", "true", 1, 0, None, []])
def test_invalid_non_boolean_offline_rejected_in_select(monkeypatch, bad_value):
    monkeypatch.setattr(
        engine, "config", dict(model="Qwen2.5-0.5B-Instruct", endpoint="", timeout=35, offline=bad_value)
    )
    with pytest.raises(ValueError, match="expected a boolean"):
        engine.select("consent", ["one"])


def test_invalid_non_boolean_offline_rejected_at_startup(tmp_path):
    (tmp_path / "settings.toml").write_text(
        'model = "Qwen2.5-0.5B-Instruct"\nendpoint = ""\ntimeout = 35\noffline = "false"\n'
    )
    proc = subprocess.run(
        [sys.executable, "-c", f"import sys; sys.path.insert(0, {str(REPO_ROOT)!r}); import engine"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode != 0
    assert "ValueError" in proc.stderr
    assert "expected a boolean" in proc.stderr


# --- 12. Existing generic error handling remains unchanged when offline disabled ---


def test_offline_disabled_generic_error_message_unchanged(monkeypatch, isolated_cwd, sample_db):
    def failing_urlopen(req, timeout):
        raise OSError("network down")

    monkeypatch.setattr(urllib.request, "urlopen", failing_urlopen)
    monkeypatch.setattr(
        engine,
        "config",
        dict(model="Qwen2.5-0.5B-Instruct", endpoint="https://example.invalid/chat", timeout=5, offline=False),
    )

    remote_result = engine.answer(sample_db, "How can a Data Principal withdraw consent?", scope="DPDP")
    assert remote_result["quote"] == ""
    assert remote_result["status"] == "Model unavailable. Review the matches below."
    assert remote_result["hits"]

    _create_fake_model_file(isolated_cwd)
    _install_fake_llama_cpp(monkeypatch, lambda **kwargs: (_ for _ in ()).throw(RuntimeError("load error")))
    monkeypatch.setattr(
        engine, "config", dict(model="Qwen2.5-0.5B-Instruct", endpoint="", timeout=5, offline=False)
    )
    monkeypatch.setattr(engine, "llm", None)

    local_result = engine.answer(sample_db, "How can a Data Principal withdraw consent?", scope="DPDP")
    assert local_result["quote"] == ""
    assert local_result["status"] == "Model unavailable. Review the matches below."
    assert local_result["hits"]


# --- 13. Offline search preserves matching provisions and citations ---


def test_offline_search_preserves_hits_and_citation_fields(monkeypatch, isolated_cwd, sample_db):
    calls = _install_forbidden_network(monkeypatch)
    monkeypatch.setattr(
        engine, "config", dict(model="Qwen2.5-0.5B-Instruct", endpoint="", timeout=35, offline=True)
    )
    monkeypatch.setattr(engine, "llm", None)

    result = engine.answer(sample_db, "How can a Data Principal withdraw consent?")
    assert result["quote"] == ""
    assert "Offline mode is enabled" in result["status"]
    assert [(h["doc"], h["num"]) for h in result["hits"]] == [("DPDP", "6"), ("DPDP", "8")]
    assert set(result["hits"][0].keys()) == {"sid", "doc", "num", "title", "text", "similarity"}
    assert calls == {"urlopen": 0, "hf_download": 0}


# --- 14. Persistence and HTML rendering preserve offline status and citation links ---


def test_ask_persists_and_renders_offline_status_and_citations(monkeypatch, tmp_path):
    calls = _install_forbidden_network(monkeypatch)
    monkeypatch.setattr(db, "DATA", tmp_path)
    monkeypatch.setattr(
        engine,
        "config",
        dict(
            model="Qwen2.5-0.5B-Instruct",
            endpoint="https://example.invalid/v1/chat/completions",
            timeout=35,
            offline=True,
        ),
    )
    monkeypatch.setattr(engine, "llm", None)
    monkeypatch.chdir(tmp_path)

    with db.connect() as conn:
        conn.executescript(SCHEMA)
        conn.execute(
            "insert into docs values(?,?,?,?)",
            ("DPDP", "Digital Personal Data Protection Act, 2023", "corpus/DPDP.pdf", "https://example.invalid/dpdp.pdf"),
        )
        engine.index(
            conn,
            "DPDP",
            {
                "6": ("Consent", 4, LONG_CONSENT_BODY),
                "8": ("General obligations of Data Fiduciary", 6, "Personal data breach intimation."),
            },
        )
        conn.commit()

    # Point Jinja2 at the repository templates while keeping cwd isolated in tmp_path.
    monkeypatch.setattr(app, "views", Jinja2Templates(directory=str(REPO_ROOT / "views")))
    assert not (tmp_path / "model" / "qwen.gguf").exists()

    form_body = b"m=1&q=How+can+a+Data+Principal+withdraw+consent%3F&scope=DPDP"
    status, headers, _ = _asgi_request(
        "POST",
        "/ask",
        body=form_body,
        headers=[(b"content-type", b"application/x-www-form-urlencoded")],
    )
    assert status == 303
    assert headers[b"location"] == b"/?m=1"

    with db.connect() as conn:
        note = conn.execute("select q, result from notes where matter=1").fetchone()
    saved = json.loads(note["result"])
    assert saved["quote"] == ""
    assert "Offline mode is enabled" in saved["status"]
    assert saved["hits"][0]["doc"] == "DPDP"
    assert saved["hits"][0]["num"] == "6"

    status, _, html_bytes = _asgi_request("GET", "/", query_string=b"m=1")
    html = html_bytes.decode()
    assert status == 200
    assert saved["status"] in html
    first_sid = saved["hits"][0]["sid"]
    assert f"/?m=1&view=library&s={first_sid}" in html
    assert "DPDP · § 6 — Consent" in html
    assert calls == {"urlopen": 0, "hf_download": 0}


# --- 15. Startup, indexing and retrieval make zero network/download calls ---


def test_startup_indexing_and_retrieval_never_use_network(monkeypatch, tmp_path):
    calls = _install_forbidden_network(monkeypatch)
    monkeypatch.setattr(db, "DATA", tmp_path)
    monkeypatch.setattr(
        engine,
        "config",
        dict(
            model="Qwen2.5-0.5B-Instruct",
            endpoint="https://example.invalid/v1/chat/completions",
            timeout=35,
            offline=True,
        ),
    )
    monkeypatch.setattr(
        db,
        "parse",
        lambda path, doc: {"1": ("Short title", 1, f"Sample provision text for {doc}.")},
    )

    db.setup()
    with db.connect() as conn:
        hits = engine.retrieve(conn, "Sample provision text", scope="DPDP")
    assert hits
    assert hits[0]["doc"] == "DPDP"
    assert hits[0]["num"] == "1"
    assert calls == {"urlopen": 0, "hf_download": 0}
