"""Firecrawl locale, acceso e spento dal radar.

- Se l'indirizzo risponde già, lo si usa e lo si lascia acceso: lo sta usando qualcun altro.
- Se Docker Desktop è chiuso lo si apre e si aspetta che risponda; a lavoro finito lo si
  richiude solo se l'aveva aperto il radar.
- Avvio: il solo servizio `firecrawl` del profilo (Compose accende le sue dipendenze, non il
  resto del progetto). Arresto: `stop` dei suoi servizi, mai `down` (toglierebbe anche la rete
  e i contenitori degli altri).
- Spegnimento dopo `idle_minutes` senza richieste.
Tutti i comandi si possono sostituire nelle impostazioni («start» e «stop»).
"""
from __future__ import annotations

import logging
import shlex
import shutil
import subprocess
import threading
import time

import requests

from ..llm import routing

log = logging.getLogger("radar.firecrawl")
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_lock = threading.Lock()
_state = {"started_by_us": False, "docker_by_us": False, "last_use": 0.0, "timer": None}


def _cfg() -> dict:
    return routing.load()["firecrawl"]


def up(url: str | None = None, timeout: float = 3.0) -> bool:
    url = (url or _cfg()["url"]).rstrip("/")
    for path in ("/", "/v1/health", "/health"):
        try:
            r = requests.get(url + path, timeout=timeout)
            if r.status_code < 500:
                return True
        except requests.RequestException:
            continue
    return False


def _docker() -> str:
    return shutil.which("docker") or r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"


def docker_running() -> bool:
    try:
        return subprocess.run([_docker(), "info"], capture_output=True, timeout=15,
                              creationflags=_NO_WINDOW).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _run(cmd: list[str] | str, timeout: float = 600) -> tuple[bool, str]:
    args = cmd if isinstance(cmd, list) else shlex.split(cmd, posix=False)
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout, creationflags=_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, str(e)
    return p.returncode == 0, (p.stdout + p.stderr)[-600:]


def status() -> dict:
    c = _cfg()
    return {"url": c["url"], "up": up(c["url"], 2.0), "docker": docker_running(),
            "started_by_radar": _state["started_by_us"], "idle_minutes": c["idle_minutes"]}


def ensure_running(reason: str = "") -> dict:
    """Accende Firecrawl se serve. Ritorna {"ok", "message", "started"}."""
    c = _cfg()
    with _lock:
        _state["last_use"] = time.monotonic()
        if up(c["url"]):
            _arm_idle()
            return {"ok": True, "message": "Firecrawl already answering", "started": False}
        if not c.get("start") and not c.get("compose_file"):
            return {"ok": False, "message": "Firecrawl is not answering and no start command or compose file is set "
                                            "(Settings → Other reports)", "started": False}
        if not c.get("start") and not docker_running():
            exe = c.get("docker_desktop")
            if not exe:
                return {"ok": False, "message": "Docker Desktop is closed and no path is set"}
            log.info("apro Docker Desktop")
            try:
                subprocess.Popen([exe], creationflags=_NO_WINDOW)
            except OSError as e:
                return {"ok": False, "message": f"Docker Desktop did not start: {e}"}
            _state["docker_by_us"] = True
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline and not docker_running():
                time.sleep(3)
            if not docker_running():
                return {"ok": False, "message": "Docker Desktop did not answer within 3 minutes"}
        if c.get("start"):
            ok, out = _run(c["start"])
        else:
            ok, out = _run([_docker(), "compose", "-f", c["compose_file"], "--profile", c["profile"],
                            "up", "-d", c["service"]], timeout=1800)
        if not ok:
            return {"ok": False, "message": f"start failed: {out.strip()[-300:]}"}
        _state["started_by_us"] = True
        deadline = time.monotonic() + float(c.get("wait_seconds") or 240)
        while time.monotonic() < deadline:
            if up(c["url"]):
                _arm_idle()
                log.info("Firecrawl acceso (%s)", reason)
                return {"ok": True, "message": "Firecrawl started", "started": True}
            time.sleep(3)
        return {"ok": False, "message": "Firecrawl started but does not answer"}


def touch() -> None:
    _state["last_use"] = time.monotonic()


def _arm_idle() -> None:
    t = _state.get("timer")
    if t is not None:
        t.cancel()
    if not _state["started_by_us"]:
        return
    minutes = float(_cfg().get("idle_minutes") or 5)
    tm = threading.Timer(60.0, _check_idle, args=(minutes,))
    tm.daemon = True
    _state["timer"] = tm
    tm.start()


def _check_idle(minutes: float) -> None:
    if time.monotonic() - _state["last_use"] >= minutes * 60:
        stop()
    else:
        _arm_idle()


def stop(force: bool = False) -> dict:
    """Spegne Firecrawl se l'ha acceso il radar (o sempre, con `force`)."""
    c = _cfg()
    with _lock:
        if not _state["started_by_us"] and not force:
            return {"ok": True, "message": "left running: the radar did not start it"}
        if c.get("stop"):
            ok, out = _run(c["stop"])
        else:
            ok, out = _run([_docker(), "compose", "-f", c["compose_file"], "--profile", c["profile"],
                            "stop", *c["services"]], timeout=300)
        _state["started_by_us"] = False
        msg = "Firecrawl stopped" if ok else f"stop failed: {out.strip()[-300:]}"
        if ok and _state["docker_by_us"]:
            # Docker Desktop si richiude solo se l'aveva aperto il radar
            _run([_docker(), "desktop", "stop"], timeout=120)
            _state["docker_by_us"] = False
            msg += "; Docker Desktop closed"
        return {"ok": ok, "message": msg}
