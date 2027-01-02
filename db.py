import os
import sqlite3
from pathlib import Path
from parse import DOCS, parse
from engine import index

DATA = Path(os.environ.get("DATA", "data"))
DATA.mkdir(parents=True, exist_ok=True)


def connect():
    db = sqlite3.connect(DATA / "desk.db", timeout=60)
    db.row_factory = sqlite3.Row
    return db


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
        """)
        for k, doc in DOCS.items():
            if db.execute("select 1 from docs where doc=?", (k,)).fetchone():
                continue
            rows = parse(doc["path"], k)
            if not rows:
                raise ValueError(f"{k}: no numbered provisions found in {doc['path']}")
            db.execute(
                "insert into docs values(?,?,?,?)",
                (k, doc["name"], doc["path"], doc["url"]),
            )
            index(db, k, rows)
            db.commit()


if __name__ == "__main__":
    setup()
