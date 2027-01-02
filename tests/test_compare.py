import asyncio
from urllib.parse import urlencode

import pytest

import app
import db


@pytest.fixture
def library_corpus(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path)
    with db.connect() as conn:
        conn.executescript("""
            create table docs(doc text primary key, name text, path text, url text);
            create table sections(id integer primary key, doc text, num text, title text, page int, body text, unique(doc, num));
            create table matters(id integer primary key, name text unique);
            create table notes(id integer primary key, matter int, q text, result text, ms int, created text default current_timestamp);
        """)
        conn.executemany(
            "insert into docs values(?,?,?,?)",
            [
                ("DPDP", "Digital Personal Data Protection Act, 2023", "corpus/DPDP.pdf", "https://example.com/dpdp"),
                ("DPR", "DPDP Rules, 2025", "corpus/DPR.pdf", "https://example.com/dpr"),
            ],
        )
        conn.executemany(
            "insert into sections values(?,?,?,?,?,?)",
            [
                (1, "DPDP", "6", "Consent", 8, "Consent given by the Data Principal shall be free and specific."),
                (2, "DPR", "6", "Reasonable security safeguards", 5, "A Data Fiduciary shall protect personal data with encryption."),
                (3, "DPDP", "7", "Certain legitimate uses", 10, "A Data Fiduciary may process personal data for specified uses."),
            ],
        )
        conn.executemany(
            "insert into matters values(?,?)",
            [(1, "General research"), (2, "Consent review")],
        )


def get_html(params):
    sent = []

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        sent.append(message)

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "query_string": urlencode(params).encode(),
        "headers": [],
    }
    asyncio.run(app.app(scope, receive, send))
    return sent[0]["status"], sent[1]["body"].decode()


def test_compare_two_documents_same_provision_number(library_corpus):
    status, html = get_html({"view": "library", "m": 2, "c1": 1, "c2": 2})
    assert status == 200
    assert "Digital Personal Data Protection Act, 2023" in html
    assert "DPDP Rules, 2025" in html
    assert "§ 6 — Consent" in html
    assert "Rule 6 — Reasonable security safeguards" in html
    assert "Consent given by the Data Principal shall be free and specific." in html
    assert "A Data Fiduciary shall protect personal data with encryption." in html
    assert "/source/DPDP#page=8" in html
    assert "/source/DPR#page=5" in html


def test_select_replace_clear_across_library_search_preserves_thread(library_corpus):
    # Searching in Library keeps selected c1 and active matter m=2
    status, html = get_html({"view": "library", "m": 2, "doc": "DPR", "q": "encryption", "c1": 1})
    assert status == 200
    assert '<input type="hidden" name="m" value="2">' in html
    assert '<input type="hidden" name="c1" value="1">' in html
    assert "c1=1&amp;c2=2" in html

    # Replace c1 with section 3 while keeping c2=2
    status, html = get_html({"view": "library", "m": 2, "c1": 3, "c2": 2})
    assert status == 200
    assert "§ 7 — Certain legitimate uses" in html
    assert "Rule 6 — Reasonable security safeguards" in html

    # Clear c1 link drops c1 and preserves c2=2 and m=2
    assert "/?view=library&m=2&amp;c2=2" in html
    # Clear c2 link drops c2 and preserves c1=3 and m=2
    assert "/?view=library&m=2&amp;c1=3" in html


def test_invalid_selections_handled_gracefully(library_corpus):
    for bad in ("9999", "0", "-5", "abc"):
        status, html = get_html({"view": "library", "m": 1, "c1": bad, "c2": 2})
        assert status == 200
        assert "Rule 6 — Reasonable security safeguards" in html
        assert "Select a provision below for slot 1 using Compare 1." in html
        assert '<input type="hidden" name="c1" value="0">' in html


def test_return_navigation_preserves_active_thread(library_corpus):
    # Viewing a single provision keeps m=2 and comparison slots on back link
    status, html = get_html({"view": "library", "m": 2, "s": 1, "c1": 1, "c2": 2})
    assert status == 200
    assert "/?view=library&m=2&amp;doc=DPDP&amp;c1=1&amp;c2=2" in html
    assert 'href="/?m=2&view=research"' in html


def test_responsive_stacked_layout_rule_present(library_corpus):
    status, html = get_html({"view": "library", "c1": 1, "c2": 2})
    assert status == 200
    assert "@media(max-width:760px){.grid,.compare-grid{grid-template-columns:1fr" in html
