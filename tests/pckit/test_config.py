from pathlib import Path

import pytest

from pckit import config


def test_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DEFAULT_KEY_FILE", tmp_path / "missing.json")
    s = config.load_settings("App", env={"PCKIT_DATA_DIR": str(tmp_path / "d")})
    assert s.catalog == "Sandbox"
    assert s.region == "us-east-1"
    assert s.integrator == "Direct"
    assert s.source_product == "App"
    assert s.key_file is None
    assert s.profile is None


def test_data_dir_is_created(tmp_path):
    target = tmp_path / "a" / "b"
    s = config.load_settings("App", env={"PCKIT_DATA_DIR": str(target)})
    assert target.is_dir()
    assert s.data_dir == target


def test_default_data_dir_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = config.load_settings("App", env={})
    assert s.data_dir == Path(".pckit")
    assert (tmp_path / ".pckit").is_dir()


def test_default_key_file_used_when_it_exists(tmp_path, monkeypatch):
    key = tmp_path / "key.json"
    key.write_text("{}")
    monkeypatch.setattr(config, "DEFAULT_KEY_FILE", key)
    s = config.load_settings("App", env={"PCKIT_DATA_DIR": str(tmp_path / "d")})
    assert s.key_file == key


def test_env_key_file_wins(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DEFAULT_KEY_FILE", tmp_path / "default.json")
    s = config.load_settings("App", env={"PCKIT_KEY_FILE": str(tmp_path / "mine.json"),
                                         "PCKIT_DATA_DIR": str(tmp_path / "d")})
    assert s.key_file == tmp_path / "mine.json"


def test_profile_and_catalog_from_env(tmp_path):
    s = config.load_settings("App", env={"PCKIT_PROFILE": "work", "PCKIT_CATALOG": "AWS",
                                         "PCKIT_DATA_DIR": str(tmp_path / "d")})
    assert s.profile == "work" and s.catalog == "AWS"


def test_bad_catalog_refused(tmp_path):
    with pytest.raises(ValueError):
        config.load_settings("App", env={"PCKIT_CATALOG": "prod", "PCKIT_DATA_DIR": str(tmp_path / "d")})


def test_settings_are_frozen(tmp_path):
    s = config.load_settings("App", env={"PCKIT_DATA_DIR": str(tmp_path / "d")})
    with pytest.raises(Exception):
        s.catalog = "AWS"


def test_settings_hold_no_key_content(tmp_path):
    key = tmp_path / "key.json"
    key.write_text('{"aws_secret_access_key": "SHOULD-NOT-APPEAR"}')
    s = config.load_settings("App", env={"PCKIT_KEY_FILE": str(key), "PCKIT_DATA_DIR": str(tmp_path / "d")})
    assert "SHOULD-NOT-APPEAR" not in repr(s)


def test_source_product_needed():
    with pytest.raises(ValueError):
        config.load_settings("", env={})
