"""Regression tests for literal wildcard matching in Library search."""

import asyncio
import re
import urllib.parse

import pytest

import app
import db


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
insert into matters values(2,'Wildcard thread');
"""

SECTIONS = [
    (1, "DOCA", "1", "Rate Ten Percent", 1, "The applicable rate is 10%."),
    (2, "DOCA", "2", "Rate One Hundred", 2, "The applicable rate is 100."),
    (3, "DOCA", "3", "User Name Underscore", 3, "The identifier is user_name."),
    (4, "DOCA", "4", "Username Plain", 4, "The identifier is username."),
    (5, "DOCA", "5", "Windows Path", 5, r"The path is C:\documents."),
    (6, "DOCA", "6", "Combined Literals", 6, r"Literal token: a\b%c_d and owner's note."),
    (7, "DOCA", "7", "Consent Provision", 7, "Consent may be withdrawn."),
    (8, "DOCB", "1", "Other Doc Percent", 1, "Discount is 50% for user_name entries."),
    (9, "DOCB", "2", "Other Doc Plain", 2, "Discount is 500 for username entries."),
    (10, "DOCA", "8", "Combined Decoy", 8, r"Wildcard decoy: a\bZcYd and a\b%cZd and a\b123c4d."),
    (11, "DOCA", "9", "UserXName Decoy", 9, "The identifier is userXname."),
]

# Jinja2 groupby('doc') orders groups alphabetically by doc, keeping id order within each group.
ALL_IDS = [1, 2, 3, 4, 5, 6, 7, 10, 11, 8, 9]
LINK_RE = re.compile(r'<p><a href="/\?m=(\d+)&view=library&s=(\d+)">')
COUNT_RE = re.compile(r"<p>(\d+) provisions</p>")


@pytest.fixture()
def library_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path)
    with db.connect() as conn:
        conn.executescript(SCHEMA)
        conn.executemany(
            "insert into docs values(?,?,?,?)",
            [
                ("DOCA", "Document A", "corpus/DOCA.pdf", ""),
                ("DOCB", "Document B", "corpus/DOCB.pdf", ""),
            ],
        )
        conn.executemany(
            "insert into sections(id,doc,num,title,page,body) values(?,?,?,?,?,?)",
            SECTIONS,
        )
        conn.commit()
    return tmp_path


def _get_library(query_string):
    # Call the ASGI app directly: TestClient would add an httpx dependency.
    sent = []

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "query_string": query_string,
        "headers": [],
    }
    asyncio.run(app.app(scope, receive, send))
    status = sent[0]["status"]
    body = b"".join(msg.get("body", b"") for msg in sent[1:]).decode()
    return status, body


def _search(q="", doc="", m=1):
    qs = urllib.parse.urlencode({"m": m, "view": "library", "doc": doc, "q": q}).encode()
    status, html = _get_library(qs)
    assert status == 200
    matches = LINK_RE.findall(html)
    ids = [int(sid) for _, sid in matches]
    matters = {int(mid) for mid, _ in matches}
    count_match = COUNT_RE.search(html)
    assert count_match is not None
    assert int(count_match.group(1)) == len(ids)
    return ids, matters, html


@pytest.mark.parametrize(
    "q,doc,expected",
    [
        # 1. Literal percent search (grouped by doc alphabetically, id order within each group)
        ("%", "", [1, 6, 10, 8]),
        # 2. Literal underscore search
        ("_", "", [3, 6, 8]),
        # 3. Multi-character query containing a percent sign
        ("10%", "", [1]),
        # 4. Multi-character query containing an underscore
        ("user_name", "", [3, 8]),
        # 5. Literal escape-character (backslash) search
        ("\\", "", [5, 6, 10]),
        (r"C:\documents", "", [5]),
        # 6. Combined escape character, percent, and underscore
        (r"a\b%c_d", "", [6]),
        # 7. Normal substring search
        ("applicable rate", "", [1, 2]),
        ("withdrawn", "", [7]),
        # 8. Case-insensitive SQLite LIKE behavior preserved
        ("CONSENT", "", [7]),
        ("USER_NAME", "", [3, 8]),
        # 9. Empty query returns all provisions ordered by id
        ("", "", ALL_IDS),
        # 10. No matching provisions
        ("nonexistent_phrase_xyz", "", []),
        # 11. Document-filtered wildcard search
        ("%", "DOCA", [1, 6, 10]),
        ("%", "DOCB", [8]),
        ("_", "DOCA", [3, 6]),
        ("user_name", "DOCB", [8]),
        # 12. Special characters like apostrophes handled safely via parameter binding
        ("owner's", "", [6]),
    ],
)
def test_library_search_matching(library_db, q, doc, expected):
    ids, _, _ = _search(q=q, doc=doc)
    assert ids == expected


@pytest.mark.parametrize(
    "raw_qs,expected",
    [
        # 13. URL-encoded %, _, and \ reaching the Library route directly
        (b"m=2&view=library&q=10%25", [1]),
        (b"m=2&view=library&q=user%5Fname", [3, 8]),
        (b"m=2&view=library&q=C%3A%5Cdocuments", [5]),
    ],
)
def test_library_search_url_encoded_and_preserves_matter(library_db, raw_qs, expected):
    status, html = _get_library(raw_qs)
    assert status == 200
    matches = LINK_RE.findall(html)
    assert [int(sid) for _, sid in matches] == expected
    assert {int(mid) for mid, _ in matches} == {2}


def test_library_direct_citation_navigation(library_db):
    status, html = _get_library(b"m=2&view=library&s=1")
    assert status == 200
    assert "DOCA · 1" in html
    assert "Rate Ten Percent" in html
    assert "The applicable rate is 10%." in html
    assert '/?view=library&m=2&doc=DOCA' in html
