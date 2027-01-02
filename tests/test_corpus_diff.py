"""Provision diff between two corpus snapshots (corpus_diff.py)."""

import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

import corpus_diff

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def snapshots(tmp_path):
    paths = []
    for name in ("old", "new"):
        path = tmp_path / f"{name}.db"
        conn = sqlite3.connect(path)
        conn.executescript((ROOT / f"tests/fixtures/snapshot_{name}.sql").read_text())
        conn.close()
        paths.append(str(path))
    return paths


def test_reports_added_removed_and_changed_but_not_unchanged(snapshots):
    old, new = map(corpus_diff.load, snapshots)

    assert corpus_diff.compare(old, new) == {
        "Added": [("DPDP", "14A")],
        "Removed": [("DPDP", "14")],
        "Changed": [("DPDP", "6")],
    }


def test_cli_report(snapshots, capsys):
    corpus_diff.main(snapshots)

    assert capsys.readouterr().out == (
        "Added: 1\n"
        "  DPDP 14A  Right to portability\n"
        "Removed: 1\n"
        "  DPDP 14  Right to nominate\n"
        "Changed: 1\n"
        "  DPDP 6  Consent\n"
    )


def test_doc_limits_the_comparison(snapshots, capsys):
    corpus_diff.main([*snapshots, "--doc", "DPR"])

    assert capsys.readouterr().out == "Added: 0\nRemoved: 0\nChanged: 0\n"


def test_pdf_can_be_compared_with_a_database(tmp_path):
    pdf = corpus_diff.load(ROOT / "corpus/DPR.pdf")
    path = tmp_path / "desk.db"
    conn = sqlite3.connect(path)
    with conn:
        conn.execute("create table sections(doc,num,title,body)")
        conn.executemany(
            "insert into sections values(?,?,?,?)",
            [(*key, *value) for key, value in pdf.items()],
        )
    conn.close()

    assert len(pdf) == 23
    assert not any(corpus_diff.compare(pdf, corpus_diff.load(path, "DPR")).values())


@pytest.mark.parametrize("name", ["missing.db", "unknown.pdf", "garbage.db"])
def test_bad_snapshot_is_an_error(tmp_path, name):
    if name != "missing.db":
        (tmp_path / name).write_bytes(b"not a snapshot" * 100)

    with pytest.raises(SystemExit) as error:
        corpus_diff.main([str(tmp_path / name), str(tmp_path / name)])

    assert error.value.code == 2
    assert (tmp_path / name).exists() == (name != "missing.db")


def test_runs_without_loading_the_embedding_model(snapshots):
    code = (
        "import sys, corpus_diff; corpus_diff.main(sys.argv[1:]); "
        "assert not {'engine', 'onnxruntime', 'numpy'} & set(sys.modules)"
    )
    subprocess.run([sys.executable, "-c", code, *snapshots], cwd=ROOT, check=True)
