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
    
    # Cache settings
    CACHE_TTL_DAYS: int = 30
    
    # CORS settings
    BACKEND_CORS_ORIGINS: str = "http://localhost:3000,http://localhost,http://127.0.0.1:3000"
    
    class Config:
        env_file = ".env"
        case_sensitive = True

settings = Settings() 