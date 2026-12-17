"""Da un file (o da un link scaricato) al motore.

Il video si decodifica e l'audio si spinge nel motore insieme ai fotogrammi, con lo stesso
orologio: così la fusione chiude ogni frase quando entrambe le parti l'hanno superata.
`pace=0` va più veloce che può; `pace=1` va al passo del video (utile per le prove dal vivo).
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

import numpy as np

from ..engine import Analyzer
from . import file as fsrc

log = logging.getLogger("radar.runner")
SR = 16000


class FileSource(threading.Thread):
    def __init__(self, analyzer: Analyzer, path: Path, pace: float = 0.0, on_progress=None) -> None:
        super().__init__(name=f"source-{analyzer.session.id[-6:]}", daemon=True)
        self.an = analyzer
        self.path = Path(path)
        self.pace = pace
        self.on_progress = on_progress
        self._stop = threading.Event()
        self.error: str | None = None

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        an = self.an
        s = an.session
        try:
            info = fsrc.probe(self.path)
            s.set(video=info.get("video"), duration=info.get("duration"), status="preparing")
            # copia riproducibile dal browser (H.264 + AAC): serve alla GUI e alle uscite
            orig = s.path("original.mp4")
            if not orig.is_file():
                fsrc.ensure_browser_playable(self.path, orig)
            audio = fsrc.read_audio(self.path)
            has_video = info.get("video") is not None
            an.start(video=has_video, audio=len(audio) > 0)
            duration = info.get("duration") or (len(audio) / SR)
            pos = 0
            t_start = time.monotonic()
            last_prog = 0.0
            if has_video:
                for t, rgb in fsrc.iter_video(self.path, max_side=1280):
                    if self._stop.is_set():
                        break
                    target = min(len(audio), int((t + 0.1) * SR))
                    if target > pos:
                        an.push_audio(audio[pos:target])
                        pos = target
                    an.push_video(t, rgb)
                    if self.pace:
                        wait = t_start + t / self.pace - time.monotonic()
                        if wait > 0:
                            time.sleep(wait)
                    if self.on_progress and t - last_prog >= 0.5:
                        last_prog = t
                        self.on_progress(t, duration)
            step = SR // 2
            while pos < len(audio) and not self._stop.is_set():
                an.push_audio(audio[pos:pos + step])
                pos += step
                if self.pace:
                    wait = t_start + pos / SR / self.pace - time.monotonic()
                    if wait > 0:
                        time.sleep(wait)
            if self.on_progress:
                self.on_progress(duration, duration)
        except Exception as e:  # noqa: BLE001
            log.exception("sorgente %s", self.path)
            self.error = str(e)
            s.set(status="error", error=str(e))
            an.emit({"type": "error", "message": str(e)})
        finally:
            an.end()
