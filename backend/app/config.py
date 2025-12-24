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
    LLM_PROVIDER: str = "ollama"  # "ollama" or "openai"
    OPENAI_API_KEY: Optional[str] = None
    OPENAI_MODEL: str = "gpt-4o-mini"
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.1"
    OLLAMA_EMBED_MODEL: str = "nomic-embed-text"
    RECOMMENDER_CANDIDATE_LIMIT: int = 1200
    RECOMMENDER_RETRIEVAL_K: int = 18
    RECOMMENDER_RESULT_COUNT: int = 3
    
    # Cache settings
    CACHE_TTL_DAYS: int = 30
    
    # CORS settings
    BACKEND_CORS_ORIGINS: str = "http://localhost:3000,http://localhost,http://127.0.0.1:3000"
    
    class Config:
        env_file = ".env"
        case_sensitive = True

settings = Settings() 
