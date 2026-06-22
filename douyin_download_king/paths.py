from __future__ import annotations

import sys
from pathlib import Path


def app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def settings_path() -> Path:
    return app_root() / "config" / "settings.json"


def default_download_dir() -> Path:
    return app_root() / "downloads"


def downloads_db_path() -> Path:
    return app_root() / "data" / "downloads.db"
