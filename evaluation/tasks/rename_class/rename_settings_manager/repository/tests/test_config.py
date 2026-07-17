from config import SettingsManager, get_settings_manager


def test_singleton():
    a = get_settings_manager()
    b = get_settings_manager()
    assert a is b


def test_get():
    cfg = SettingsManager()
    assert cfg.get("debug") is False
