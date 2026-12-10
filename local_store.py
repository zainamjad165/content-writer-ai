"""Best-effort browser persistence for saved brands and recent projects.

Uses streamlit-local-storage when it is installed; otherwise everything still works
with the in-session store and the JSON backup download. Never raises."""
from __future__ import annotations

import json

try:
    from streamlit_local_storage import LocalStorage
    _ls = LocalStorage()
    _OK = True
except Exception:
    _ls = None
    _OK = False

KEY = "content_writer_ai_v1"


def load_saved() -> dict:
    if not _OK:
        return {}
    try:
        raw = _ls.getItem(KEY)
        return json.loads(raw) if raw else {}
    except Exception:
        return {}


def persist_saved(data: dict) -> None:
    if not _OK:
        return
    try:
        _ls.setItem(KEY, json.dumps(data, ensure_ascii=False))
    except Exception:
        pass