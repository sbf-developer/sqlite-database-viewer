"""Persist Database Viewer's paging preference."""

import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from sqlite_source import MAX_PAGE_SIZE, PAGE_SIZE


def settings_path():
    root = os.environ.get("LOCALAPPDATA") or Path.home() / ".config"
    return Path(root) / "Database Viewer" / "settings.json"


def load_page_size():
    try:
        data = json.loads(settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return PAGE_SIZE
    size = data.get("page_size") if isinstance(data, dict) else None
    return size if type(size) is int and 1 <= size <= MAX_PAGE_SIZE else PAGE_SIZE


def save_page_size(size):
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temporary:
            temporary_path = Path(temporary.name)
            json.dump({"page_size": size}, temporary)
        temporary_path.replace(path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
