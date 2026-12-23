from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every setting has a working default: the app runs with no .env and no API key."""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=True, extra="ignore")

    APP_NAME: str = "BookVe"
    APP_VERSION: str = "2.0.0"
    API_V1_STR: str = "/api/v1"
    BACKEND_CORS_ORIGINS: str = "http://localhost:3000,http://localhost,http://127.0.0.1:3000"

    MONGODB_URL: str = "mongodb://localhost:27017/bookve"
    DATABASE_NAME: str = "bookve"

    # Book search. Works without a key, at Google's anonymous quota.
    GOOGLE_BOOKS_API_KEY: Optional[str] = None
    EXTERNAL_TIMEOUT_SEC: float = 5.0
    CACHE_TTL_DAYS: int = 30

    # Local embedding model
    MODEL_DIR: str = "models"
    MODEL_DOWNLOAD: bool = True
    MODEL_THREADS: int = 2

    # Recommender
    RECOMMENDER_CANDIDATE_LIMIT: int = 1200
    RECOMMENDER_SHELF_LIMIT: int = 100
    RECOMMENDER_EMBED_PER_REQUEST: int = 64
    # After responding, look up more books by the reader's authors and genres, and missing covers.
    RECOMMENDER_ENABLE_EXTERNAL_ENRICHMENT: bool = True

    # Optional LLM reranking of the local result: none, gemini, openai, anthropic or ollama
    LLM_PROVIDER: str = "none"
    LLM_TIMEOUT_SEC: float = 4.0
    OPENAI_API_KEY: Optional[str] = None
    OPENAI_MODEL: str = "gpt-4o-mini"
    GEMINI_API_KEY: Optional[str] = None
    GEMINI_MODEL: str = "gemini-3-flash-preview"
    ANTHROPIC_API_KEY: Optional[str] = None
    ANTHROPIC_MODEL: str = "claude-haiku-5-5"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "nemotron-3-nano:30b"


settings = Settings()
