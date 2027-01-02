"""Local research backups. See BACKUP.md before sharing any files."""

import argparse
import hashlib
import json
import math
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

DEFAULT = "General research"
FIELDS = ("doc", "num", "title", "text", "similarity")


def require(condition, message="Malformed Folio backup"):
    if not condition:
        raise ValueError(message)


def fields(obj, keys):
    require(isinstance(obj, dict) and set(obj) == set(keys))


def validate(data):
    fields(data, ("version", "threads"))
    require(type(data["version"]) is int and data["version"] == 1,
            "Unsupported Folio backup version")
    threads = data["threads"]
    require(isinstance(threads, list) and threads)
    names = set()
    for thread in threads:
        fields(thread, ("name", "notes"))
        name = thread["name"]
        require(isinstance(name, str) and name.strip() and name not in names)
        names.add(name)
        require(isinstance(thread["notes"], list))
        for note in thread["notes"]:
            fields(note, ("q", "created", "ms", "result"))
            require(isinstance(note["q"], str) and note["q"].strip())
            require(isinstance(note["created"], str))
            datetime.strptime(note["created"], "%Y-%m-%d %H:%M:%S")
            require(type(note["ms"]) is int and 0 <= note["ms"] < 2**63)
            result = note["result"]
            fields(result, ("quote", "status", "hits"))
            require(all(isinstance(result[k], str) for k in ("quote", "status")))
            hits = result["hits"]
            require(isinstance(hits, list) and (hits or not result["quote"]))
            for hit in hits:
                fields(hit, (*FIELDS, "digest"))
                require(all(isinstance(hit[k], str) for k in FIELDS[:-1]))
                require(hit["doc"].strip() and hit["num"].strip() and hit["text"])
                score = hit["similarity"]
                require(type(score) in (int, float) and math.isfinite(score))
                digest = hit["digest"]
                require(digest is None or (
                    isinstance(digest, str) and len(digest) == 64
                    and all(c in "0123456789abcdef" for c in digest)))
    require(threads[0]["name"] == DEFAULT, "Missing default thread")


def section(db, hit):
    return db.execute(
        "select id,title,body from sections where doc=? and num=?",
        (hit["doc"], hit["num"]),
    ).fetchone()


def fingerprint(row):
    return hashlib.sha256(row[2].encode()).hexdigest() if row else None


def export_data(db):
    threads = []
    with db:
        db.execute("begin")
        for mid, name in db.execute("select id,name from matters order by id"):
            notes = []
            threads.append(dict(name=name, notes=notes))
            for q, created, ms, raw in db.execute(
                "select q,created,ms,result from notes where matter=? order by id",
                (mid,),
            ):
                saved = json.loads(raw)
                hits = []
                for hit in saved["hits"]:
                    portable = {k: hit[k] for k in FIELDS}
                    # Retain the original baseline across repeated restores.
                    if "digest" in hit:
                        portable["digest"] = hit["digest"]
                    else:
                        portable["digest"] = fingerprint(section(db, hit))
                    hits.append(portable)
                result = dict(quote=saved["quote"], status=saved["status"], hits=hits)
                notes.append(dict(q=q, created=created, ms=ms, result=result))
    data = dict(version=1, threads=threads)
    validate(data)
    return data


def resolve(db, hit, quote):
    row = section(db, hit)
    if not row:
        return dict(hit, source_warning="Missing")
    sid, title, body = row
    if (hit["digest"] != fingerprint(row) or hit["title"] != title
            or hit["text"] not in body or quote not in body):
        return dict(hit, source_warning="Changed")
    return dict(hit, sid=sid)


def restore(db, data):
    validate(data)
    warnings = 0
    with db:
        db.execute("begin immediate")
        existing = list(db.execute("select id,name from matters"))
        require([tuple(r) for r in existing] == [(1, DEFAULT)]
                and not db.execute("select 1 from notes limit 1").fetchone(),
                "Restore requires a fresh workspace")
        for mid, thread in enumerate(data["threads"], 1):
            if mid != 1:
                db.execute("insert into matters values(?,?)", (mid, thread["name"]))
            for note in thread["notes"]:
                result = note["result"]
                hits = [
                    resolve(db, hit, result["quote"] if i == 0 else "")
                    for i, hit in enumerate(result["hits"])
                ]
                warnings += sum("source_warning" in h for h in hits)
                raw = json.dumps(dict(result, hits=hits))
                db.execute(
                    "insert into notes(matter,q,result,ms,created) values(?,?,?,?,?)",
                    (mid, note["q"], raw, note["ms"], note["created"]),
                )
    return warnings


def main():
    parser = argparse.ArgumentParser(description="Backups contain private research text.")
    parser.add_argument("command", choices=["export", "restore"])
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    path = Path(os.environ.get("DATA", "data")) / "desk.db"
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)) as db:
            if args.command == "export":
                payload = json.dumps(export_data(db), ensure_ascii=False, indent=2)
                with os.fdopen(os.open(args.file, os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                                       0o600), "w", encoding="utf-8") as out:
                    out.write(payload)
                print("Saved private research text. Keep this file secure.")
            else:
                warnings = restore(db, json.loads(args.file.read_text(encoding="utf-8")))
                print(f"Restored. Changed or missing citations: {warnings}")
    except (OSError, sqlite3.Error, ValueError, OverflowError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
