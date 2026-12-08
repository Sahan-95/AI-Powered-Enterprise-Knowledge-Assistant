# Configurations in single file

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    gemini_api_key: str

    database_url: str

    app_name: str = "Digital Twin API"

    environment: str = "development"

    model_name: str = "gemini-3.8-flash"

    model_temperature: float = 0.2

    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()