import importlib
from pathlib import Path

import pytest

import db


@pytest.fixture(autouse=True)
def restore_db_data():
    original_data = db.DATA
    try:
        yield
    finally:
        db.DATA = original_data


def test_nested_data_dir_and_double_init(tmp_path, monkeypatch):
    nested = tmp_path / "scratch" / "folio" / "data"
    monkeypatch.setenv("DATA", str(nested))

    importlib.reload(db)
    assert db.DATA == nested
    assert nested.is_dir()

    # Repeated startup should succeed without error.
    importlib.reload(db)
    assert nested.is_dir()
    with db.connect() as conn:
        assert (nested / "desk.db").exists()
        assert conn is not None


def test_default_data_location(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DATA", raising=False)

    importlib.reload(db)
    assert db.DATA == Path("data")
    assert (tmp_path / "data").is_dir()


def test_existing_file_at_data_path_raises(tmp_path, monkeypatch):
    file_path = tmp_path / "existing-file"
    file_path.write_text("occupied")
    monkeypatch.setenv("DATA", str(file_path))

    with pytest.raises(FileExistsError):
        importlib.reload(db)
