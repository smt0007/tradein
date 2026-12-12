# =============================================================================
# config/env.py
# Minimal .env loader (no external dependency).
#
# Loads KEY=VALUE pairs from the project root .env file into os.environ
# without overwriting variables that are already set in the real environment.
# =============================================================================

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = PROJECT_ROOT / ".env"


def load_env(path: Path | str = ENV_PATH) -> None:
    """Load KEY=VALUE pairs from *path* into os.environ (existing keys win)."""
    path = Path(path)
    if not path.exists():
        return

    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def get_env(name: str, default: str = "") -> str:
    """Return an environment variable as a stripped string."""
    return os.environ.get(name, default).strip()


def get_env_float(name: str, default: float) -> float:
    try:
        return float(get_env(name, str(default)))
    except (TypeError, ValueError):
        return default


def get_env_int(name: str, default: int) -> int:
    try:
        return int(get_env(name, str(default)))
    except (TypeError, ValueError):
        return default


def get_env_bool(name: str, default: bool = False) -> bool:
    value = get_env(name, "1" if default else "0").lower()
    return value in {"1", "true", "yes", "y", "on"}


load_env()
