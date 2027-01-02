"""Offline tests for exact excerpt pages in engine.answer (issue #28)."""

import json
import sqlite3

import engine

BODY = "a" * 800 + "b" * 800 + "c" * 100
# First 800-char excerpt on page 4, second on page 5, tail also page 5.
SPANS = [[0, 800, 4], [800, len(BODY), 5]]


def _db(spans):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "create table sections(id integer primary key,doc text,num text,"
        "title text,page int,body text,page_spans text)"
    )
    conn.execute(
        "insert into sections values(1,'DPDP','6','Consent',4,?,?)",
        (BODY, json.dumps(spans) if spans else None),
    )
    return conn


def _answer(monkeypatch, spans, choice):
    monkeypatch.setattr(
        engine,
        "retrieve",
        lambda db, q, scope="": [
            dict(sid=1, doc="DPDP", num="6", title="Consent",
                 text=BODY[:700], similarity=1.0)
        ],
    )
    monkeypatch.setattr(engine, "select", lambda q, options: choice)
    return engine.answer(_db(spans), "consent?")


def test_quote_on_page_two_of_provision(monkeypatch):
    result = _answer(monkeypatch, SPANS, choice=2)
    assert result["quote"] == "b" * 800
    assert result["quote_exact"] is True
    assert (result["quote_page_start"], result["quote_page_end"]) == (5, 5)
    assert result["quote_page_label"] == "page 5"


def test_quote_spanning_pages(monkeypatch):
    spans = [[0, 400, 4], [400, len(BODY), 5]]
    result = _answer(monkeypatch, spans, choice=1)
    assert result["quote_exact"] is True
    assert (result["quote_page_start"], result["quote_page_end"]) == (4, 5)
    assert result["quote_page_label"] == "pages 4–5"


def test_legacy_index_falls_back_to_provision_start(monkeypatch):
    result = _answer(monkeypatch, None, choice=2)
    assert result["quote_exact"] is False
    assert result["quote_page_start"] == 4
    assert "exact excerpt page unavailable" in result["quote_page_label"]
