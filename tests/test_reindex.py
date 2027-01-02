"""Incremental re-indexing by file hash (db.setup)."""

import shutil
from pathlib import Path

import pytest

import db
import engine

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def corpus(tmp_path, monkeypatch):
    """A scratch copy of the corpus; returns a function that picks the documents."""
    shutil.copytree(ROOT / "corpus", tmp_path / "corpus")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(db, "DATA", tmp_path)

    def use(*docs):
        lines = (ROOT / "sources").read_text().splitlines()
        keep = [l for l in lines if not docs or l.split()[0] in docs]
        (tmp_path / "sources").write_text("\n".join(keep))

    use()
    return use


@pytest.fixture()
def parsed(monkeypatch):
    """Record which documents setup() parses."""
    calls = []
    real = db.parse

    def record(path, key):
        calls.append(key)
        return real(path, key)

    monkeypatch.setattr(db, "parse", record)
    return calls


def dump():
    with db.connect() as conn:
        return {
            table: [tuple(r) for r in conn.execute(f"select rowid,* from {table}")]
            for table in ("docs", "sections", "chunks", "hashes")
        }


def sections(doc):
    return {r[3]: r for r in dump()["sections"] if r[2] == doc}


def orphan_chunks():
    with db.connect() as conn:
        return conn.execute(
            "select count(*) from chunks where sid not in (select id from sections)"
        ).fetchone()[0]


def test_no_change_rebuild_leaves_214_provisions_as_they_were(corpus, parsed):
    db.setup()
    before = dump()
    assert len(before["sections"]) == 214
    assert parsed == ["DPDP", "IT", "DPR", "ITR"]

    parsed.clear()
    db.setup()

    assert parsed == []
    assert dump() == before


def test_changed_pdf_is_reindexed_and_keeps_section_ids(corpus, parsed):
    corpus("DPR", "ITR")
    db.setup()
    dpr, itr, before = sections("DPR"), sections("ITR"), dump()
    with db.connect() as conn:
        conn.execute("insert into notes(matter,q,result,ms) values(1,'q','{}',1)")

    parsed.clear()
    # Stand in a different document for a new version of the ITR PDF.
    shutil.copy("corpus/DPDP.pdf", "corpus/ITR.pdf")
    db.setup()

    assert parsed == ["ITR"]
    assert sections("DPR") == dpr
    after = sections("ITR")
    assert after["1"][0] == itr["1"][0]
    assert after["1"][6] != itr["1"][6]
    assert dump()["hashes"] != before["hashes"]
    assert orphan_chunks() == 0
    with db.connect() as conn:
        assert conn.execute("select count(*) from notes").fetchone()[0] == 1


def test_added_and_dropped_provisions_do_not_take_other_ids(corpus, monkeypatch):
    corpus("DPR", "ITR")
    db.setup()
    before = sections("DPR")
    rows = db.parse("corpus/DPR.pdf", "DPR")
    del rows["1"]
    rows = {"99": ["New rule", 1, "99. New rule."], **rows}
    monkeypatch.setattr(db, "parse", lambda path, key: rows)
    Path("corpus/DPR.pdf").write_bytes(b"new version")
    highest = max(r[0] for r in dump()["sections"])

    db.setup()

    after = sections("DPR")
    assert "1" not in after
    assert after["99"][0] == highest + 1
    assert {n: r[0] for n, r in after.items() if n != "99"} == {
        n: r[0] for n, r in before.items() if n != "1"
    }
    assert orphan_chunks() == 0


@pytest.mark.parametrize("gone", ["provision", "document"])
def test_dropped_id_is_not_reused_by_another_document(corpus, monkeypatch, gone):
    corpus("DPR", "ITR")
    db.setup()
    # ITR is indexed after DPR, so it holds the highest id.
    highest = max(r[0] for r in dump()["sections"])
    assert highest in [r[0] for r in sections("ITR").values()]
    parse = db.parse

    if gone == "provision":
        rows = parse("corpus/ITR.pdf", "ITR")
        del rows[next(n for n, r in sections("ITR").items() if r[0] == highest)]
        monkeypatch.setattr(db, "parse", lambda path, key: rows)
        Path("corpus/ITR.pdf").write_bytes(b"new version")
    else:
        corpus("DPR")
    db.setup()
    assert highest not in [r[0] for r in dump()["sections"]]

    # A later start re-indexes the other document, which has a new provision.
    rows = parse("corpus/DPR.pdf", "DPR")
    rows["99"] = ["New rule", 1, "99. New rule."]
    monkeypatch.setattr(db, "parse", lambda path, key: rows)
    Path("corpus/DPR.pdf").write_bytes(b"new version")
    db.setup()

    assert sections("DPR")["99"][0] == highest + 1


@pytest.mark.parametrize("how", ["from sources", "from disk"])
def test_removed_document_is_dropped(corpus, how):
    corpus("DPR", "ITR")
    db.setup()
    dpr = sections("DPR")

    if how == "from sources":
        corpus("DPR")
    else:
        Path("corpus/ITR.pdf").unlink()
    db.setup()

    state = dump()
    assert [r[1] for r in state["docs"]] == ["DPR"]
    assert [r[1] for r in state["hashes"]] == ["DPR"]
    assert sections("ITR") == {}
    assert sections("DPR") == dpr
    assert orphan_chunks() == 0


def test_database_without_hashes_is_reindexed_once(corpus, parsed):
    corpus("DPR")
    db.setup()
    before = dump()
    with db.connect() as conn:
        conn.execute("drop table hashes")

    parsed.clear()
    db.setup()
    db.setup()

    assert parsed == ["DPR"]
    assert dump()["sections"] == before["sections"]
    assert dump()["hashes"] == before["hashes"]


def test_failed_reindex_keeps_the_old_index(corpus, monkeypatch):
    corpus("ITR")
    db.setup()
    before = dump()
    shutil.copy("corpus/DPR.pdf", "corpus/ITR.pdf")

    def fail(texts):
        raise RuntimeError("embedding failed")

    # Fails after the old rows are deleted, inside the document's transaction.
    monkeypatch.setattr(engine, "encode", fail)
    with pytest.raises(RuntimeError):
        db.setup()

    assert dump() == before
