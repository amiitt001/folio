"""Offline unit tests for engine.chunks and engine.retrieve."""

import sqlite3

import numpy as np
import pytest

import engine


SCHEMA = """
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
"""


def _make_db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _insert_chunk(db, doc, num, title, passage, vector, page=1):
    row = db.execute(
        "select id from sections where doc=? and num=?", (doc, num)
    ).fetchone()
    if row is None:
        sid = db.execute(
            "insert into sections(doc,num,title,page,body) values(?,?,?,?,?)",
            (doc, num, title, page, passage),
        ).lastrowid
    else:
        sid = row["id"]
    vec = np.asarray(vector, dtype=np.float32)
    db.execute(
        "insert into chunks(sid,passage,vector) values(?,?,?)",
        (sid, passage, vec.tobytes()),
    )
    return sid


@pytest.fixture()
def corpus_db():
    db = _make_db()
    engine.index(
        db,
        "DPDP",
        {
            "6": (
                "Consent",
                1,
                "The Data Principal shall have the right to withdraw her consent at any time, with the ease of doing so being comparable to the ease with which such consent was given.",
            ),
            "8": (
                "General obligations of Data Fiduciary",
                2,
                "In the event of a personal data breach, the Data Fiduciary shall give the Board and each affected Data Principal intimation of such breach.",
            ),
            "13": (
                "Right of grievance redressal",
                3,
                "A Data Principal shall have the right to have readily available means of grievance redressal provided by a Data Fiduciary in respect of any act or omission.",
            ),
        },
    )
    engine.index(
        db,
        "IT",
        {
            "43": (
                "Penalty and compensation for damage to computer",
                4,
                "If any person without permission of the owner accesses a computer system and downloads or extracts any data, he shall be liable to pay damages by way of compensation.",
            ),
            "66": (
                "Computer related offences",
                5,
                "If any person dishonestly or fraudulently commits a cyber offence involving a computer resource, he shall be punishable with imprisonment or fine.",
            ),
        },
    )
    yield db
    db.close()


# --- engine.chunks tests ---


def test_chunks_empty_and_whitespace_return_nothing():
    assert list(engine.chunks("")) == []
    assert list(engine.chunks("   \n\t  ")) == []


def test_chunks_strips_and_keeps_short_body_in_one_chunk():
    result = list(engine.chunks("  section body text  ", size=700))
    assert result == ["section body text"]


def test_chunks_exact_multiple_produces_no_trailing_empty_chunk():
    body = "a" * 20
    result = list(engine.chunks(body, size=10))
    assert result == ["a" * 10, "a" * 10]


def test_chunks_splits_long_body_without_losing_characters():
    body = "  " + "".join(f"{i % 10}" for i in range(1500)) + "  "
    parts = list(engine.chunks(body))
    assert [len(p) for p in parts] == [700, 700, 100]
    assert "".join(parts) == body.strip()


def test_chunks_custom_size():
    parts = list(engine.chunks("abcdefghij", size=4))
    assert parts == ["abcd", "efgh", "ij"]


# --- engine.retrieve tests ---


def test_retrieve_empty_database_returns_empty_list(monkeypatch):
    db = _make_db()
    called = False

    def fail_encode(_texts):
        nonlocal called
        called = True
        raise AssertionError("encode should not be called when DB has no chunks")

    monkeypatch.setattr(engine, "encode", fail_encode)
    try:
        assert engine.retrieve(db, "How can consent be withdrawn?") == []
        assert not called
    finally:
        db.close()


def test_retrieve_unmatched_scope_returns_empty_list(corpus_db):
    assert engine.retrieve(corpus_db, "consent", scope="MISSING") == []


def test_retrieve_ranks_relevant_sections_first(corpus_db):
    hits = engine.retrieve(corpus_db, "How can a Data Principal withdraw consent?")
    assert len(hits) == 4
    assert hits[0]["doc"] == "DPDP"
    assert hits[0]["num"] == "6"

    sims = [h["similarity"] for h in hits]
    assert sims == sorted(sims, reverse=True)
    assert set(hits[0].keys()) == {"sid", "doc", "num", "title", "text", "similarity"}
    assert isinstance(hits[0]["similarity"], float)

    breach_hits = engine.retrieve(
        corpus_db, "What must a fiduciary do after a personal data breach?"
    )
    assert breach_hits[0]["doc"] == "DPDP"
    assert breach_hits[0]["num"] == "8"


def test_retrieve_respects_document_scope(corpus_db):
    hits = engine.retrieve(
        corpus_db,
        "How can a Data Principal withdraw consent?",
        scope="IT",
    )
    assert hits
    assert all(h["doc"] == "IT" for h in hits)
    assert len(hits) == 2


def test_retrieve_deduplicates_by_section_keeping_best_chunk(monkeypatch):
    db = _make_db()
    _insert_chunk(db, "DOC", "1", "Alpha", "low chunk", [0.1, 0.9, 0.0])
    _insert_chunk(db, "DOC", "1", "Alpha", "best chunk", [1.0, 0.0, 0.0])
    _insert_chunk(db, "DOC", "2", "Beta", "other section", [0.5, 0.5, 0.0])

    monkeypatch.setattr(
        engine, "encode", lambda _texts: np.array([[1.0, 0.0, 0.0]], dtype=np.float32)
    )
    try:
        hits = engine.retrieve(db, "alpha query")
    finally:
        db.close()

    assert [h["num"] for h in hits] == ["1", "2"]
    assert hits[0]["text"] == "best chunk"
    assert hits[0]["similarity"] == pytest.approx(1.0)
    assert hits[1]["similarity"] == pytest.approx(0.5)


def test_retrieve_caps_results_at_four_in_descending_order(monkeypatch):
    db = _make_db()
    scores = [0.2, 0.9, 0.4, 0.7, 0.1, 0.6]
    for idx, score in enumerate(scores, start=1):
        _insert_chunk(db, "DOC", str(idx), f"Section {idx}", f"text {idx}", [score, 0.0])

    monkeypatch.setattr(
        engine, "encode", lambda _texts: np.array([[1.0, 0.0]], dtype=np.float32)
    )
    try:
        hits = engine.retrieve(db, "query")
    finally:
        db.close()

    assert len(hits) == 4
    assert [h["num"] for h in hits] == ["2", "4", "6", "3"]
    assert [h["similarity"] for h in hits] == pytest.approx([0.9, 0.7, 0.6, 0.4])


def test_retrieve_unrelated_query_scores_lower_than_relevant_query(corpus_db):
    relevant = engine.retrieve(corpus_db, "How can a Data Principal withdraw consent?")
    unrelated = engine.retrieve(corpus_db, "bake sourdough bread recipe oven temperature")
    assert relevant[0]["similarity"] > unrelated[0]["similarity"]
