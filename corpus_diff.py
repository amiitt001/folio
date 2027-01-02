"""Report provisions added, removed or changed between two corpus snapshots.

A snapshot is a Folio database (such as data/desk.db) or one corpus PDF. Only
text is read and compared; nothing is embedded.
"""

import argparse
import re
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

from parse import TITLES, parse


def load(path, doc=None):
    """Return {(doc, num): (title, body)} for a database or a PDF."""
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"{path}: no such file")
    if path.suffix.lower() == ".pdf":
        doc = doc or path.stem
        if doc not in TITLES:
            raise ValueError(
                f"{path}: say which document this is with --doc ({', '.join(TITLES)})"
            )
        rows = [(doc, num, r[0], r[2]) for num, r in parse(path, doc).items()]
    else:
        uri = path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            rows = db.execute("select doc,num,title,body from sections").fetchall()
        if doc:
            rows = [r for r in rows if r[0] == doc]
    if not rows:
        raise ValueError(f"{path}: no provisions found")
    return {(d, num): (title, body) for d, num, title, body in rows}


def order(key):
    doc, num = key
    digits = re.match(r"\d*", num)[0]
    return doc, int(digits or 0), num


def compare(old, new):
    """Return the added, removed and changed provision keys, each sorted.

    Runs of whitespace count as one space, so reflowed text is not a change.
    """
    changed = (
        k for k in old.keys() & new.keys() if old[k][1].split() != new[k][1].split()
    )
    return {
        "Added": sorted(new.keys() - old.keys(), key=order),
        "Removed": sorted(old.keys() - new.keys(), key=order),
        "Changed": sorted(changed, key=order),
    }


def report(old, new):
    lines = []
    for label, keys in compare(old, new).items():
        lines.append(f"{label}: {len(keys)}")
        for k in keys:
            title = (old if label == "Removed" else new)[k][0]
            lines.append(f"  {k[0]} {k[1]}  {title}")
    return "\n".join(lines)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cli.add_argument("old", help="older snapshot: a Folio database or a PDF")
    cli.add_argument("new", help="newer snapshot: a Folio database or a PDF")
    cli.add_argument(
        "--doc",
        help="compare one document only (IT, DPDP, DPR or ITR); "
        "needed for a PDF not named after its document",
    )
    args = cli.parse_args(argv)
    try:
        old, new = load(args.old, args.doc), load(args.new, args.doc)
    except (ValueError, sqlite3.Error, subprocess.SubprocessError) as error:
        cli.error(str(error))
    print(report(old, new))


if __name__ == "__main__":
    main()
