"""Registrazione di un flusso dal vivo in `original.mp4` (H.264 + AAC), con tempi variabili.

Video e audio arrivano da thread o coroutine diverse: un lucchetto tiene in ordine la scrittura.
I tempi sono in millisecondi dall'inizio della sessione, gli stessi del motore.
"""
from __future__ import annotations

import fractions
import logging
import threading
from pathlib import Path

import av
import numpy as np

log = logging.getLogger("radar.recorder")


class Recorder:
    def __init__(self, path: Path, audio_rate: int = 48000, audio_layout: str = "mono") -> None:
        self.path = Path(path)
        self.audio_rate = audio_rate
        self.audio_layout = audio_layout
        self.c = av.open(str(self.path), mode="w", format="mp4", options={"movflags": "+faststart"})
        self.v = None
        self.a = None
        self._lock = threading.Lock()
        self._last_vpts = -1
        self._apts = 0
        self._pending_audio: list[np.ndarray] = []
        self.closed = False

    def _video_stream(self, w: int, h: int):
        for codec, opts in (("h264_nvenc", {"preset": "p4", "cq": "23"}),
                            ("libx264", {"preset": "veryfast", "crf": "23"})):
            try:
                s = self.c.add_stream(codec, rate=30, options=opts)
                s.width, s.height = w - w % 2, h - h % 2
                s.pix_fmt = "yuv420p"
                s.time_base = fractions.Fraction(1, 1000)
                s.codec_context.time_base = fractions.Fraction(1, 1000)
                return s
            except Exception as e:  # noqa: BLE001
                log.info("codificatore %s non disponibile: %s", codec, e)
        raise RuntimeError("nessun codificatore H.264")

    def video(self, t: float, rgb: np.ndarray) -> None:
        with self._lock:
            if self.closed:
                return
            if self.v is None:
                h, w = rgb.shape[:2]
                self.v = self._video_stream(w, h)
                if self.a is None:
                    self._add_audio()
                    # l'audio arrivato prima del primo fotogramma si scrive ora, dal tempo zero
                    for pcm in self._pending_audio:
                        self._write_audio(pcm)
                    self._pending_audio = []
            pts = int(round(t * 1000))
            if pts <= self._last_vpts:
                pts = self._last_vpts + 1
            self._last_vpts = pts
            h, w = self.v.height, self.v.width
            frame = av.VideoFrame.from_ndarray(np.ascontiguousarray(rgb[:h, :w]), format="rgb24")
            frame.pts = pts
            frame.time_base = fractions.Fraction(1, 1000)
            for pkt in self.v.encode(frame):
                self.c.mux(pkt)

    def _add_audio(self) -> None:
        self.a = self.c.add_stream("aac", rate=self.audio_rate)
        self.a.layout = self.audio_layout
        self.a.time_base = fractions.Fraction(1, self.audio_rate)

    def audio(self, pcm: np.ndarray) -> None:
        """`pcm`: float32 mono alla frequenza del registratore."""
        with self._lock:
            if self.closed:
                return
            if self.a is None:
                # i flussi del contenitore si creano al primo fotogramma: fino ad allora si accumula
                self._pending_audio.append(pcm)
                return
            self._write_audio(pcm)

    def _write_audio(self, pcm: np.ndarray) -> None:
        frame = av.AudioFrame.from_ndarray(pcm.astype(np.float32).reshape(1, -1), format="fltp",
                                           layout=self.audio_layout)
        frame.sample_rate = self.audio_rate
        frame.pts = self._apts
        frame.time_base = fractions.Fraction(1, self.audio_rate)
        self._apts += pcm.shape[-1]
        for pkt in self.a.encode(frame):
            self.c.mux(pkt)

    def close(self) -> None:
        with self._lock:
            if self.closed:
                return
            self.closed = True
            try:
                if self.a is None and self._pending_audio:
                    # sessione senza video: solo audio
                    self._add_audio()
                    for pcm in self._pending_audio:
                        self._write_audio(pcm)
                if self.v is not None:
                    for pkt in self.v.encode(None):
                        self.c.mux(pkt)
                if self.a is not None:
                    for pkt in self.a.encode(None):
                        self.c.mux(pkt)
            finally:
                self.c.close()
