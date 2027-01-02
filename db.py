import hashlib
import logging
import os
import sqlite3
from pathlib import Path
from parse import parse, TITLES
from engine import index

DATA = Path(os.environ.get("DATA", "data"))
DATA.mkdir(parents=True, exist_ok=True)


def connect():
    db = sqlite3.connect(DATA / "desk.db", timeout=60)
    db.row_factory = sqlite3.Row
    return db


def drop(db, doc):
    """Remove a document's sections and their chunks."""
    # Record the highest id before deleting, so that it is never handed out again.
    db.execute("update top_id set id=max(id,(select coalesce(max(id),0) from sections))")
    db.execute(
        "delete from chunks where sid in (select id from sections where doc=?)", (doc,)
    )
    db.execute("delete from sections where doc=?", (doc,))


def reindex(db, doc, path):
    rows = parse(path, doc)
    if not rows:
        raise ValueError(f"{doc}: no numbered provisions found in {path}")
    # Saved results link to section ids, so a provision keeps its id and a new
    # one gets an id that no section has ever had.
    old = dict(db.execute("select num,id from sections where doc=?", (doc,)))
    drop(db, doc)
    top = db.execute("select id from top_id").fetchone()[0]
    new = (num for num in rows if num not in old)
    ids = old | {num: sid for sid, num in enumerate(new, top + 1)}
    index(db, doc, rows, ids)


def setup():
    with connect() as db:
        db.executescript("""
        pragma journal_mode=WAL;
        create table if not exists docs(doc text primary key,name text,path text,url text);
        create table if not exists sections(id integer primary key,doc text,num text,title text,page int,body text,unique(doc,num));
        create table if not exists chunks(id integer primary key,sid int,passage text,vector blob);
        create table if not exists matters(id integer primary key,name text unique);
        create table if not exists notes(id integer primary key,matter int,q text,result text,ms int,created text default current_timestamp);
        insert or ignore into matters values(1,'General research');
        create table if not exists hashes(doc text primary key,sha256 text);
        create table if not exists top_id(id int);
        insert into top_id select 0 where not exists(select 1 from top_id);
        """)
        present = set()
        for line in Path("sources").read_text().splitlines():
            k, url = line.split()
            path = "corpus/" + k + ".pdf"
            if not Path(path).is_file():
                logging.warning("%s is missing, so %s is not indexed", path, k)
                continue
            present.add(k)
            digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
            stored = db.execute("select sha256 from hashes where doc=?", (k,)).fetchone()
            if not stored or stored[0] != digest:
                reindex(db, k, path)
                db.execute("insert or replace into hashes values(?,?)", (k, digest))
            db.execute(
                "insert into docs values(?,?,?,?) on conflict(doc) do update "
                "set name=excluded.name,path=excluded.path,url=excluded.url",
                (k, TITLES[k], path, url),
            )
            db.commit()
        for (k,) in db.execute("select doc from docs").fetchall():
            if k not in present:
                drop(db, k)
                db.execute("delete from docs where doc=?", (k,))
                db.execute("delete from hashes where doc=?", (k,))
                db.commit()


if __name__ == "__main__":
    setup()
