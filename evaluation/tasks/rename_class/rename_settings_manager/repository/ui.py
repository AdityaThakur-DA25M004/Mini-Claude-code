from config import SettingsManager, get_settings_manager


def render():
    cfg: SettingsManager = get_settings_manager()
    return {"debug": cfg.get("debug")}
