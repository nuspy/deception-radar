"""Lavori in background (esportazioni, riscontro in rete, rianalisi), con avanzamento e annullamento.

Lo stato di ogni lavoro sta in memoria e, alla fine, anche nella sessione (`jobs.json`), così la
GUI ritrova l'esito dopo un riavvio.
"""
from __future__ import annotations

import logging
import threading
import time
import traceback
import uuid

log = logging.getLogger("radar.jobs")


class Job:
    def __init__(self, kind: str, session: str | None, params: dict) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.kind = kind
        self.session = session
        self.params = params
        self.state = "queued"
        self.progress = 0.0
        self.message = ""
        self.result: dict | None = None
        self.error: str | None = None
        self.created = time.time()
        self.finished: float | None = None
        self.cancel = threading.Event()
        self._listeners: list = []

    def json(self) -> dict:
        return {"id": self.id, "kind": self.kind, "session": self.session, "params": self.params,
                "state": self.state, "progress": round(self.progress, 3), "message": self.message,
                "result": self.result, "error": self.error, "created": self.created, "finished": self.finished}

    def update(self, progress: float | None = None, message: str | None = None) -> None:
        if progress is not None:
            self.progress = max(0.0, min(1.0, progress))
        if message is not None:
            self.message = message
        for fn in list(self._listeners):
            try:
                fn(self)
            except Exception:  # noqa: BLE001
                pass


_jobs: dict[str, Job] = {}
_lock = threading.Lock()


def start(kind: str, session: str | None, params: dict, fn, on_change=None) -> Job:
    """`fn(job)` fa il lavoro e ritorna il risultato (dict)."""
    job = Job(kind, session, params)
    if on_change:
        job._listeners.append(on_change)
    with _lock:
        _jobs[job.id] = job

    def run():
        job.state = "running"
        job.update(0.0, "started")
        try:
            job.result = fn(job) or {}
            job.state = "canceled" if job.cancel.is_set() else "done"
            job.update(1.0 if job.state == "done" else None, "done" if job.state == "done" else "canceled")
        except Exception as e:  # noqa: BLE001
            log.error("lavoro %s %s: %s\n%s", kind, job.id, e, traceback.format_exc())
            job.state = "error"
            job.error = str(e)
            job.update(None, f"error: {e}")
        finally:
            job.finished = time.time()
            _persist(job)
            job.update()

    threading.Thread(target=run, name=f"job-{kind}-{job.id}", daemon=True).start()
    return job


def _persist(job: Job) -> None:
    if not job.session:
        return
    try:
        from .session import Session
        s = Session(job.session)
        if not s.exists():
            return
        data = s.read_json("jobs.json", []) or []
        data = [j for j in data if j.get("id") != job.id] + [job.json()]
        s.write_json("jobs.json", data[-50:])
    except Exception:  # noqa: BLE001
        log.exception("salvataggio dello stato del lavoro")


def get(jid: str) -> Job | None:
    return _jobs.get(jid)


def all_jobs() -> list[Job]:
    with _lock:
        return list(_jobs.values())


def for_session(sid: str) -> list[dict]:
    live = [j.json() for j in _jobs.values() if j.session == sid]
    ids = {j["id"] for j in live}
    try:
        from .session import Session
        saved = Session(sid).read_json("jobs.json", []) or []
    except Exception:  # noqa: BLE001
        saved = []
    return sorted(live + [j for j in saved if j.get("id") not in ids], key=lambda j: j.get("created", 0))


def cancel(jid: str) -> bool:
    j = _jobs.get(jid)
    if j is None:
        return False
    j.cancel.set()
    return True
