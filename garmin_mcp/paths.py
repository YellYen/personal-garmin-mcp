"""All file locations, resolved from the project folder (never the working directory)."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SECRETS_DIR = PROJECT_ROOT / ".secrets"
API_KEY_FILE = SECRETS_DIR / "api-key"
TOKEN_CACHE_FILE = SECRETS_DIR / "bearer-token.json"
EVERFIT_SESSION_FILE = SECRETS_DIR / "everfit-session.json"
DATA_DIR = PROJECT_ROOT / "data"
CACHE_DIR = DATA_DIR / "cache"
ACTIVITY_DIR = DATA_DIR / "activities"
EVERFIT_CACHE_DIR = DATA_DIR / "everfit"
