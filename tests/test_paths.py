"""Data directory selection and `.env` lookup."""

from __future__ import annotations

import os

import pytest

from advanced_web_search import paths
from advanced_web_search.config import Settings


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    """An installed app (no checkout) with its own user dir and working dir."""
    cwd, user = tmp_path / "cwd", tmp_path / "user"
    cwd.mkdir()
    user.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.delenv("AWSEARCH_DATA_DIR", raising=False)
    monkeypatch.delenv("AWSEARCH_SKIP_DOTENV", raising=False)
    monkeypatch.setattr(paths, "user_dir", lambda: user)
    monkeypatch.setattr(paths, "source_checkout", lambda: None)
    monkeypatch.setattr(paths, "loaded_env_files", [])
    return cwd, user


def _database_in(directory):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / paths.DB_FILENAME).write_bytes(b"")
    return directory


def test_default_is_the_user_dir_from_any_folder(dirs):
    cwd, user = dirs
    assert Settings().data_path == user
    assert list(cwd.iterdir()) == []


def test_a_data_folder_without_our_database_is_not_used(dirs):
    cwd, user = dirs
    (cwd / "data").mkdir()
    assert Settings().data_path == user


def test_existing_database_in_cwd_is_kept(dirs):
    cwd, user = dirs
    _database_in(user)
    legacy = _database_in(cwd / "data")
    assert Settings().data_path == legacy
    assert "existing" in paths.describe_data_dir(legacy)


def test_existing_database_in_the_checkout_is_kept(dirs, tmp_path, monkeypatch):
    legacy = _database_in(tmp_path / "repo" / "data")
    monkeypatch.setattr(paths, "source_checkout", lambda: tmp_path / "repo")
    assert Settings().data_path == legacy


def test_env_variable_wins_and_blank_means_unset(dirs, tmp_path, monkeypatch):
    cwd, user = dirs
    _database_in(cwd / "data")
    monkeypatch.setenv("AWSEARCH_DATA_DIR", str(tmp_path / "custom"))
    assert Settings().data_path == tmp_path / "custom"
    assert "AWSEARCH_DATA_DIR" in paths.describe_data_dir(tmp_path / "custom")

    monkeypatch.setenv("AWSEARCH_DATA_DIR", "")
    assert Settings().data_path == cwd / "data"


def test_env_files_precedence(dirs, tmp_path, monkeypatch):
    cwd, user = dirs
    custom = tmp_path / "custom"
    custom.mkdir()
    # Registered with monkeypatch so that it removes what load_dotenv sets.
    for name in ("AWS_T_ENV", "AWS_T_CWD", "AWS_T_USER", "AWS_T_DATA"):
        monkeypatch.setenv(name, "x")
        monkeypatch.delenv(name)
    monkeypatch.setenv("AWS_T_ENV", "environment")
    (cwd / ".env").write_text("AWS_T_ENV=cwd\nAWS_T_CWD=cwd\n")
    (user / ".env").write_text(
        f"AWS_T_CWD=user\nAWS_T_USER=user\nAWSEARCH_DATA_DIR='{custom.as_posix()}'\n"
    )
    # A BOM, as Windows Notepad writes it, must not become part of the first name.
    (custom / ".env").write_bytes(b"\xef\xbb\xbfAWS_T_DATA=data\nAWS_T_USER=data\n")

    paths.load_env_files()

    assert os.environ["AWS_T_ENV"] == "environment"
    assert os.environ["AWS_T_CWD"] == "cwd"
    assert os.environ["AWS_T_USER"] == "user"
    assert os.environ["AWS_T_DATA"] == "data"
    assert paths.loaded_env_files == [cwd / ".env", user / ".env", custom / ".env"]


def test_unreadable_env_file_warns_and_does_not_stop_the_app(dirs, capsys):
    cwd, _ = dirs
    (cwd / ".env").write_bytes(b"KEY=\xff\xfe\xfa")
    paths.load_env_files()
    assert "could not read" in capsys.readouterr().err
