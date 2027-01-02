"""Offline tests for citation parsing/resolution in the Library (issue #27)."""

import sqlite3

import pytest

from citation import parse_citation, resolve_citation

ROWS = [
    ("DPDP", "6", "Consent"),
    ("DPDP", "8", "General obligations of Data Fiduciary"),
    ("IT", "6", "Recognition of electronic records"),
    ("IT", "10A", "Validity of contracts formed through electronic means"),
    ("DPR", "3", "Notice by Data Fiduciary to Data Principal"),
    ("ITR", "3", "Due diligence by an intermediary"),
]


@pytest.fixture()
def db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "create table sections(id integer primary key,doc text,num text,"
        "title text,page int,body text,unique(doc,num))"
    )
    conn.executemany(
        "insert into sections(doc,num,title,page,body) values(?,?,?,1,'body')",
        ROWS,
    )
    yield conn
    conn.close()


@pytest.mark.parametrize(
    "query,expected",
    [
        ("DPDP § 6", ("DPDP", "§", "6")),
        ("  dpdp   §   6  ", ("DPDP", "§", "6")),
        ("IT Section 10A", ("IT", "section", "10A")),
        ("it section 10a", ("IT", "section", "10A")),
        ("DPR Rule 3", ("DPR", "rule", "3")),
        ("dpr  rule   3", ("DPR", "rule", "3")),
        ("DPDP Section 06", ("DPDP", "section", "6")),
        ("§ 6", (None, "§", "6")),
        ("Rule 3", (None, "rule", "3")),
        ("Section 6", (None, "section", "6")),
    ],
)
def test_parse_complete_citations(query, expected):
    assert parse_citation(query) == expected


@pytest.mark.parametrize(
    "query",
    [
        "consent",
        "withdraw consent at any time",
        "6",
        "DPDP consent",
        "section 6 of the DPDP Act",
        "",
    ],
)
def test_plain_text_is_not_a_citation(query):
    assert parse_citation(query) is None


@pytest.mark.parametrize(
    "query,doc,num",
    [
        ("DPDP § 6", "DPDP", "6"),
        ("IT Section 10A", "IT", "10A"),
        ("DPR Rule 3", "DPR", "3"),
        ("  dpdp § 6 ", "DPDP", "6"),
    ],
)
def test_resolve_examples(db, query, doc, num):
    result = resolve_citation(db, query)
    assert result["status"] == "found"
    assert [(m["doc"], m["num"]) for m in result["matches"]] == [(doc, num)]


def test_unknown_number_is_missing_not_a_different_provision(db):
    result = resolve_citation(db, "DPDP § 99")
    assert result["status"] == "missing"
    assert result["matches"] == []
    assert "DPDP § 99" in result["message"]


def test_conflicting_filter_does_not_open(db):
    result = resolve_citation(db, "DPDP § 6", doc_filter="IT")
    assert result["status"] == "conflict"
    assert [(m["doc"], m["num"]) for m in result["matches"]] == [("DPDP", "6")]
    assert "IT" in result["message"]


def test_matching_filter_opens(db):
    result = resolve_citation(db, "DPDP § 6", doc_filter="DPDP")
    assert result["status"] == "found"


def test_ambiguous_citation_offers_choices(db):
    result = resolve_citation(db, "§ 6")
    assert result["status"] == "ambiguous"
    assert {m["doc"] for m in result["matches"]} == {"DPDP", "IT"}


def test_filter_settles_ambiguous_citation(db):
    result = resolve_citation(db, "§ 6", doc_filter="IT")
    assert result["status"] == "found"
    assert result["matches"][0]["doc"] == "IT"


def test_plain_text_falls_through_to_phrase_search(db):
    result = resolve_citation(db, "withdraw consent")
    assert result == {"status": "none", "matches": [], "message": ""}


def test_wrong_marker_is_not_silently_resolved(db):
    result = resolve_citation(db, "DPR Section 3")
    assert result["status"] == "missing"
    assert result["matches"] == []
    assert "DPR Rule 3" in result["message"]
