from __future__ import annotations

import os
from pathlib import Path

APP_DIR_NAME = "HemosComido"
DB_FILENAME = "hemos_comido.sqlite3"
LOG_FILENAME = "block01_latest.log"


def data_dir() -> Path:
    override = os.environ.get("HEMOS_COMIDO_DATA_DIR")
    if override:
        path = Path(override)
    else:
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            path = Path(local_app_data) / APP_DIR_NAME
        else:
            # Solo como fallback de desarrollo fuera de Windows.
            path = Path.home() / ".hemos_comido"
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    return data_dir() / DB_FILENAME


def log_path() -> Path:
    return data_dir() / LOG_FILENAME
