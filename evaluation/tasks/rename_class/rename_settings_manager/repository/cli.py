from config import get_settings_manager


def run():
    cfg = get_settings_manager()
    print(f"Log level: {cfg.get('log_level')}")
