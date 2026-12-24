import os
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_MONGODB = "mongodb://localhost:27017/bookve"


def _mongodb_url() -> str:
    """MONGODB_URI is the name Atlas gives the address in a Vercel project, after a prefix if one was chosen there."""
    prefixed = sorted(name for name in os.environ if name.endswith(("_MONGODB_URI", "_MONGODB_URL")))
    names = ["MONGODB_URI", *(name for name in prefixed if not name.startswith("TEST_"))]
    return next((os.environ[name] for name in names if os.environ.get(name)), LOCAL_MONGODB)


class Settings(BaseSettings):
    """Every setting has a working default: the app runs with no .env and no API key."""

    model_config = SettingsConfigDict(env_file=".env", case_sensitive=True, extra="ignore")

    APP_NAME: str = "BookVe"
    APP_VERSION: str = "2.0.0"
    API_V1_STR: str = "/api/v1"
    BACKEND_CORS_ORIGINS: str = "http://localhost:3000,http://localhost,http://127.0.0.1:3000"

    MONGODB_URL: str = Field(default_factory=_mongodb_url)
    DATABASE_NAME: str = "bookve"

    # On Vercel an instance is paused between requests, so nothing may be left running in the background, and the
    # address of the caller comes from a header that Vercel sets itself and callers cannot forge.
    SERVERLESS: bool = bool(os.environ.get("VERCEL"))

    # Requests a minute from one address: all together, and those that reach Google Books.
    RATE_LIMIT_PER_MINUTE: int = 240
    RATE_LIMIT_SEARCH_PER_MINUTE: int = 60
    MAX_SHELF: int = 2000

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
