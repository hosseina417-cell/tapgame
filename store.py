# -*- coding: utf-8 -*-
"""Small, atomic local cache for public market data (no credentials stored)."""
from __future__ import annotations

import json
import os
import re
import tempfile


def data_dir():
    try:
        from kivy.app import App
        app = App.get_running_app()
        if app is not None and app.user_data_dir:
            path = app.user_data_dir
        else:
            path = os.path.join(os.path.expanduser("~"), ".cryptoscope")
    except Exception:
        path = os.path.join(os.path.expanduser("~"), ".cryptoscope")
    os.makedirs(path, exist_ok=True)
    return path


def _cache_path(coin_id):
    raw_id = str(coin_id or "")
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", raw_id)
    if not safe_id or safe_id != raw_id:
        raise ValueError("invalid coin id")
    return os.path.join(data_dir(), "market_" + safe_id + ".json")


def load_cache(coin_id):
    try:
        with open(_cache_path(coin_id), "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        if (isinstance(payload, dict) and isinstance(payload.get("summary"), dict)
                and isinstance(payload.get("candles"), list)):
            return payload
    except (OSError, ValueError, TypeError):
        pass
    return None


def save_cache(coin_id, payload):
    if not isinstance(payload, dict):
        raise ValueError("cache payload must be a dictionary")
    path = _cache_path(coin_id)
    directory = os.path.dirname(path)
    fd, temporary = tempfile.mkstemp(prefix=".market_", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except Exception:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise
