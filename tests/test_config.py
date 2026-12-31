import pytest
from bot.config import load_config, Config


def test_load_config_returns_config_object(tmp_path):
    config_file = tmp_path / "config.yaml"
    config_file.write_text("""
guild_id: 999999999999999999
admins:
  user_ids:
    - 111111111111111111
""")
    config = load_config(str(config_file))
    assert isinstance(config, Config)


def test_config_admin_user_ids(tmp_path):
    config_file = tmp_path / "config.yaml"
    config_file.write_text("""
guild_id: 999999999999999999
admins:
  user_ids:
    - 111111111111111111
    - 222222222222222222
""")
    config = load_config(str(config_file))
    assert 111111111111111111 in config.admin_user_ids
    assert 222222222222222222 in config.admin_user_ids


def test_config_channels(tmp_path):
    config_file = tmp_path / "config.yaml"
    config_file.write_text("""
guild_id: 999999999999999999
admins:
  user_ids: []
channels:
  world_decs: 12345
  graveyard: 67890
""")
    config = load_config(str(config_file))
    assert config.channels["world_decs"] == 12345
    assert config.channels["graveyard"] == 67890


def test_config_missing_file_raises():
    with pytest.raises(FileNotFoundError):
        load_config("/nonexistent/path/config.yaml")


def test_config_diplo_category_ids(tmp_path):
    config_file = tmp_path / "config.yaml"
    config_file.write_text("""
guild_id: 999999999999999999
admins:
  user_ids: []
diplo_category_ids:
  - 100000000000000002
  - 100000000000000003
""")
    config = load_config(str(config_file))
    assert config.diplo_category_ids == [100000000000000002, 100000000000000003]


def test_config_diplo_category_ids_defaults_to_empty_list(tmp_path):
    config_file = tmp_path / "config.yaml"
    config_file.write_text("""
guild_id: 999999999999999999
admins:
  user_ids: []
""")
    config = load_config(str(config_file))
    assert config.diplo_category_ids == []
