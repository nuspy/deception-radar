"""Le sessioni in corso e chi le guarda.

Ogni sessione in corso ha il suo motore e la sua sorgente; gli eventi del motore (che nascono su
thread diversi) arrivano alle GUI collegate attraverso code asyncio, una per finestra. Una GUI
lenta perde fotogrammi, mai esiti.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from pathlib import Path

from ..config import DATA_DIR, settings
from ..engine import Analyzer
from ..ingest import file as fsrc
from ..ingest.live import LiveFeed, WebRTCHub
from ..ingest.runner import FileSource
from ..llm.tasks import ClaimLLM
from ..session import Session

log = logging.getLogger("radar.manager")
DROPPABLE = {"frame", "wave", "status", "live", "partial"}


class Running:
    def __init__(self, session: Session, analyzer: Analyzer | None) -> None:
        self.session = session
        self.analyzer = analyzer
        self.source = None          # FileSource | LiveFeed | altro con .stop()/.close()
        self.subscribers: set[asyncio.Queue] = set()
        self.started = time.time()
        self.phase = "starting"
        self.progress = 0.0
        self.extra: dict = {}


class Manager:
    def __init__(self) -> None:
        self.running: dict[str, Running] = {}
        self.watchers: dict[str, set[asyncio.Queue]] = {}
        self.loop: asyncio.AbstractEventLoop | None = None
        self.webrtc = WebRTCHub()
        self._lock = threading.Lock()

    # --- eventi verso le GUI ----------------------------------------------

    def broadcast(self, sid: str, evt: dict) -> None:
        loop = self.loop
        if loop is None:
            return
        qs = list(self.watchers.get(sid, ()))
        for q in qs:
            try:
                loop.call_soon_threadsafe(self._put, q, evt)
            except RuntimeError:
                pass

    @staticmethod
    def _put(q: asyncio.Queue, evt: dict) -> None:
        if q.qsize() > 600 and evt.get("type") in DROPPABLE:
            return
        q.put_nowait(evt)

    def subscribe(self, sid: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self.watchers.setdefault(sid, set()).add(q)
        return q

    def unsubscribe(self, sid: str, q: asyncio.Queue) -> None:
        self.watchers.get(sid, set()).discard(q)

    # --- avvio -------------------------------------------------------------

    def _analyzer(self, s: Session, live: bool, profile: str | None = None) -> Analyzer:
        llm = ClaimLLM() if ClaimLLM.any_configured() else None
        an = Analyzer(s, live=live, on_event=lambda e: self.broadcast(s.id, e), llm=llm)
        if profile:
            an.use_profile(profile)
            s.set(profile=an.profile_id)
        return an

    def start_file(self, path: Path, name: str, pace: float = 0.0, source_kind: str = "file",
                   source_value: str | None = None, profile: str | None = None) -> Running:
        s = Session.create(name, source_kind, source_value or str(path), {"file": str(path)})
        an = self._analyzer(s, live=False, profile=profile)
        r = Running(s, an)
        r.phase = "analysing"

        def prog(t, dur):
            r.progress = t / dur if dur else 0.0
            self.broadcast(s.id, {"type": "progress", "t": t, "duration": dur, "phase": r.phase})

        src = FileSource(an, path, pace=pace, on_progress=prog)
        r.source = src
        with self._lock:
            self.running[s.id] = r
        src.start()
        threading.Thread(target=self._reap, args=(s.id,), daemon=True).start()
        return r

    def start_url(self, url: str, name: str | None = None, pace: float = 0.0, profile: str | None = None) -> Running:
        s = Session.create(name or url, "url", url)
        r = Running(s, None)
        r.phase = "downloading"
        with self._lock:
            self.running[s.id] = r

        def work():
            try:
                s.set(status="downloading")
                self.broadcast(s.id, {"type": "progress", "phase": "downloading", "t": 0, "duration": 0})
                p = fsrc.download(url, s.dir / "download", "source", cookies_browser=settings().cookies_browser)
                title = (s.dir / "download" / "title.txt")
                if title.is_file() and (not name or name == url):
                    s.set(name=title.read_text(encoding="utf-8").strip()[:120])
                s.meta["source"]["file"] = str(p)
                s.save_meta()
                an = self._analyzer(s, live=False, profile=profile)
                r.analyzer = an
                r.phase = "analysing"

                def prog(t, dur):
                    r.progress = t / dur if dur else 0.0
                    self.broadcast(s.id, {"type": "progress", "t": t, "duration": dur, "phase": r.phase})

                src = FileSource(an, p, pace=pace, on_progress=prog)
                r.source = src
                self.broadcast(s.id, {"type": "attached"})
                src.start()
                self._reap(s.id)
            except Exception as e:  # noqa: BLE001
                log.exception("download %s", url)
                s.set(status="error", error=str(e))
                self.broadcast(s.id, {"type": "error", "message": str(e)})
                with self._lock:
                    self.running.pop(s.id, None)

        threading.Thread(target=work, daemon=True).start()
        return r

    def start_live(self, name: str, kind: str, extra: dict | None = None, record: bool = True,
                   profile: str | None = None) -> Running:
        s = Session.create(name, kind, name, extra)
        an = self._analyzer(s, live=True, profile=profile)
        feed = LiveFeed(an, record=record)
        r = Running(s, an)
        r.source = feed
        r.phase = "live"
        an.start(video=True, audio=True)
        with self._lock:
            self.running[s.id] = r
        threading.Thread(target=self._reap, args=(s.id,), daemon=True).start()
        threading.Thread(target=self._watchdog, args=(s.id,), daemon=True).start()
        return r

    def _watchdog(self, sid: str) -> None:
        """Una sorgente dal vivo che tace per 20 s si chiude (pagina chiusa, telefono spento)."""
        while True:
            time.sleep(2.0)
            r = self.running.get(sid)
            if r is None or not isinstance(r.source, LiveFeed) or r.source.closed:
                return
            if r.extra.get("stoppers"):
                # finestre e connettori si fermano da sé: una finestra immobile non manda fotogrammi
                return
            f = r.source
            last = max(f.last_video, f.last_audio)
            if last and time.monotonic() - last > 20:
                log.info("sessione %s: nessun dato da 20 s, chiudo", sid)
                self.stop(sid)
                return

    def _reap(self, sid: str) -> None:
        r = self.running.get(sid)
        while r is not None and r.analyzer is None:
            time.sleep(0.5)
            r = self.running.get(sid)
        if r is None:
            return
        r.analyzer.wait()
        r.phase = "done"
        with self._lock:
            self.running.pop(sid, None)

    def stop(self, sid: str) -> bool:
        r = self.running.get(sid)
        if r is None:
            return False
        src = r.source
        for fn in r.extra.get("stoppers", []):
            try:
                fn()
            except Exception:  # noqa: BLE001
                log.exception("arresto della sorgente")
        if isinstance(src, LiveFeed):
            src.close()
            if self.loop is not None:
                asyncio.run_coroutine_threadsafe(self.webrtc.close(sid), self.loop)
        elif src is not None and hasattr(src, "stop"):
            src.stop()
        elif r.analyzer is not None:
            r.analyzer.end()
        if hasattr(src, "close") and not isinstance(src, LiveFeed):
            try:
                src.close()
            except Exception:  # noqa: BLE001
                pass
        return True

    def get(self, sid: str) -> Running | None:
        return self.running.get(sid)


manager = Manager()


def uploads_dir() -> Path:
    d = DATA_DIR / "_uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d
