from pathlib import Path

import pytest

from pckit import config


def test_defaults(tmp_path):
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


def test_a_key_file_in_the_home_folder_is_never_picked_up(tmp_path, monkeypatch):
    """The key comes only from the environment, never from a path that only one PC has."""
    home = tmp_path / "home"
    (home / ".keys").mkdir(parents=True)
    (home / ".keys" / "some-key.json").write_text("{}")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    s = config.load_settings("App", env={"PCKIT_DATA_DIR": str(tmp_path / "d")})
    assert s.key_file is None
    assert not hasattr(config, "DEFAULT_KEY_FILE")


def test_env_key_file_wins(tmp_path):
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
