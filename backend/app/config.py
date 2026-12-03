import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from pydantic import field_validator
from pydantic_settings import BaseSettings

BASE_DIR = Path(__file__).resolve().parent.parent

# Load .env only if variables are not already provided by the host environment (e.g. Render/Docker)
load_dotenv(BASE_DIR / ".env", override=False)


def resolve_path(value: Optional[str], default: str) -> str:
    candidate = value if value is not None else default
    path = Path(candidate)
    if path.is_absolute():
        return str(path)
    return str((BASE_DIR / path).resolve())


def normalize_database_url(url: str) -> str:
    """Normalize postgres:// URLs for SQLAlchemy 2.0 and enforce SSL on Supabase."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if "supabase" in url and "sslmode=" not in url:
        separator = "&" if "?" in url else "?"
        url = f"{url}{separator}sslmode=require"
    return url


class Settings(BaseSettings):
    DATABASE_URL: str = "sqlite:///./eye_screening.db"
    JWT_SECRET: str = "glaucoma_super_secret_jwt_key_2026"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440
    CORS_ORIGINS: str = "*"

    # Storage & static web build settings
    UPLOAD_DIR: str = resolve_path(os.getenv("UPLOAD_DIR"), "./data/images")
    REPORT_DIR: str = resolve_path(os.getenv("REPORT_DIR"), "./data/reports")
    STATIC_DIR: str = resolve_path(os.getenv("STATIC_DIR"), "./static")

    # Model settings
    MODEL_PATH: str = resolve_path(os.getenv("MODEL_PATH"), "./app/ml/best_glaucoma_model_refined.pth")
    DR_MODEL_PATH: str = resolve_path(os.getenv("DR_MODEL_PATH"), "./app/ml/best_dr_model.pth")

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _clean_db_url(cls, value: str) -> str:
        return normalize_database_url(value.strip())

    class Config:
        env_file = str(BASE_DIR / ".env")
        env_file_encoding = "utf-8"
        case_sensitive = True


settings = Settings()

# Ensure writable storage directories exist
Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
Path(settings.REPORT_DIR).mkdir(parents=True, exist_ok=True)
