from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Anime AI"
    database_url: str = "postgresql+psycopg://anime:anime@localhost:5432/anime_ai"
    redis_url: str = "redis://localhost:6379/0"
    storage_dir: str = "storage"

    # LLM (Model Router)
    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-4-hydrogen"

    # Story Parser: ek LLM call me kitne characters bhejne hain
    story_chunk_chars: int = 30000

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()