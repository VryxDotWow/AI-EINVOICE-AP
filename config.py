import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

APP_NAME = "DECIBELS AI"
APP_VERSION = "1.0.0"
DATABASE_URL = os.getenv("DATABASE_URL", "")
FASTROUTER_API_KEY = os.getenv("FASTROUTER_API_KEY", "")
FASTROUTER_MODEL = os.getenv("FASTROUTER_MODEL", "")
MAX_OUTPUT_SECONDS = float(os.getenv("MAX_OUTPUT_SECONDS", "10"))
DEFAULT_SAMPLE_RATE = int(os.getenv("SAMPLE_RATE", "44100"))
