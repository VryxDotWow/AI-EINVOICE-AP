from __future__ import annotations
import os
from pathlib import Path
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")

class Settings:
    DATABASE_URL = os.getenv("DATABASE_URL", "")
    HOST = os.getenv("HOST", "127.0.0.1")
    PORT = int(os.getenv("PORT", "8765"))
    MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "25"))
    DATA_DIR = Path(os.getenv("DATA_DIR", str(PROJECT_ROOT / "data"))).resolve()
    UPLOAD_DIR = DATA_DIR / "Uploaded-Doc"
    ALLOWED_EXTENSIONS = {"pdf", "jpg", "jpeg", "png"}

settings = Settings()
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
