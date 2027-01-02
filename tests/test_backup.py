import json
import sqlite3
from contextlib import closing

import pytest

from backup import export_data, main, restore


def workspace(path=":memory:", sid=1):
    db = sqlite3.connect(path)
    db.executescript("""
        create table sections(id integer primary key,doc,num,title,page,body);
        create table matters(id integer primary key,name unique);
        create table notes(id integer primary key,matter,q,result,ms,created);
        insert into matters values(1,'General research');
    """)
    db.execute("insert into sections values(?,'DPDP','6','Consent',2,'Consent text')", (sid,))
    db.commit()
    return db


def populate(db):
    hit = dict(sid=1, doc="DPDP", num="6", title="Consent", text="Consent",
               similarity=0.91, vector="excluded")
    result = dict(quote="Consent text", status="Source extract", hits=[hit])
    with db:
        db.execute("insert into matters values(8,'Case A')")
        for mid in (1, 8):
            db.execute("insert into notes values(?,?,?, ?,42,'2026-12-20 10:23:00')",
                       (mid, mid, "Consent §6?", json.dumps(result)))


@pytest.fixture
def data():
    with closing(workspace()) as db:
        populate(db)
        return export_data(db)


def test_round_trip(data):
    assert "excluded" not in json.dumps(data)
    assert "sid" not in data["threads"][0]["notes"][0]["result"]["hits"][0]
    with closing(workspace(sid=9)) as db:
        db.execute("insert into sections values(1,'Other','6','Consent',2,'Consent text')")
        db.commit()
        assert restore(db, data) == 0
        assert export_data(db) == data
        for (raw,) in db.execute("select result from notes"):
            assert json.loads(raw)["hits"][0]["sid"] == 9
        with pytest.raises(ValueError, match="fresh"):
            restore(db, data)
        assert export_data(db) == data


@pytest.mark.parametrize("change,warning", [
    ("delete from sections", "Missing"),
    ("update sections set body='Consent text amended'", "Changed"),
])
def test_unverified_sources(data, change, warning):
    with closing(workspace()) as db:
        db.execute(change)
        db.commit()
        assert restore(db, data) == 2
        result = json.loads(db.execute("select result from notes").fetchone()[0])
        assert result["quote"] == "Consent text"
        assert result["hits"][0]["source_warning"] == warning
        assert "sid" not in result["hits"][0]
        assert export_data(db) == data


def test_validation_before_writes(data):
    with closing(workspace()) as db:
        before = db.total_changes
        for version in (2, True):
            with pytest.raises(ValueError, match="version"):
                restore(db, dict(data, version=version))
        data["threads"][1]["notes"][0]["result"]["hits"][0].pop("num")
        with pytest.raises(ValueError):
            restore(db, data)
        assert db.total_changes == before


def test_transaction_rolls_back(data):
    with closing(workspace()) as db:
        db.executescript("""
            create trigger stop before insert on notes when new.matter=2
            begin select raise(abort,'test failure'); end;
        """)
        before = export_data(db)
        with pytest.raises(sqlite3.IntegrityError):
            restore(db, data)
        assert export_data(db) == before


def test_cli(tmp_path, monkeypatch, data):
    path = tmp_path / "desk.db"
    with closing(workspace(path)) as db:
        populate(db)
    monkeypatch.setenv("DATA", str(tmp_path))
    monkeypatch.setenv("MODEL_KEY", "excluded")
    target = tmp_path / "backup.json"
    monkeypatch.setattr("sys.argv", ["backup.py", "export", str(target)])
    main()
    assert json.loads(target.read_text(encoding="utf-8")) == data
    with pytest.raises(SystemExit):
        main()
    monkeypatch.setattr("sys.argv", ["backup.py", "restore", str(target)])
    target.write_text("{", encoding="utf-8")
    with pytest.raises(SystemExit):
        main()
    with closing(sqlite3.connect(path)) as db:
        assert export_data(db) == data
