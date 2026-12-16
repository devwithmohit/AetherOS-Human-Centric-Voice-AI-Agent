"""Configuration for AetherOS Windows Bridge."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the Windows host bridge."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    BRAIN_WS_URL: str = "ws://127.0.0.1:8000/ws/bridge"
    WHATSAPP_PROFILE_DIR: str = ".whatsapp-session"
    ALLOWED_APPS: list[str] = [
        "chrome",
        "notepad",
        "calculator",
        "code",
        "vscode",
        "explorer",
        "spotify",
    ]
    USE_MOCK_DRIVER: bool = False
    HEARTBEAT_INTERVAL_SECONDS: int = 20
    RECONNECT_DELAY_SECONDS: float = 3.0


@lru_cache
def get_settings() -> Settings:
    """Return cached bridge settings."""
    return Settings()
