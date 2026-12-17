"""Sessione: una cartella per analisi e un indice SQLite di tutte le sessioni.

    sessions/<data>_<nome>/
        session.json      sorgente, modelli e versioni, impostazioni, stato
        original.mp4      il video (o la registrazione del flusso dal vivo), riproducibile dal browser
        audio.wav         audio a 16 kHz mono
        frames.npz        tutti i volti, fotogramma per fotogramma
        prosody.npz       altezza e intensità della voce ogni 10 ms
        wave.npy          l'onda per la vista (un valore ogni 20 ms)
        transcript.json   parole con tempi e parlante, tratti di parlato
        evidence.json     l'indice delle evidenze: affermazioni, esiti, segnali, spiegazioni, riscontri
        exports/          le uscite chieste
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
import unicodedata
from dataclasses import asdict
from pathlib import Path

from . import DISCLAIMER, ENGINE_NAME, ENGINE_VERSION, __version__
from .config import DATA_DIR, settings

_db_lock = threading.Lock()
_file_locks: dict[str, threading.Lock] = {}
_file_locks_guard = threading.Lock()


def _lock_for(path: Path) -> threading.Lock:
    with _file_locks_guard:
        return _file_locks.setdefault(str(path), threading.Lock())


def _replace(tmp: Path, dest: Path) -> None:
    """Sostituzione atomica; su Windows un lettore che ha il file aperto la fa fallire per un attimo."""
    for k in range(40):
        try:
            tmp.replace(dest)
            return
        except PermissionError:
            time.sleep(0.025 * (k + 1))
    tmp.replace(dest)


def _read_text(path: Path) -> str:
    for k in range(40):
        try:
            return path.read_text(encoding="utf-8")
        except PermissionError:
            time.sleep(0.025 * (k + 1))
    return path.read_text(encoding="utf-8")


def _slug(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    return t[:40] or "session"


def _db() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DATA_DIR / "index.db", check_same_thread=False)
    c.execute("""CREATE TABLE IF NOT EXISTS sessions (
        id TEXT PRIMARY KEY, name TEXT, created REAL, source_kind TEXT, source TEXT,
        status TEXT, duration REAL, claims INTEGER, flagged INTEGER, updated REAL)""")
    return c


class Session:
    def __init__(self, sid: str) -> None:
        self.id = sid
        self.dir = DATA_DIR / sid
        self.meta: dict = {}
        p = self.dir / "session.json"
        if p.is_file():
            with _lock_for(p):
                self.meta = json.loads(_read_text(p))

    @classmethod
    def create(cls, name: str, source_kind: str, source: str, extra: dict | None = None) -> "Session":
        stamp = time.strftime("%Y%m%d-%H%M%S")
        sid = f"{stamp}_{_slug(name)}"
        n = 2
        while (DATA_DIR / sid).exists():
            sid = f"{stamp}_{_slug(name)}-{n}"
            n += 1
        s = cls(sid)
        s.dir.mkdir(parents=True)
        (s.dir / "exports").mkdir()
        s.meta = {
            "id": sid, "name": name, "created": time.time(),
            "source": {"kind": source_kind, "value": source, **(extra or {})},
            "status": "created", "engine": {"name": ENGINE_NAME, "version": ENGINE_VERSION, "app": __version__},
            "settings": asdict(settings()), "disclaimer": DISCLAIMER,
            "duration": 0.0, "video": None, "subject": None, "language": None,
        }
        s.save_meta()
        return s

    def path(self, name: str) -> Path:
        return self.dir / name

    def exists(self) -> bool:
        return (self.dir / "session.json").is_file()

    def save_meta(self) -> None:
        dest = self.dir / "session.json"
        with _lock_for(dest):
            tmp = self.dir / f"session.json.{threading.get_ident()}.tmp"
            tmp.write_text(json.dumps(self.meta, indent=2, ensure_ascii=False), encoding="utf-8")
            _replace(tmp, dest)
        self._index()

    def set(self, **kw) -> None:
        """Cambia solo i campi indicati, partendo dal file: il motore e le richieste della GUI
        hanno ognuno il suo oggetto sessione e non devono cancellarsi i campi a vicenda."""
        dest = self.dir / "session.json"
        with _lock_for(dest):
            if dest.is_file():
                try:
                    disk = json.loads(_read_text(dest))
                    # vince il file per i campi che ha; restano i campi solo locali
                    self.meta = {**self.meta, **disk}
                except ValueError:
                    pass
            self.meta.update(kw)
            tmp = self.dir / f"session.json.{threading.get_ident()}.tmp"
            tmp.write_text(json.dumps(self.meta, indent=2, ensure_ascii=False), encoding="utf-8")
            _replace(tmp, dest)
        self._index()

    def read_json(self, name: str, default=None):
        p = self.dir / name
        if not p.is_file():
            return default
        with _lock_for(p):
            return json.loads(_read_text(p))

    def write_json(self, name: str, data) -> None:
        dest = self.dir / name
        with _lock_for(dest):
            tmp = self.dir / f"{name}.{threading.get_ident()}.tmp"
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            _replace(tmp, dest)
        if name == "evidence.json":
            self._index()

    def _index(self) -> None:
        ev = self.read_json("evidence.json", {}) or {}
        claims = ev.get("claims", [])
        flagged = sum(1 for c in claims if (c.get("verdict") or {}).get("label") in ("LIE", "FABRICATED"))
        m = self.meta
        with _db_lock:
            c = _db()
            c.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,?,?,?,?,?,?,?,?)", (
                self.id, m.get("name"), m.get("created"), (m.get("source") or {}).get("kind"),
                (m.get("source") or {}).get("value"), m.get("status"), m.get("duration") or 0.0,
                sum(1 for c_ in claims if c_.get("verdict")), flagged, time.time()))
            c.commit()
            c.close()


def list_sessions() -> list[dict]:
    with _db_lock:
        c = _db()
        rows = c.execute("SELECT id, name, created, source_kind, source, status, duration, claims, flagged "
                         "FROM sessions ORDER BY created DESC").fetchall()
        c.close()
    out = []
    for r in rows:
        if not (DATA_DIR / r[0] / "session.json").is_file():
            continue
        out.append(dict(zip(("id", "name", "created", "source_kind", "source", "status", "duration",
                             "claims", "flagged"), r)))
    return out


def delete_session(sid: str) -> None:
    import shutil
    d = DATA_DIR / sid
    if d.is_dir() and d.parent == DATA_DIR:
        shutil.rmtree(d)
    with _db_lock:
        c = _db()
        c.execute("DELETE FROM sessions WHERE id=?", (sid,))
        c.commit()
        c.close()


def rebuild_index() -> None:
    """Ricostruisce l'indice dalle cartelle (se il file del database si è perso)."""
    if not DATA_DIR.is_dir():
        return
    for d in DATA_DIR.iterdir():
        if (d / "session.json").is_file():
            Session(d.name)._index()
