from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent if BASE_DIR.name == "server" else BASE_DIR
load_dotenv(PROJECT_ROOT / ".env", override=False)

DEFAULT_CREDENTIALS_PATH = BASE_DIR / "serviceAccountKey.json"


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _resolve_candidate_path(path_value: str | Path) -> Path:
    candidate = Path(path_value).expanduser()
    if not candidate.is_absolute():
        candidate = (PROJECT_ROOT / candidate).resolve()
    return candidate


def get_firebase_credentials_path() -> Path | None:
    env_path = os.getenv("FIREBASE_SERVICE_ACCOUNT_PATH")
    if env_path:
        candidate = _resolve_candidate_path(env_path)
        if candidate.exists():
            return candidate

    if DEFAULT_CREDENTIALS_PATH.exists():
        return DEFAULT_CREDENTIALS_PATH

    return None


class Settings:
    api_key: str = os.getenv("ALERT_API_KEY", "")
    app_name: str = os.getenv("APP_NAME", "SIA-Queimadas API")
    debug: bool = _as_bool(os.getenv("DEBUG"), False)
    firebase_credentials_path: str | None = (
        str(get_firebase_credentials_path()) if get_firebase_credentials_path() else None
    )
    firebase_enabled: bool = firebase_credentials_path is not None


settings = Settings()
