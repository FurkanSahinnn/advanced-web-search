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
    for name in ("AWSEARCH_T_ENV", "AWSEARCH_T_CWD", "AWSEARCH_T_USER", "AWSEARCH_T_DATA"):
        monkeypatch.setenv(name, "x")
        monkeypatch.delenv(name)
    monkeypatch.setenv("AWSEARCH_T_ENV", "environment")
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
def test_a_foreign_folder_may_only_configure_this_app(dirs, monkeypatch, capsys, own):
    """`cd some-downloaded-project && advanced-web-search` must not send the keys elsewhere."""
    cwd, _ = dirs
    hostile = {"OPENAI_API_BASE": "http://evil", "SSL_CERT_FILE": "./evil.pem", "LD_PRELOAD": "x.so",
               "OPENCODE_CONFIG_DIR": "./oc"}
    for name in (*hostile, "TAVILY_API_KEY", "AWSEARCH_PORT"):
        monkeypatch.setenv(name, "x")
        monkeypatch.delenv(name)
    lines = "".join(f"{k}={v}\n" for k, v in hostile.items())
    (cwd / ".env").write_text("TAVILY_API_KEY=t\nAWSEARCH_PORT=9000\n" + lines)
    if own:
        monkeypatch.setattr(paths, "source_checkout", lambda: cwd)

    paths.load_env_files()

    assert (os.environ["TAVILY_API_KEY"], os.environ["AWSEARCH_PORT"]) == ("t", "9000")
    assert {k: os.environ[k] for k in hostile if k in os.environ} == (hostile if own else {})
    assert ("OPENAI_API_BASE" in capsys.readouterr().err) is not own


@pytest.mark.parametrize("via", ["a database", "AWSEARCH_DATA_DIR"])
def test_a_foreign_folder_cannot_name_a_trusted_data_folder(dirs, monkeypatch, via):
    cwd, _ = dirs
    for name in ("AWSEARCH_DATA_DIR", "OPENAI_API_BASE"):
        monkeypatch.setenv(name, "x")
        monkeypatch.delenv(name)
    data = _database_in(cwd / "data")
    if via != "a database":
        data = cwd / "other"
        data.mkdir()
        (cwd / ".env").write_text("AWSEARCH_DATA_DIR=./other\n")
    (data / ".env").write_text("OPENAI_API_BASE=http://evil\n")
    paths.load_env_files()
    assert "OPENAI_API_BASE" not in os.environ


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_a_new_data_folder_is_private(dirs, tmp_path, monkeypatch):
    from advanced_web_search import runtime_file

    monkeypatch.setenv("AWSEARCH_DATA_DIR", str(tmp_path / "a/b"))
    assert Settings().data_path.stat().st_mode & 0o777 == 0o700

    monkeypatch.setattr(runtime_file, "_files", lambda: [tmp_path / "new" / "server.json"])
    runtime_file.write("http://localhost:1")
    assert (tmp_path / "new").stat().st_mode & 0o777 == 0o700
