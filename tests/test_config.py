import pytest

from cedh_brain import config


def test_load_secret_reads_the_value(tmp_path, monkeypatch):
    secrets = tmp_path / "secrets.env"
    secrets.write_text("# comment\nTOPDECK_API_KEY=abc123\n")
    monkeypatch.setattr(config, "SECRETS_FILE", secrets)
    assert config.load_secret("TOPDECK_API_KEY") == "abc123"


def test_a_missing_secret_names_the_file(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "SECRETS_FILE", tmp_path / "secrets.env")
    with pytest.raises(RuntimeError, match="secrets.env"):
        config.load_secret("TOPDECK_API_KEY")


def test_snapshot_path_is_under_the_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CEDH_BRAIN_DATA", str(tmp_path))
    assert config.snapshot_path() == tmp_path / "topdeck" / "snapshot.jsonl.gz"


def test_decks_dir_is_under_the_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CEDH_BRAIN_DATA", str(tmp_path))
    assert config.decks_dir() == tmp_path / "decks"


def test_suggestions_dir_is_under_the_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("CEDH_BRAIN_DATA", str(tmp_path))
    assert config.suggestions_dir() == tmp_path / "suggestions"
