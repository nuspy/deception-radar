"""Connettori delle piattaforme di riunione: configurazione comune.

La configurazione sta in `%LOCALAPPDATA%\\deception-radar\\connectors.json`; segreti (client
secret di Zoom, token del webhook, chiave di Attendee) nel file delle chiavi, mai restituiti
alla GUI.
"""
from __future__ import annotations

import json

from ..config import APP_DIR, ROOT
from ..llm import routing

SECRET_FIELDS = {("zoom", "client_secret"), ("zoom", "webhook_token"), ("bots", "api_key")}


def _path():
    return APP_DIR / "connectors.json"


def load() -> dict:
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("zoom", {"enabled": False, "client_id": "", "max_participants": 6})
    d.setdefault("bots", {"url": "", "public_url": "", "bot_name": "Argus notes"})
    return d


def secret(section: str, field: str) -> str:
    return routing.secret(f"connector:{section}:{field}")


def public() -> dict:
    d = load()
    d["zoom"]["has_secret"] = bool(secret("zoom", "client_secret"))
    d["zoom"]["has_token"] = bool(secret("zoom", "webhook_token"))
    d["bots"]["has_key"] = bool(secret("bots", "api_key"))
    d["extension_path"] = str(ROOT / "connectors" / "extension")
    try:
        import importlib.util
        d["zoom_sdk"] = importlib.util.find_spec("websockets") is not None
    except Exception:  # noqa: BLE001
        d["zoom_sdk"] = False
    return d


def save(d: dict) -> dict:
    cur = load()
    for sec in ("zoom", "bots"):
        incoming = dict(d.get(sec) or {})
        for s2, field in SECRET_FIELDS:
            if s2 == sec and field in incoming:
                v = (incoming.pop(field) or "").strip()
                if v:
                    routing.set_secret(f"connector:{sec}:{field}", v)
        for k in [k for k in incoming if k.startswith("has_")]:
            incoming.pop(k)
        cur[sec] = {**cur.get(sec, {}), **incoming}
    APP_DIR.mkdir(parents=True, exist_ok=True)
    _path().write_text(json.dumps(cur, indent=2), encoding="utf-8")
    return public()
