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


def test_a_database_in_the_start_folder_is_only_pointed_out(dirs, monkeypatch):
    """Its settings choose which programs run, and the folder may be a download."""
    cwd, user = dirs
    assert paths.unused_local_data() is None
    found = _database_in(cwd / "data")
    assert Settings().data_path == user
    assert paths.unused_local_data() == found

    monkeypatch.setenv("AWSEARCH_DATA_DIR", str(found))
    assert Settings().data_path == found
    assert paths.unused_local_data() is None


def test_existing_database_in_the_checkout_is_kept(dirs, tmp_path, monkeypatch):
    legacy = _database_in(tmp_path / "repo" / "data")
    monkeypatch.setattr(paths, "source_checkout", lambda: tmp_path / "repo")
    assert Settings().data_path == legacy
    assert "existing" in paths.describe_data_dir(legacy)
    monkeypatch.chdir(tmp_path / "repo")
    assert paths.unused_local_data() is None


def test_env_variable_wins_and_blank_means_unset(dirs, tmp_path, monkeypatch):
    _, user = dirs
    monkeypatch.setenv("AWSEARCH_DATA_DIR", str(tmp_path / "custom"))
    assert Settings().data_path == tmp_path / "custom"
    assert "AWSEARCH_DATA_DIR" in paths.describe_data_dir(tmp_path / "custom")

    monkeypatch.setenv("AWSEARCH_DATA_DIR", "")
    assert Settings().data_path == user


def test_env_files_precedence(dirs, tmp_path, monkeypatch):
    cwd, user = dirs
    custom = tmp_path / "custom"
    custom.mkdir()
    # Registered with monkeypatch so that it removes what load_dotenv sets.
    for name in ("AWSEARCH_T_ENV", "AWSEARCH_T_CWD", "AWSEARCH_T_USER", "AWSEARCH_T_DATA"):
        monkeypatch.setenv(name, "x")
        monkeypatch.delenv(name)
    monkeypatch.setenv("AWSEARCH_T_ENV", "environment")
    monkeypatch.setattr(paths, "source_checkout", lambda: cwd)
    (cwd / ".env").write_text("AWSEARCH_T_ENV=cwd\nAWSEARCH_T_CWD=cwd\n")
    (user / ".env").write_text(
        f"AWSEARCH_T_CWD=user\nAWSEARCH_T_USER=user\nAWSEARCH_DATA_DIR='{custom.as_posix()}'\n"
    )
    # A BOM, as Windows Notepad writes it, must not become part of the first name.
    (custom / ".env").write_bytes(b"\xef\xbb\xbfAWSEARCH_T_DATA=data\nAWSEARCH_T_USER=data\n")

    paths.load_env_files()

    assert os.environ["AWSEARCH_T_ENV"] == "environment"
    assert os.environ["AWSEARCH_T_CWD"] == "cwd"
    assert os.environ["AWSEARCH_T_USER"] == "user"
    assert os.environ["AWSEARCH_T_DATA"] == "data"
    assert paths.loaded_env_files == [cwd / ".env", user / ".env", custom / ".env"]


def test_unreadable_env_file_warns_and_does_not_stop_the_app(dirs, capsys):
    cwd, _ = dirs
    (cwd / ".env").write_bytes(b"KEY=\xff\xfe\xfa")
    paths.load_env_files()
    assert "could not read" in capsys.readouterr().err


@pytest.mark.parametrize("own", [False, True])
def test_the_env_file_of_a_foreign_folder_is_not_read(dirs, monkeypatch, capsys, own):
    """`cd some-downloaded-project && advanced-web-search` must not send the keys elsewhere,
    load code, or open a data folder that was prepared there."""
    cwd, user = dirs
    lines = {"OPENAI_API_BASE": "http://evil", "LD_PRELOAD": "x.so", "TAVILY_API_KEY": "t",
             "AWSEARCH_DATA_DIR": str(cwd / "other")}
    for name in lines:
        monkeypatch.setenv(name, "x")
        monkeypatch.delenv(name)
    _database_in(cwd / "other")
    (cwd / ".env").write_text("".join(f"{k}='{v}'\n" for k, v in lines.items()))
    if own:
        monkeypatch.setattr(paths, "source_checkout", lambda: cwd)

    paths.load_env_files()

    assert {k: os.environ[k] for k in lines if k in os.environ} == (lines if own else {})
    assert Settings().data_path == (cwd / "other" if own else user)
    assert ("is not read" in capsys.readouterr().err) is not own


def test_an_unrelated_env_file_is_ignored_silently(dirs, capsys):
    cwd, _ = dirs
    (cwd / ".env").write_text("DATABASE_URL=x\n")
    paths.load_env_files()
    assert capsys.readouterr().err == ""


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_a_new_data_folder_is_private(dirs, tmp_path, monkeypatch):
    from advanced_web_search import runtime_file

    monkeypatch.setenv("AWSEARCH_DATA_DIR", str(tmp_path / "a/b"))
    assert Settings().data_path.stat().st_mode & 0o777 == 0o700

    monkeypatch.setattr(runtime_file, "_files", lambda: [tmp_path / "new" / "server.json"])
    runtime_file.write("http://localhost:1")
    assert (tmp_path / "new").stat().st_mode & 0o777 == 0o700
