"""Sorgenti dal vivo: un orologio unico, il registratore e il motore.

`LiveFeed` riceve fotogrammi e audio da chiunque (WebRTC dal browser, dal telefono o
dall'estensione; cattura di una finestra; connettori delle piattaforme) e li passa al motore
con tempi dall'inizio della sessione. L'audio si riallinea all'orologio: se arriva in ritardo
o perde pacchetti si riempie di silenzio, se corre avanti si taglia.

`WebRTCHub` gestisce le connessioni WebRTC (aiortc): un'offerta per sessione, oppure due
(video e audio da sorgenti diverse, come nell'estensione) agganciate alla stessa sessione.
"""
from __future__ import annotations

import asyncio
import logging
import math
import threading
import time

import cv2
import numpy as np
from scipy.signal import resample_poly

from ..engine import Analyzer
from .recorder import Recorder

log = logging.getLogger("radar.live")
SR = 16000


def _resample(x: np.ndarray, rate: int, target: int) -> np.ndarray:
    if rate == target:
        return x.astype(np.float32)
    g = math.gcd(rate, target)
    return resample_poly(x, target // g, rate // g).astype(np.float32)


class LiveFeed:
    def __init__(self, analyzer: Analyzer, record: bool = True, max_side: int = 1280) -> None:
        self.an = analyzer
        self.max_side = max_side
        self.t0: float | None = None
        self.rec = Recorder(analyzer.session.path("original.mp4")) if record else None
        self._audio_samples = 0          # campioni a 16 kHz già dati al motore
        self._rec_rate = 48000
        self._lock = threading.Lock()
        self.closed = False
        self.frames = 0
        self.last_video = 0.0
        self.last_audio = 0.0
        # un solo thread per i fotogrammi: l'ordine resta quello di arrivo
        from concurrent.futures import ThreadPoolExecutor
        self.video_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="feed-video")

    def clock(self) -> float:
        now = time.monotonic()
        if self.t0 is None:
            self.t0 = now
        return now - self.t0

    def video(self, rgb: np.ndarray, t: float | None = None) -> None:
        if self.closed:
            return
        t = self.clock() if t is None else t
        h, w = rgb.shape[:2]
        if self.rec is not None:
            try:
                self.rec.video(t, rgb)
            except Exception:  # noqa: BLE001
                log.exception("registrazione video")
        small = rgb
        if max(h, w) > self.max_side:
            s = self.max_side / max(h, w)
            small = cv2.resize(rgb, (int(w * s) // 2 * 2, int(h * s) // 2 * 2), interpolation=cv2.INTER_AREA)
        self.an.push_video(t, small)
        self.frames += 1
        self.last_video = time.monotonic()

    def audio(self, pcm: np.ndarray, rate: int) -> None:
        """`pcm`: float32 mono a `rate` Hz."""
        if self.closed or len(pcm) == 0:
            return
        with self._lock:
            now = self.clock()
            if self.rec is not None:
                try:
                    self.rec.audio(_resample(pcm, rate, self._rec_rate))
                except Exception:  # noqa: BLE001
                    log.exception("registrazione audio")
            x = _resample(pcm, rate, SR)
            # dove dovrebbe cominciare questo pezzo sull'orologio della sessione
            expected = int(round((now - len(pcm) / rate) * SR))
            drift = expected - self._audio_samples
            if drift > int(0.25 * SR):
                self.an.push_audio(np.zeros(drift, np.float32))
                self._audio_samples += drift
            elif drift < -int(0.5 * SR):
                cut = min(len(x), -drift - int(0.25 * SR))
                x = x[cut:]
            if len(x):
                self.an.push_audio(x)
                self._audio_samples += len(x)
            self.last_audio = time.monotonic()

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        if self.rec is not None:
            try:
                self.rec.close()
            except Exception:  # noqa: BLE001
                log.exception("chiusura della registrazione")
        self.an.end()


class WebRTCHub:
    """Connessioni WebRTC in arrivo, sul ciclo asyncio del server."""

    def __init__(self) -> None:
        self.pcs: dict[str, list] = {}

    async def offer(self, sid: str, feed: LiveFeed, sdp: str, typ: str, kinds: set[str] | None = None) -> dict:
        from aiortc import RTCPeerConnection, RTCSessionDescription
        from aiortc.contrib.media import MediaBlackhole

        pc = RTCPeerConnection()
        self.pcs.setdefault(sid, []).append(pc)
        hole = MediaBlackhole()

        @pc.on("track")
        def on_track(track):
            if track.kind == "video" and (kinds is None or "video" in kinds):
                asyncio.ensure_future(self._video(track, feed))
            elif track.kind == "audio" and (kinds is None or "audio" in kinds):
                asyncio.ensure_future(self._audio(track, feed))
            else:
                hole.addTrack(track)

        @pc.on("connectionstatechange")
        async def on_state():
            log.info("webrtc %s: %s", sid, pc.connectionState)
            if pc.connectionState in ("failed", "closed"):
                await pc.close()

        await pc.setRemoteDescription(RTCSessionDescription(sdp=sdp, type=typ))
        answer = await pc.createAnswer()
        await pc.setLocalDescription(answer)
        return {"sdp": pc.localDescription.sdp, "type": pc.localDescription.type}

    async def _video(self, track, feed: LiveFeed) -> None:
        from aiortc.mediastreams import MediaStreamError
        loop = asyncio.get_running_loop()
        while not feed.closed:
            try:
                frame = await track.recv()
            except MediaStreamError:
                break
            # se il motore è indietro si salta: dal vivo conta l'ultimo fotogramma
            rgb = frame.to_ndarray(format="rgb24")
            await loop.run_in_executor(feed.video_pool, feed.video, rgb)

    async def _audio(self, track, feed: LiveFeed) -> None:
        from aiortc.mediastreams import MediaStreamError
        while not feed.closed:
            try:
                frame = await track.recv()
            except MediaStreamError:
                break
            arr = frame.to_ndarray()
            ch = len(frame.layout.channels)
            if frame.format.is_planar:
                pcm = arr.astype(np.float32).mean(axis=0)
            else:
                pcm = arr.reshape(-1, ch).astype(np.float32).mean(axis=1)
            if frame.format.name.startswith("s16"):
                pcm /= 32768.0
            elif frame.format.name.startswith("s32"):
                pcm /= 2147483648.0
            feed.audio(pcm, frame.sample_rate)

    async def close(self, sid: str) -> None:
        for pc in self.pcs.pop(sid, []):
            try:
                await pc.close()
            except Exception:  # noqa: BLE001
                pass
