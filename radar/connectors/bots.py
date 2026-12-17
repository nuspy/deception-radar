"""Bot nelle riunioni con Attendee (codice aperto, ospitato in proprio): Google Meet, Teams, Zoom.

- Il bot entra con il link della riunione e manda l'audio della riunione in tempo reale al radar
  (WebSocket `/ws/attendee/<token>`): analisi dal vivo della voce e delle parole.
- A riunione finita il radar scarica la registrazione (video) e la analizza per intero, volti
  compresi, come un file.

Serve l'indirizzo di Attendee, la sua chiave e un indirizzo pubblico del radar raggiungibile dal bot.
"""
from __future__ import annotations

import base64
import logging
import secrets
import threading
import time
from pathlib import Path

import numpy as np
import requests

from . import load, secret

log = logging.getLogger("radar.bots")
_by_token: dict[str, dict] = {}


def _api(path: str) -> str:
    return load()["bots"]["url"].rstrip("/") + "/api/v1" + path


def _headers() -> dict:
    return {"Authorization": f"Token {secret('bots', 'api_key')}", "Content-Type": "application/json"}


def join(manager, meeting_url: str, name: str | None = None) -> dict:
    cfg = load()["bots"]
    if not cfg.get("url"):
        raise RuntimeError("Attendee address not set")
    token = secrets.token_urlsafe(16)
    r = manager.start_live(name or f"Meeting {meeting_url[:60]}", "bot", {"meeting_url": meeting_url}, record=False)
    pub = (cfg.get("public_url") or "").rstrip("/")
    body = {"meeting_url": meeting_url, "bot_name": cfg.get("bot_name") or "Argus notes"}
    if pub:
        ws = pub.replace("https://", "wss://").replace("http://", "ws://") + f"/ws/attendee/{token}"
        body["websocket_settings"] = {"audio": {"url": ws, "sample_rate": 16000}}
    resp = requests.post(_api("/bots"), json=body, headers=_headers(), timeout=30)
    if resp.status_code >= 400:
        manager.stop(r.session.id)
        raise RuntimeError(f"Attendee {resp.status_code}: {resp.text[:300]}")
    bot = resp.json()
    info = {"bot": bot.get("id"), "session": r.session.id, "feed": r.source, "manager": manager,
            "meeting_url": meeting_url}
    _by_token[token] = info
    r.extra["stoppers"] = [lambda: leave(bot.get("id"))]
    r.session.set(bot=bot.get("id"))
    threading.Thread(target=_watch, args=(info,), daemon=True).start()
    return {"session": r.session.id, "bot": bot.get("id")}


def leave(bot_id: str) -> None:
    try:
        requests.post(_api(f"/bots/{bot_id}/leave"), headers=_headers(), timeout=15)
    except requests.RequestException:
        pass


def on_audio_message(token: str, msg: dict) -> None:
    info = _by_token.get(token)
    if info is None:
        return
    data = (msg.get("data") or {})
    chunk = data.get("chunk")
    if not chunk:
        return
    pcm = np.frombuffer(base64.b64decode(chunk), "<i2").astype(np.float32) / 32768.0
    info["feed"].audio(pcm, int(data.get("sample_rate") or 16000))


def _watch(info: dict) -> None:
    """A riunione finita: chiude la sessione dal vivo e analizza la registrazione completa."""
    bot = info["bot"]
    while True:
        time.sleep(15)
        try:
            st = requests.get(_api(f"/bots/{bot}"), headers=_headers(), timeout=15).json()
        except requests.RequestException:
            continue
        state = (st.get("state") or "").lower()
        if state in ("ended", "fatal_error", "data_deleted"):
            break
    info["manager"].stop(info["session"])
    if state != "ended":
        return
    try:
        rec = requests.get(_api(f"/bots/{bot}/recording"), headers=_headers(), timeout=30).json()
        url = rec.get("url")
        if not url:
            return
        from ..server.manager import uploads_dir
        dest = uploads_dir() / f"attendee_{bot}.mp4"
        with requests.get(url, stream=True, timeout=600) as r, dest.open("wb") as f:
            for b in r.iter_content(1 << 20):
                f.write(b)
        info["manager"].start_file(Path(dest), f"Meeting recording {time.strftime('%Y-%m-%d %H:%M')}",
                                   source_kind="bot", source_value=info["meeting_url"])
    except Exception:  # noqa: BLE001
        log.exception("registrazione del bot %s", bot)
