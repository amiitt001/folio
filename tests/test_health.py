import asyncio
import json
import sqlite3

import pytest

import app
import db


@pytest.fixture
def three_provisions(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path)
    with db.connect() as conn:
        conn.execute("create table sections(id integer primary key)")
        conn.executemany("insert into sections values(?)", [(1,), (2,), (3,)])


def get(path):
    # Call the ASGI app directly: TestClient would add an httpx dependency.
    sent = []

    async def receive():
        return {"type": "http.request", "body": b""}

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
    return sent[0]["status"], json.loads(sent[1]["body"])


def test_health(three_provisions):
    assert get("/health") == (200, {"status": "ok", "provisions": 3})


def test_health_database_error(monkeypatch):
    class BrokenDB:
        def execute(self, sql):
            raise sqlite3.OperationalError("no such table: sections")

        def close(self):
            pass

    monkeypatch.setattr(app, "connect", BrokenDB)
    assert get("/health") == (503, {"status": "error", "provisions": 0})
