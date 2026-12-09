from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # No default on purpose: if DATABASE_URL is missing, the app fails loudly at startup.
    database_url: str


def get_settings() -> Settings:
    return Settings()
