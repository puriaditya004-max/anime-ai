from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Anime AI Studio"
    environment: str = "development"
    database_url: str = "sqlite:///storage/assets/story_memory.sqlite3"
    redis_url: str = "redis://localhost:6379/0"
    storage_dir: str = "storage"

    auth_required: bool = False
    auth_secret: str = ""
    asset_signing_secret: str = ""
    access_token_minutes: int = 60
    rate_limit_per_minute: int = 120

    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    gemini_api_base: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_embedding_model: str = "gemini-embedding-2"
    memory_vector_enabled: bool = False
    image_model: str = "gemini-nano-banana-3"
    video_model: str = "gemini-omni-1.2-flash"
    voice_model: str = "gemini-3.8-flash-tts"
    music_model: str = "lyria-4"
    media_timeout_seconds: int = 300
    max_api_calls_per_run: int = 200
    visual_style: str = "anime film, hand-painted 2D"

    story_chunk_chars: int = 30000
    max_upload_bytes: int = 50 * 1024 * 1024
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    def validate_security(self) -> None:
        if self.environment.casefold() == "production":
            if not self.auth_required:
                raise ValueError("AUTH_REQUIRED must be enabled in production.")
            if len(self.auth_secret) < 32:
                raise ValueError("AUTH_SECRET must be at least 32 characters in production.")
            if len(self.asset_signing_secret) < 32:
                raise ValueError("ASSET_SIGNING_SECRET must be at least 32 characters in production.")


settings = Settings()
