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


def setup():
    with connect() as db:
        db.executescript("""
        pragma journal_mode=WAL;
        create table if not exists docs(doc text primary key,name text,path text,url text);
        create table if not exists sections(id integer primary key,doc text,num text,title text,page int,body text,page_spans text,unique(doc,num));
        create table if not exists chunks(id integer primary key,sid int,passage text,vector blob,start_offset int,end_offset int);
        create table if not exists matters(id integer primary key,name text unique);
        create table if not exists notes(id integer primary key,matter int,q text,result text,ms int,created text default current_timestamp);
        insert or ignore into matters values(1,'General research');
        """)
        # Index migration (issue #28): databases created before exact
        # excerpt pages get the new columns in place.  Existing rows keep
        # null page_spans/offsets, so their excerpts are labelled with the
        # provision's starting page as a fallback; rebuild with a fresh
        # DATA directory (see README) to populate exact page data.  Saved
        # notes are untouched either way.
        for table, column, kind in (
            ("sections", "page_spans", "text"),
            ("chunks", "start_offset", "int"),
            ("chunks", "end_offset", "int"),
        ):
            columns = {row[1] for row in db.execute(f"pragma table_info({table})")}
            if column not in columns:
                db.execute(f"alter table {table} add column {column} {kind}")
        for line in Path("sources").read_text().splitlines():
            k, url = line.split()
            if db.execute("select 1 from docs where doc=?", (k,)).fetchone():
                continue
            path = "corpus/" + k + ".pdf"
            db.execute("insert into docs values(?,?,?,?)", (k, TITLES[k], path, url))
            index(db, k, parse(path, k))
            db.commit()


if __name__ == "__main__":
    setup()
