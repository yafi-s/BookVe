from pydantic_settings import BaseSettings
from typing import Optional
import os

class Settings(BaseSettings):
    # Application settings
    APP_NAME: str = "BookVe"
    APP_VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"

    ADMIN_API_KEY: Optional[str] = None
    
    # MongoDB settings
    MONGODB_URL: str = "mongodb://localhost:27017/bookve"
    DATABASE_NAME: str = "bookve"
    
    # External API settings
    GOOGLE_BOOKS_API_KEY: Optional[str] = None
    WEBNOVEL_API_URL: Optional[str] = None

    # LLM settings
    LLM_PROVIDER: str = "gemini"  # "ollama", "openai", or "gemini"
    OPENAI_API_KEY: Optional[str] = None
    OPENAI_MODEL: str = "gpt-4o-mini"
    GEMINI_API_KEY: Optional[str] = None
    GEMINI_MODEL: str = "models/gemini-3-flash-preview"
    GEMINI_MAX_RETRIES: int = 0
    GEMINI_REQUEST_TIMEOUT_SEC: float = 12.0
    GEMINI_FALLBACK_MODELS: str = (
        "models/gemini-2.5-flash-lite,"
        "models/gemini-2.5-flash,"
        "models/gemma-3-12b-it,"
        "models/gemma-3-1b-it,"
        "models/gemma-3-27b-it,"
        "models/gemma-3-2b-it,"
        "models/gemma-3-4b-it"
    )
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "nemotron-3-nano:30b"
    OLLAMA_EMBED_MODEL: str = "nomic-embed-text"
    RECOMMENDER_CANDIDATE_LIMIT: int = 1200
    RECOMMENDER_RETRIEVAL_K: int = 18
    RECOMMENDER_RESULT_COUNT: int = 3
    RECOMMENDER_MIN_CANDIDATE_POOL: int = 120
    RECOMMENDER_EXTERNAL_FETCH_LIMIT: int = 36
    RECOMMENDER_EXTERNAL_TIMEOUT_SEC: float = 10.0
    RECOMMENDER_ENABLE_EXTERNAL_ENRICHMENT: bool = True
    RECOMMENDER_ENABLE_NOVGO_FETCH: bool = True
    RECOMMENDER_LIBRARY_MAX_ITEMS: int = 20
    RECOMMENDER_LLM_CANDIDATE_LIMIT: int = 30
    RECOMMENDER_TOOL_QUERY_LIMIT: int = 2
    
    # Cache settings
    CACHE_TTL_DAYS: int = 30
    
    # CORS settings
    BACKEND_CORS_ORIGINS: str = "http://localhost:3000,http://localhost,http://127.0.0.1:3000"
    
    class Config:
        env_file = ".env"
        case_sensitive = True

settings = Settings() 
