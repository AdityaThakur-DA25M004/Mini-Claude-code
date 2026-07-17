class SettingsManager:
    _instance = None

    def __init__(self):
        self.debug = False
        self.log_level = "INFO"

    def get(self, key: str):
        return getattr(self, key, None)


def get_settings_manager() -> SettingsManager:
    if SettingsManager._instance is None:
        SettingsManager._instance = SettingsManager()
    return SettingsManager._instance


# Backward compatibility alias
def get_config_manager() -> SettingsManager:
    return get_settings_manager()


# Backward compatibility alias
ConfigManager = SettingsManager

# For external dependencies that may import settings
settings = get_settings_manager()
