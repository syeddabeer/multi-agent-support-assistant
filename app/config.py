from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = Field(default="postgresql+psycopg://pagila:pagila@localhost:5432/pagila")
    openai_api_key: str = Field(default="")
    openai_model: str = Field(default="gpt-5.4-mini")
    log_level: str = Field(default="INFO")
    llm_timeout_seconds: float = Field(default=20.0)
    llm_max_retries: int = Field(default=2)


@lru_cache
def get_settings() -> Settings:
    return Settings()
