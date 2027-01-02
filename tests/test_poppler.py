import asyncio
import os
import subprocess
import sys
import traceback

import pytest

import app
import db
import parse


@pytest.fixture
def no_poppler(tmp_path, monkeypatch):
    def run(args, **options):
        raise FileNotFoundError(2, "No such file or directory", args[0])

    monkeypatch.setattr(parse.subprocess, "run", run)
    monkeypatch.setattr(db, "DATA", tmp_path)
    monkeypatch.setattr(app.app.state, "problem", "", raising=False)


@pytest.mark.parametrize(
    "platform, hint",
    [
        ("win32", "winget install oschwartz10612.Poppler"),
        ("darwin", "brew install poppler"),
        ("linux", "sudo apt install poppler-utils"),
    ],
)
def test_missing_poppler_says_what_to_install(no_poppler, monkeypatch, platform, hint):
    monkeypatch.setattr(sys, "platform", platform)
    with pytest.raises(parse.PopplerMissing) as error:
        parse.parse("corpus/IT.pdf", "IT")
    assert "pdftotext was not found" in str(error.value)
    assert hint in str(error.value)


@pytest.mark.parametrize("script", ["parse.py", "db.py"])
def test_commands_show_no_traceback(tmp_path, script):
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            f"""
import runpy, subprocess, sys, types
sys.modules["engine"] = types.SimpleNamespace(index=None)
def run(args, **options):
    raise FileNotFoundError(args[0])
subprocess.run = run
runpy.run_path({script!r}, run_name="__main__")
""",
        ],
        env={**os.environ, "DATA": str(tmp_path), "PYTHONPATH": "."},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1
    assert "pdftotext was not found" in result.stderr
    assert "Traceback" not in result.stderr


def get(path):
    # Startup and one request, without the httpx dependency of TestClient.
    sent = []

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        sent.append(message)

    async def visit():
        async with app.lifespan(app.app):
            await app.app(
                {
                    "type": "http",
                    "method": "GET",
                    "path": path,
                    "query_string": b"",
                    "headers": [],
                },
                receive,
                send,
            )

    asyncio.run(visit())
    return sent[0]["status"], sent[1]["body"].decode()


def test_app_starts_and_every_page_explains_it(no_poppler, capsys):
    status, body = get("/")
    assert status == 503
    assert "pdftotext was not found" in body
    assert "pdftotext was not found" in capsys.readouterr().err
    assert get("/source/IT") == (status, body)
    assert get("/health") == (503, '{"status":"error","provisions":0}')
    # Nothing half-done is left behind, so the next start tries again.
    with db.connect() as conn:
        assert conn.execute("select count(*) from docs").fetchone()[0] == 0


def test_other_errors_keep_their_details(monkeypatch):
    def run(args, **options):
        raise subprocess.CalledProcessError(
            1, args, b"", b"Syntax Error: Couldn't read xref table\n"
        )

    monkeypatch.setattr(parse.subprocess, "run", run)
    with pytest.raises(subprocess.CalledProcessError) as error:
        parse.parse("broken.pdf")
    shown = "".join(traceback.format_exception(error.value))
    assert "Couldn't read xref table" in shown
    assert "Poppler" not in shown
