import asyncio
import json
from urllib.parse import urlencode

import pytest

import app
import db


@pytest.fixture
def research_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path)
    with db.connect() as conn:
        conn.executescript("""
        create table matters(id integer primary key, name text unique);
        create table notes(id integer primary key, matter int, q text, result text,
                           ms int, created text default current_timestamp);
        insert into matters values(1, 'General research');
        """)
    calls = []

    def fake_answer(conn, q, scope):
        calls.append((q, scope))
        return {"quote": "stub"}

    monkeypatch.setattr(app, "answer", fake_answer)
    return calls


def post_question(q):
    # Match the existing route tests: call ASGI without starting the real index.
    sent = []
    body = urlencode({"m": 1, "q": q, "scope": "DPDP"}).encode()

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/ask",
        "query_string": b"",
        "headers": [(b"content-type", b"application/x-www-form-urlencoded")],
    }
    asyncio.run(app.app(scope, receive, send))
    return sent[0]


@pytest.mark.parametrize("question", ["   ", "  a  "])
def test_ask_rejects_short_trimmed_questions(question, research_db):
    assert post_question(question)["status"] == 422
    assert research_db == []
    with db.connect() as conn:
        assert conn.execute("select count(*) from notes").fetchone()[0] == 0


def test_ask_searches_and_saves_trimmed_question(research_db):
    response = post_question("  consent  ")
    assert response["status"] == 303
    assert dict(response["headers"])[b"location"] == b"/?m=1"
    assert research_db == [("consent", "DPDP")]
    with db.connect() as conn:
        notes = conn.execute("select matter, q, result from notes").fetchall()
    assert len(notes) == 1
    assert notes[0]["matter"] == 1
    assert notes[0]["q"] == "consent"
    assert json.loads(notes[0]["result"]) == {"quote": "stub"}
