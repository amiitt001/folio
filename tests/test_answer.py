import sqlite3
from contextlib import closing
from unittest.mock import Mock

import pytest

import engine


@pytest.fixture
def db(monkeypatch):
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.execute("create table sections(id integer primary key, body text)")
        conn.execute("insert into sections values(1, 'First excerpt.')")
        conn.execute("insert into sections values(2, 'Second excerpt.')")
        monkeypatch.setattr(engine, "select", Mock(return_value=0))
        yield conn


@pytest.fixture
def hits(monkeypatch):
    matches = [{"sid": 1, "doc": "A", "num": "1"}, {"sid": 2, "doc": "B", "num": "2"}]
    monkeypatch.setattr(engine, "retrieve", lambda db, q, scope: matches.copy())
    return matches


def test_no_matches(db, monkeypatch):
    monkeypatch.setattr(engine, "retrieve", lambda db, q, scope: [])
    assert engine.answer(db, "question") == {
        "hits": [],
        "quote": "",
        "status": "No matches found.",
    }
    engine.select.assert_not_called()


@pytest.mark.parametrize("selection", [0, 2])
def test_skipped_excerpt_keeps_matches(db, hits, selection):
    engine.select.return_value = selection
    result = engine.answer(db, "question")
    engine.select.assert_called_once_with("question", ["First excerpt."])
    assert result["hits"] == hits
    assert result["quote"] == ""
    assert result["status"] == "No excerpt selected. Review Other matches below."


def test_empty_section_keeps_matches(db, hits):
    db.execute("update sections set body = '' where id = 1")
    result = engine.answer(db, "question")
    engine.select.assert_not_called()
    assert result["hits"] == hits
    assert result["quote"] == ""
    assert result["status"] == "No excerpt selected. Review Other matches below."


def test_selector_error(db, hits):
    engine.select.side_effect = RuntimeError("offline")
    result = engine.answer(db, "question")
    assert result["hits"] == hits
    assert result["quote"] == ""
    assert result["status"] == "Model unavailable. Review the matches below."


def test_valid_selection(db, hits):
    engine.select.return_value = 1
    result = engine.answer(db, "question")
    assert result["hits"] == hits
    assert result["quote"] == "First excerpt."
    assert result["status"] == "Source extract"
