import os
from typing import List, Optional, Union
from pydantic import AnyHttpUrl, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "Blood Bank & Hospital Management System"
    API_V1_STR: str = "/api/v1"
    PORT: int = 8000
    DEBUG: bool = True

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/blood_mngmnt"

    # Security
    JWT_SECRET_KEY: str = "9ca3dcd8cd585721869e8029bbdf29c2cfc9a4ca1e4054fa89a9c8d5c414995f"
    JWT_ALGORITHM: str = "HS256"
    ANTHROPIC_API_KEY: Optional[str] = None
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # CORS Origins (comma-separated string in env file)
    CORS_ORIGINS: Union[List[str], str] = []

    # Initial Admin Seed
    INITIAL_ADMIN_EMAIL: str = "admin@bloodlink.org"
    INITIAL_ADMIN_PASSWORD: str = "AdminSecurePassword123!"

    INTELLIGENCE_BACKGROUND_ENABLED: bool = True
    INTELLIGENCE_REFRESH_SECONDS: int = 900
    INTELLIGENCE_LOOKBACK_DAYS: int = 90

    model_config = SettingsConfigDict(
        env_file=os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), ".env"),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"
    )

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str) and not v.startswith("["):
            return [i.strip() for i in v.split(",") if i.strip()]
        elif isinstance(v, list):
            return v
        return []


settings = Settings()
