import os

import pytest

from bot_checker.config import MissingKeyError, get_openrouter_key


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    # Restores os.environ afterwards, including anything load_dotenv adds.
    monkeypatch.setattr(os, "environ", os.environ.copy())
    os.environ.pop("OPENROUTER_API_KEY", None)
    monkeypatch.chdir(tmp_path)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_reads_key_from_env_file(tmp_path, encoding):
    (tmp_path / ".env").write_text("OPENROUTER_API_KEY=from-file\n", encoding=encoding)
    assert get_openrouter_key() == "from-file"


def test_environment_wins_over_env_file(tmp_path):
    (tmp_path / ".env").write_text("OPENROUTER_API_KEY=from-file\n")
    os.environ["OPENROUTER_API_KEY"] = "from-environment"
    assert get_openrouter_key() == "from-environment"


def test_empty_key_is_an_error(tmp_path):
    (tmp_path / ".env").write_text("OPENROUTER_API_KEY=\n")
    with pytest.raises(MissingKeyError):
        get_openrouter_key()
