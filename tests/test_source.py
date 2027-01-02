import asyncio
import json

import pytest

import app
import db


@pytest.fixture
def indexed_pdfs(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path)
    pdf = tmp_path / "IT.pdf"
    content = b"%PDF-1.4\n% Folio test document\n%%EOF\n"
    pdf.write_bytes(content)
    with db.connect() as conn:
        conn.execute("create table docs(doc text primary key,name text,path text,url text)")
        conn.executemany(
            "insert into docs values(?,?,?,?)",
            [
                ("DPDP", "Missing document", str(tmp_path / "DPDP.pdf"), ""),
                ("IT", "Existing document", str(pdf), ""),
            ],
        )
    return content


def get(path):
    # Call ASGI directly, avoiding a new HTTP client dependency and index setup.
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "method": "GET",
        "path": path,
        "query_string": b"",
        "headers": [],
    }
    asyncio.run(app.app(scope, receive, send))
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return sent[0]["status"], dict(sent[0]["headers"]), body


def test_source_missing_indexed_pdf(indexed_pdfs):
    status, _, body = get("/source/DPDP")
    assert status == 404
    assert json.loads(body) == {"detail": "Indexed PDF is missing"}


def test_source_unknown_document(indexed_pdfs):
    status, _, _ = get("/source/UNKNOWN")
    assert status == 404


def test_source_existing_pdf(indexed_pdfs):
    status, headers, body = get("/source/IT")
    assert status == 200
    assert headers[b"content-type"] == b"application/pdf"
    assert body == indexed_pdfs
