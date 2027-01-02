"""Add a document through configuration only, then parse, index and search it."""

import asyncio

import pytest

import app
import db
import engine
import parse

PAGES = [
    ["Contents", "1. Short title", "2. Lighthouse lamps", "3. Ferry tickets"],
    [
        "1. Short title.- These are the Harbour Rules.",
        "2. Lighthouse lamps.- The keeper shall light the lamp",
        "at sunset every day.",
    ],
    [
        "3. Ferry tickets.- A passenger may cancel a ferry ticket for a refund.",
        "2024. This year is not a provision.",
    ],
]
SECTIONS = "select * from sections where doc='DPDP' order by id"
CONFIG = """
[HARBOUR]
name = "Harbour Rules, 2024"
path = "{path}"
url = "https://example.org/harbour.pdf"
unit = "Rule"
last = 3
start = "1. Short title"

[HARBOUR.titles]
3 = "Cancelling a ferry ticket"
"""


def write_pdf(path, pages):
    """Write a small text PDF, one list of lines per page."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, lines in enumerate(pages):
        text = " ".join(f"({line}) Tj T*" for line in lines)
        stream = f"BT /F1 12 Tf 16 TL 72 720 Td {text} ET"
        objects += [
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        ]
    out = "%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{offset:010} 00000 n \n" for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
    out += f"startxref\n{xref}\n%%EOF\n"
    path.write_bytes(out.encode("ascii"))


@pytest.fixture
def harbour(tmp_path, monkeypatch):
    """Settings for the sample document, read from a config file."""
    pdf = tmp_path / "harbour.pdf"
    write_pdf(pdf, PAGES)
    config = tmp_path / "corpus.toml"
    config.write_text(CONFIG.format(path=pdf.as_posix()), encoding="utf-8")
    monkeypatch.setattr(db, "DATA", tmp_path)
    return parse.load(config)


def use(monkeypatch, docs):
    for module in (parse, db, app):
        monkeypatch.setattr(module, "DOCS", docs)


def get(path, query=""):
    # Call the ASGI app directly: TestClient would add an httpx dependency.
    sent = []

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        sent.append(message)

    scope = {
        # As uvicorn sends it. Without it, FileResponse waits for a disconnect.
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "type": "http",
        "method": "GET",
        "path": path,
        "query_string": query.encode(),
        "headers": [],
    }
    asyncio.run(app.app(scope, receive, send))
    return sent[0]["status"], b"".join(m.get("body", b"") for m in sent[1:])


def test_parse_uses_the_settings(harbour, monkeypatch):
    use(monkeypatch, harbour)
    rows = parse.parse(harbour["HARBOUR"]["path"], "HARBOUR")
    # [title, page]: the contents page is skipped, pages keep their numbers.
    assert {num: row[:2] for num, row in rows.items()} == {
        "1": ["Short title", 2],
        "2": ["Lighthouse lamps", 2],
        "3": ["Cancelling a ferry ticket", 3],
    }
    assert rows["2"][2].endswith("light the lamp at sunset every day.")


def test_added_document_works_end_to_end(harbour, monkeypatch):
    # Start with an existing index, as a contributor would have.
    dpdp = {"DPDP": parse.DOCS["DPDP"]}
    use(monkeypatch, dpdp)
    db.setup()
    with db.connect() as conn:
        before = [tuple(r) for r in conn.execute(SECTIONS)]
    assert len(before) == 43

    use(monkeypatch, dpdp | harbour)
    db.setup()
    with db.connect() as conn:
        assert [tuple(r) for r in conn.execute(SECTIONS)] == before

        consent = engine.retrieve(conn, "How can a Data Principal withdraw consent?")
        assert (consent[0]["doc"], consent[0]["num"]) == ("DPDP", "6")

        question = "When must the lighthouse lamp be lit?"
        for scope in ("", "HARBOUR"):
            hit = engine.retrieve(conn, question, scope)[0]
            assert (hit["doc"], hit["num"]) == ("HARBOUR", "2")

    # Pick the first excerpt instead of loading the optional Qwen model.
    monkeypatch.setattr(engine, "select", lambda q, options: 1)
    app.ask(m=1, q=question, scope="HARBOUR")
    status, page = get("/")
    assert status == 200
    assert "HARBOUR · Rule 2 — Lighthouse lamps" in page.decode()
    assert '<option value="HARBOUR">HARBOUR · Harbour Rules, 2024' in page.decode()

    status, page = get("/", "view=library&doc=HARBOUR")
    assert status == 200 and "3 provisions" in page.decode()
    status, pdf = get("/source/HARBOUR")
    assert status == 200 and pdf.startswith(b"%PDF")


def test_citation_prefix_of_bundled_documents():
    units = {key: doc.get("unit", "§") for key, doc in parse.DOCS.items()}
    expected = {"DPDP": "§", "IT": "§", "DPR": "Rule", "ITR": "Rule"}
    assert expected.items() <= units.items()


def test_missing_start_text_is_reported(harbour, monkeypatch):
    harbour["HARBOUR"]["start"] = "1. Something else"
    use(monkeypatch, harbour)
    with pytest.raises(ValueError, match="start text '1. Something else' not found"):
        parse.parse(harbour["HARBOUR"]["path"], "HARBOUR")


def test_document_without_provisions_is_not_indexed(harbour, monkeypatch):
    write_pdf(db.DATA / "harbour.pdf", [["No numbered text here."]])
    del harbour["HARBOUR"]["start"]
    use(monkeypatch, harbour)
    with pytest.raises(ValueError, match="HARBOUR: no numbered provisions"):
        db.setup()
    with db.connect() as conn:
        assert conn.execute("select count(*) from docs").fetchone()[0] == 0


@pytest.mark.parametrize(
    "text, message",
    [
        ('[A]\nname = "A"\npath = "a.pdf"', r"\[A\] is missing \['url'\]"),
        ('[A]\nname = "A"\npath = "a"\nurl = "u"\nlats = 3', "unknown settings .'lats'"),
        ('["A/B"]\nname = "A"\npath = "a"\nurl = "u"', "invalid document ID 'A/B'"),
    ],
)
def test_config_mistakes_are_reported(tmp_path, text, message):
    config = tmp_path / "corpus.toml"
    config.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        parse.load(config)
