"""Argus: il motore di una sessione.

Riceve fotogrammi (`push_video`) e audio a 16 kHz (`push_audio`) con lo stesso orologio (secondi
dall'inizio della sorgente), da un file, dalla webcam, dal telefono o da una finestra. Cinque
thread lavorano in parallelo:

    volto     MediaPipe su ogni fotogramma → registro dei volti, eventi per la vista
    audio     onda, VAD, voce (Praat), impronta del parlante a ogni tratto di parlato chiuso
    stt       Whisper sui tratti chiusi (e, dal vivo, sul tratto ancora aperto)
    fusione   chiude le affermazioni quando video e audio sono arrivati oltre la loro coda
    llm       linguaggio, contraddizioni, spiegazioni (se una strada è configurata)

Ogni cosa prodotta diventa un evento (`on_event`) e finisce nella sessione su disco.
"""
from __future__ import annotations

import base64
import itertools
import logging
import queue
import threading
import time
from collections import defaultdict, deque
from dataclasses import replace

import cv2
import numpy as np
import soundfile as sf

from .audio import prosody, stt
from .audio.speakers import SpeakerClusters, embed
from .audio.vad import StreamingVAD
from .config import settings
from .fusion.features import audio_features, text_features, video_features
from .fusion.scorer import Baseline, Scorer
from .session import Session
from .store import FaceLog
from .text import claims as claim_split
from .video import events as vev
from .video.face import BS, FaceAnalyzer
from .video.mesh import encode_pts

log = logging.getLogger("radar.engine")
SR = 16000

STAGES = [
    ("face", "Face detection"), ("landmarks", "Landmarks (478)"), ("gaze", "Gaze"), ("blink", "Blink"),
    ("expr", "Expressions (52 blendshapes)"), ("micro", "Micro-expressions"), ("head", "Head pose"),
    ("hands", "Hands"), ("pulse", "Pulse (rPPG)"), ("vad", "Voice activity (Silero)"),
    ("voice", "Pitch & voice quality (Praat)"), ("speakers", "Speakers (WavLM)"),
    ("stt", "Speech-to-text (Whisper)"), ("language", "Language"), ("fusion", "Fusion"), ("llm", "LLM"),
]


class _Stage:
    __slots__ = ("state", "n", "t_first", "lat", "detail", "queue")

    def __init__(self) -> None:
        self.state = "idle"
        self.n = 0
        self.t_first = 0.0
        self.lat = deque(maxlen=60)
        self.detail = ""
        self.queue = 0

    def tick(self, latency: float, detail: str | None = None) -> None:
        if self.n == 0:
            self.t_first = time.monotonic()
        self.n += 1
        self.lat.append(latency)
        self.state = "running"
        if detail is not None:
            self.detail = detail

    def json(self) -> dict:
        el = max(1e-6, time.monotonic() - self.t_first) if self.n else 0
        return {"state": self.state, "count": self.n,
                "rate": round(self.n / el, 1) if self.n and el else 0.0,
                "latency_ms": round(float(np.mean(self.lat)) * 1000, 1) if self.lat else None,
                "detail": self.detail, "queue": self.queue}


class Analyzer:
    def __init__(self, session: Session, live: bool = False, on_event=None, llm=None) -> None:
        self.session = session
        self.live = live
        self.st = replace(settings())
        self.on_event = on_event
        self.llm = llm
        self.scorer = Scorer(thresholds=(self.st.attention_threshold, self.st.lie_threshold))
        self.baseline = Baseline()
        self.log = FaceLog()
        self.face: FaceAnalyzer | None = None
        self.vad = StreamingVAD()
        self.clusters = SpeakerClusters()

        self._audio: list[np.ndarray] = []
        self._audio_n = 0
        self._audio_cat: np.ndarray | None = None
        self._audio_lock = threading.Lock()
        self.wave = bytearray()
        self._wave_rest = np.zeros(0, np.float32)
        self.pro_t: list[np.ndarray] = []
        self.pro_f0: list[np.ndarray] = []
        self.pro_db: list[np.ndarray] = []
        self._pro_cache = None

        self.segments: list[dict] = []
        self.words: list[dict] = []
        self.claims: list[dict] = []
        self.micro: list[dict] = []
        self.blinks: list[dict] = []
        self.heads: list[dict] = []
        self.pcurve: list[tuple[float, float]] = []
        self.language: str | None = self.st.language
        self.subject_override: int | None = None
        self._subject_cache = (-1.0, -1)
        self.spk_votes: dict[int, list[float]] = defaultdict(lambda: [0.0, 0.0])
        self._gbase: dict | None = None
        self._mscale: dict | None = None
        self._base_end: float | None = None
        self._last_live = 0.0
        self._last_partial = 0.0
        self._partial_pending = False
        self._micro_last = 0.0
        self._thumb_last = -1.0
        self._last_verdict: dict | None = None

        self.video_t = 0.0
        self.audio_t = 0.0
        self.has_video = True
        self.has_audio = True
        self.ended = False
        self._stt_done = False
        self._final_pass = False
        # profilo della persona: linea di base pregressa e pesi personali (radar/profiles.py)
        self.profile_id: str | None = None
        self._identity_saved: dict | None = None
        self.done = threading.Event()
        self.stages = {k: _Stage() for k, _ in STAGES}
        self.started = time.time()
        self.lock = threading.RLock()

        self.q_video: queue.Queue = queue.Queue(maxsize=8 if live else 64)
        self.q_audio: queue.Queue = queue.Queue()
        self.q_stt: queue.PriorityQueue = queue.PriorityQueue()
        self.q_llm: queue.Queue = queue.Queue()
        self._seq = itertools.count()
        self._wake = threading.Event()
        self._threads: list[threading.Thread] = []
        self.dropped = 0

    # --- ciclo di vita -----------------------------------------------------

    def start(self, video: bool = True, audio: bool = True) -> "Analyzer":
        self.has_video, self.has_audio = video, audio
        if video:
            self.face = FaceAnalyzer(self.st.max_faces, self.st.hands, self.st.rppg)
        targets = [("video", self._video_loop), ("audio", self._audio_loop), ("stt", self._stt_loop),
                   ("fusion", self._fusion_loop), ("llm", self._llm_loop), ("status", self._status_loop)]
        for name, fn in targets:
            th = threading.Thread(target=fn, name=f"argus-{name}-{self.session.id[-6:]}", daemon=True)
            th.start()
            self._threads.append(th)
        self.session.set(status="running")
        self.emit({"type": "started", "live": self.live, "stages": [{"id": k, "label": l} for k, l in STAGES]})
        return self

    def push_video(self, t: float, rgb: np.ndarray) -> None:
        if self.live:
            try:
                self.q_video.put_nowait((t, rgb))
            except queue.Full:
                # dal vivo si salta un fotogramma piuttosto che accumulare ritardo
                self.dropped += 1
        else:
            self.q_video.put((t, rgb))

    def push_audio(self, pcm: np.ndarray) -> None:
        self.q_audio.put(pcm.astype(np.float32))

    def end(self) -> None:
        """La sorgente è finita: si svuotano le code, si chiudono le ultime frasi, si salva."""
        self.q_video.put(None)
        self.q_audio.put(None)

    def stop(self) -> None:
        self.end()

    def wait(self, timeout: float | None = None) -> bool:
        return self.done.wait(timeout)

    def emit(self, evt: dict) -> None:
        if self.on_event is not None:
            try:
                self.on_event(evt)
            except Exception:  # noqa: BLE001 - un ascoltatore guasto non ferma il motore
                log.exception("ascoltatore degli eventi")

    # --- soggetto ----------------------------------------------------------

    def subject(self) -> int:
        if self.subject_override is not None:
            return self.subject_override
        now = time.monotonic()
        if now - self._subject_cache[0] < 1.0:
            return self._subject_cache[1]
        secs = self.log.persons_seconds()
        pid = max(secs, key=secs.get) if secs else -1
        self._subject_cache = (now, pid)
        return pid

    def set_subject(self, pid: int | None) -> None:
        self.subject_override = pid
        self._subject_cache = (-1.0, -1)
        self._gbase = self._mscale = None

    # --- audio comune ------------------------------------------------------

    def audio_between(self, a: float, b: float) -> np.ndarray:
        with self._audio_lock:
            if self._audio_cat is None or len(self._audio_cat) != self._audio_n:
                self._audio_cat = np.concatenate(self._audio) if self._audio else np.zeros(0, np.float32)
                self._audio = [self._audio_cat] if self._audio_n else []
            arr = self._audio_cat
        n = len(arr)
        i0 = n if a == float("inf") else max(0, min(n, int(a * SR)))
        i1 = n if b == float("inf") else max(0, min(n, int(b * SR)))
        return arr[i0:i1]

    def prosody_between(self, a: float, b: float) -> tuple[np.ndarray, np.ndarray]:
        with self.lock:
            if self._pro_cache is None or self._pro_cache[0] != len(self.pro_t):
                if self.pro_t:
                    t = np.concatenate(self.pro_t)
                    order = np.argsort(t, kind="stable")
                    self._pro_cache = (len(self.pro_t), t[order], np.concatenate(self.pro_f0)[order],
                                       np.concatenate(self.pro_db)[order])
                else:
                    self._pro_cache = (0, np.zeros(0), np.zeros(0), np.zeros(0))
            _, t, f0, db = self._pro_cache
        m = (t >= a) & (t <= b)
        return f0[m], db[m]

    def speaking_mask(self, t: np.ndarray) -> np.ndarray:
        m = np.zeros(len(t), bool)
        for s in self.segments:
            m |= (t >= s["start"]) & (t <= s["end"])
        if self.vad.speaking and self.vad.open_start is not None:
            m |= t >= self.vad.open_start
        return m

    # --- thread: volto -----------------------------------------------------

    def _video_loop(self) -> None:
        last_t = None
        while True:
            item = self.q_video.get()
            if item is None:
                break
            if self.face is None:
                continue
            t, rgb = item
            t0 = time.perf_counter()
            dt = (t - last_t) if last_t is not None else 1 / 30
            last_t = t
            faces = self.face.process(rgb, t, dt)
            for drop, keep in self.face.take_merges():
                self.log.merge_person(drop, keep)
                if self.subject_override == drop:
                    self.subject_override = keep
                self._subject_cache = (-1.0, -1)
            subj = self.subject()
            target = [f for f in faces if f.person == subj] or (
                [max(faces, key=lambda f: f.bbox[2] - f.bbox[0])] if faces and subj < 0 else [])
            for f in target:
                self.face.skin(rgb, f)
            self.log.add(t, faces)
            self.video_t = t
            lat = time.perf_counter() - t0
            for k in ("face", "landmarks", "gaze", "blink", "expr", "head"):
                self.stages[k].tick(lat)
            self.stages["face"].detail = f"{len(faces)} face(s), {len(self.face.persons)} person(s)"
            if self.st.hands:
                self.stages["hands"].tick(lat)
            self.stages["face"].queue = self.q_video.qsize()
            sf_ = next((f for f in faces if f.person == subj), None)
            self.emit({
                "type": "frame", "t": round(t, 3), "subj": subj,
                "faces": [[int(f.person), *[round(float(x), 4) for x in f.bbox]] for f in faces],
                "pts": encode_pts(sf_.lm) if sf_ is not None else None,
                "hand": bool(sf_.hand) if sf_ is not None else False,
            })
            if t - self._micro_last >= 0.5:
                self._micro_last = t
                self._live_face_events(t)
            if self.live and t - self._thumb_last >= 0.2:
                # miniatura per le GUI che non hanno il flusso (finestre, telefono, estensione)
                self._thumb_last = t
                h, w = rgb.shape[:2]
                sc = min(1.0, 640 / max(w, 1))
                small = cv2.resize(rgb, (int(w * sc), int(h * sc))) if sc < 1 else rgb
                ok, buf = cv2.imencode(".jpg", cv2.cvtColor(small, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 70])
                if ok:
                    self.emit({"type": "thumb", "t": round(t, 3), "jpg": base64.b64encode(buf.tobytes()).decode("ascii")})
            self._wake.set()
        self.video_t = float("inf")
        self._wake.set()

    def _live_face_events(self, t: float) -> None:
        """Micro-espressioni, ammiccamenti e movimenti della testa degli ultimi secondi, per la vista."""
        subj = self.subject()
        if subj < 0:
            return
        S = self.log.series(subj, t - 3.5, t)
        if len(S["t"]) < 10:
            return
        t0 = time.perf_counter()
        horizon = t - 0.6
        mic = vev.detect_micro(S["t"], S["bs"], self.speaking_mask(S["t"]), self._mscale)
        last = self.micro[-1]["apex"] if self.micro else -1.0
        for m in mic:
            if last < m["apex"] <= horizon:
                self.micro.append(m)
                self.emit({"type": "micro", **m})
        self.stages["micro"].tick(time.perf_counter() - t0, f"{len(self.micro)} found")
        bl = vev.detect_blinks(S["t"], S["bs"])
        lastb = self.blinks[-1]["start"] if self.blinks else -1.0
        for b in bl:
            if lastb < b["start"] and b["end"] <= horizon:
                self.blinks.append(b)
                self.emit({"type": "blink", **b})
        self.stages["blink"].detail = f"{len(self.blinks)} blinks"
        hd = vev.detect_head(S["t"], S["pose"])
        lasth = self.heads[-1]["start"] if self.heads else -1.0
        for h in hd:
            if lasth < h["start"] and h["end"] <= horizon:
                self.heads.append(h)

    # --- thread: audio -----------------------------------------------------

    def _audio_loop(self) -> None:
        while True:
            pcm = self.q_audio.get()
            if pcm is None:
                break
            t0 = time.perf_counter()
            with self._audio_lock:
                self._audio.append(pcm)
                self._audio_n += len(pcm)
            # onda: un valore ogni 20 ms
            buf = np.concatenate([self._wave_rest, pcm])
            n = int(prosody.WAVE_STEP * SR)
            k = len(buf) // n
            if k:
                start_i = len(self.wave)
                env = prosody.envelope(buf[:k * n])
                self.wave.extend(env.tobytes())
                self._wave_rest = buf[k * n:]
                self.emit({"type": "wave", "i0": start_i, "v": env.tolist()})
            else:
                self._wave_rest = buf
            closed = self.vad.feed(pcm)
            self.stages["vad"].tick(time.perf_counter() - t0, "speaking" if self.vad.speaking else "silence")
            self.audio_t = self._audio_n / SR
            for s, e in closed:
                self._segment_closed(s, e)
            if self.live and self.vad.speaking and stt.available():
                op = self.vad.open_start or 0.0
                if (self.audio_t - self._last_partial >= self.st.live_partial_every
                        and self.audio_t - op >= 1.0 and not self._partial_pending):
                    self._last_partial = self.audio_t
                    self._partial_pending = True
                    self.q_stt.put((1, next(self._seq), {"kind": "partial", "start": op, "end": self.audio_t}))
            self._wake.set()
        for s, e in self.vad.flush():
            self._segment_closed(s, e)
        self.audio_t = float("inf")
        self.q_stt.put((9, next(self._seq), None))
        self._wake.set()

    def _segment_closed(self, s: float, e: float) -> None:
        t0 = time.perf_counter()
        audio = self.audio_between(s, e)
        tr = prosody.track(audio, s)
        q = prosody.quality(audio)
        with self.lock:
            self.pro_t.append(tr["t"])
            self.pro_f0.append(tr["f0"])
            self.pro_db.append(tr["db"])
        self.stages["voice"].tick(time.perf_counter() - t0, f"{len(self.segments) + 1} segments")
        t1 = time.perf_counter()
        emb = embed(audio)
        prev = self.segments[-1]["spk"] if self.segments else 0
        spk = self.clusters.assign(emb, fallback=prev)
        self.stages["speakers"].tick(time.perf_counter() - t1, f"{len(self.clusters.centroids)} speaker(s)")
        seg = {"id": len(self.segments), "start": round(s, 3), "end": round(e, 3), "spk": spk,
               "quality": q, "text": "", "lang": None, "voted": False}
        with self.lock:
            self.segments.append(seg)
        self.emit({"type": "segment", **{k: v for k, v in seg.items() if k not in ("quality", "voted")}})
        self.q_stt.put((0, next(self._seq), {"kind": "final", "seg": seg}))
        self.stages["stt"].queue = self.q_stt.qsize()

    # --- thread: trascrizione ----------------------------------------------

    def _stt_loop(self) -> None:
        if not stt.available():
            self.stages["stt"].state = "missing"
            self.stages["stt"].detail = "Whisper model not found"
        while True:
            _, _, job = self.q_stt.get()
            if job is None:
                break
            if not stt.available():
                continue
            t0 = time.perf_counter()
            if job["kind"] == "partial":
                self._partial_pending = False
                if not self.vad.speaking or self.q_stt.qsize() > 0:
                    continue
                res = stt.transcribe(self.audio_between(job["start"], job["end"]), job["start"],
                                     self.language, words=False, partial=True)
                self.emit({"type": "partial", "start": job["start"], "text": res["text"]})
                continue
            seg = job["seg"]
            audio = self.audio_between(seg["start"], seg["end"])
            res = stt.transcribe(audio, seg["start"], self.language)
            self.stages["stt"].tick(time.perf_counter() - t0, f"{stt.settings().whisper_model}")
            self.stages["stt"].queue = self.q_stt.qsize()
            if res.get("language") and not self.st.language:
                self.language = res["language"]
            seg["text"], seg["lang"] = res["text"], res.get("language")
            ws = [{**w, "spk": seg["spk"], "seg": seg["id"]} for w in res["words"]]
            with self.lock:
                self.words.extend(ws)
                self.words.sort(key=lambda w: w["s"])
            if ws:
                self.emit({"type": "words", "seg": seg["id"], "words": ws})
            self._make_claims(seg, ws)
            self._wake.set()
        self._stt_done = True
        self._wake.set()

    def _make_claims(self, seg: dict, ws: list[dict]) -> None:
        prev_seg = next((s for s in reversed(self.segments[:seg["id"]]) if s.get("text")), None)
        for k, group in enumerate(claim_split.split(ws)):
            text = claim_split.text_of(group)
            if not text:
                continue
            latency = None
            if k == 0 and prev_seg is not None and prev_seg["spk"] != seg["spk"]:
                gap = group[0]["s"] - prev_seg["end"]
                if 0 <= gap < 6.0:
                    latency = round(gap + self.vad.pad, 3)
            c = {"id": len(self.claims), "seg": seg["id"], "spk": seg["spk"], "start": group[0]["s"],
                 "end": group[-1]["e"], "text": text, "words": group, "latency": latency,
                 "status": "pending", "role": None, "verdict": None}
            with self.lock:
                self.claims.append(c)
            self.emit({"type": "claim", "id": c["id"], "start": c["start"], "end": c["end"], "text": text,
                       "spk": c["spk"], "status": "pending"})

    # --- thread: fusione ---------------------------------------------------

    def _fusion_loop(self) -> None:
        while True:
            self._wake.wait(0.15)
            self._wake.clear()
            vt = self.video_t if self.has_video else float("inf")
            # dal vivo il video può fermarsi (finestra immobile, bot solo audio): non si aspetta oltre 4 s
            if self.live and self.audio_t != float("inf") and self.audio_t - vt > 4.0:
                vt = self.audio_t
            T = min(vt, self.audio_t if self.has_audio else float("inf"))
            finished = self._stt_done
            pending = [c for c in self.claims if c["status"] == "pending"]
            for c in pending:
                if finished or c["end"] + self.st.tail_seconds <= T:
                    try:
                        self.finalize_claim(c)
                    except Exception:  # noqa: BLE001
                        log.exception("affermazione %s", c["id"])
                        c["status"] = "error"
            if self.live:
                self._live_running()
            if finished and not any(c["status"] == "pending" for c in self.claims):
                break
        self._finish()

    def _baseline_window(self) -> tuple[float, float]:
        if self._base_end is None:
            first = next((c["start"] for c in self.claims if c.get("role") == "subject"), None)
            if first is None:
                return 0.0, self.st.baseline_seconds
            self._base_end = first + self.st.baseline_seconds
        return 0.0, self._base_end

    def _refresh_person_baseline(self, subj: int) -> None:
        """Direzione abituale dello sguardo e dispersione delle espressioni, dal periodo di base."""
        a, b = self._baseline_window()
        b_eff = min(b, max(self.log.last_t(), 1.0))
        frozen = self.log.last_t() > b
        if self._gbase is not None and self._gbase.get("_frozen"):
            return
        S = self.log.series(subj, a, b_eff)
        if len(S["t"]) < 30:
            return
        g = vev.gaze_base(S["gaze"], S["pose"])
        g["_frozen"] = frozen
        self._gbase = g
        self._mscale = vev.micro_scale(S["t"], S["bs"])

    def _vote_speaker(self, seg: dict, subj: int) -> None:
        """Il soggetto parla in questo tratto? Labbra che si muovono mentre c'è voce."""
        if seg.get("voted") or subj < 0:
            return
        seg["voted"] = True
        S = self.log.series(subj, seg["start"], seg["end"])
        total = self.log.frames_between(seg["start"], seg["end"])
        if total == 0 or len(S["t"]) / total < 0.5:
            return
        mouth = S["bs"][:, BS["jawOpen"]] + S["bs"][:, BS["mouthLowerDownLeft"]] + S["bs"][:, BS["mouthLowerDownRight"]]
        act = float(np.std(mouth))
        # [somma dell'attività delle labbra, numero di tratti misurati] per voce
        v = self.spk_votes[seg["spk"]]
        dur = seg["end"] - seg["start"]
        v[0] += act * dur
        v[1] += dur

    def is_subject_speaker(self, spk: int) -> bool:
        """La voce del soggetto è quella che muove di più le labbra del soggetto.

        Per ogni voce: movimento medio delle labbra del soggetto mentre quella voce parla (solo dove
        il volto del soggetto si vede). Una voce senza misure, quando altre voci ne hanno, è di un
        altro: una voce fuori campo mentre il soggetto non è inquadrato (conduttori, intervistatori)."""
        if len(self.clusters.centroids) <= 1:
            return True
        means = {k: v[0] / v[1] for k, v in self.spk_votes.items() if v[1] > 0.5}
        if not means:
            # nessuna misura (niente video): il soggetto è la voce che parla di più
            talk: dict[int, float] = defaultdict(float)
            for s in self.segments:
                talk[s["spk"]] += s["end"] - s["start"]
            return max(talk, key=talk.get) == spk if talk else True
        best = max(means.values())
        m = means.get(spk)
        return m is not None and best > 0 and m >= 0.6 * best

    def window_features(self, a: float, b: float, words: list[dict], text: str,
                        latency: float | None, tail: float, quality: dict | None = None) -> tuple[dict, dict, list]:
        subj = self.subject()
        feat, det, mic = {}, {}, []
        if self.has_video and subj >= 0:
            if self._gbase is None or not self._gbase.get("_frozen"):
                self._refresh_person_baseline(subj)
            S = self.log.series(subj, a - 1.5, b + tail + 0.6)
            hr = self.log.series(subj, max(0.0, b - 8.0), b + 2.0) if self.st.rppg else None
            vf, vd, mic = video_features(S, a, b, tail, self.log.frames_between(a, b),
                                         self.speaking_mask(S["t"]), self._mscale or {},
                                         self._gbase or {}, words, self.language, hr)
            feat.update(vf)
            det.update(vd)
        f0, db = self.prosody_between(a, b)
        ref = self.f0_reference()
        if quality is None:
            quality = prosody.quality(self.audio_between(a, b))
        af, ad = audio_features(f0, db, ref, quality, words, a, b, latency)
        feat.update(af)
        det.update(ad)
        tf, td = text_features(text, self.language)
        feat.update(tf)
        det.update(td)
        return feat, det, mic

    def f0_reference(self) -> float:
        """Altezza abituale del soggetto: mediana delle frasi del periodo di base (o di tutte finora)."""
        vals = self.baseline.values.get("_f0") or []
        if vals:
            return float(np.median(vals))
        f0, _ = self.prosody_between(0, float("inf"))
        v = f0[f0 > 0]
        return float(np.median(v)) if len(v) else 0.0

    def finalize_claim(self, c: dict) -> None:
        t0 = time.perf_counter()
        subj = self.subject()
        seg = self.segments[c["seg"]] if c["seg"] < len(self.segments) else None
        if seg is not None and self.has_video:
            self._vote_speaker(seg, subj)
        if not self.is_subject_speaker(c["spk"]):
            c["role"], c["status"], c["verdict"] = "other", "locked", None
            self.emit({"type": "verdict", "claim": self.claim_public(c)})
            return
        c["role"] = "subject"
        a, b = c["start"], c["end"]
        feat, det, mic = self.window_features(a, b, c["words"], c["text"], c.get("latency"), self.st.tail_seconds)
        f0, _ = self.prosody_between(a, b)
        voiced = f0[f0 > 0]
        ba, bb = self._baseline_window()
        in_base = self.st.baseline_mode == "session" or a < bb
        if in_base:
            self.baseline.add(feat)
            if len(voiced):
                self.baseline.values["_f0"].append(float(np.median(voiced)))
        # la frase dentro la base si confronta comunque con quella base
        res = self.scorer.score(feat, det, self.baseline, prev=self._last_verdict, llm=c.get("llm"))
        if c.get("llm"):
            feat_llm = dict(feat)
            for k in ("llm_language", "contradiction"):
                if c["llm"].get(k) is not None:
                    feat_llm[k] = c["llm"][k]
            det_llm = {**det, **{k + "_why": c["llm"].get(k + "_why", "") for k in ("llm_language", "contradiction")}}
            res = self.scorer.score(feat_llm, det_llm, self.baseline, prev=self._last_verdict, llm=c["llm"])
        progress = []
        tau = a + 1.0
        while tau < b:
            ws = [w for w in c["words"] if w["e"] <= tau]
            pf, pd, _ = self.window_features(a, tau, ws, claim_split.text_of(ws), c.get("latency"), 0.0, quality={})
            pr = self.scorer.score(pf, pd, self.baseline)
            progress.append([round(tau, 2), pr["p"]])
            tau += 0.5
        c.update({
            "status": "locked", "features": {k: round(float(v), 5) for k, v in feat.items()},
            "details": _jsonable(det), "verdict": {k: res[k] for k in ("p", "S", "label", "profile")},
            "rows": res["rows"], "zones": res["zones"], "contribs": res["contribs"],
            "explanation": res["explanation"], "progress": progress, "micro": mic, "in_baseline": in_base,
        })
        self._last_verdict = res
        with self.lock:
            for tp in progress:
                self.pcurve.append((tp[0], tp[1]))
            self.pcurve.append((round(b, 2), res["p"]))
            self.pcurve.sort()
        self.stages["fusion"].tick(time.perf_counter() - t0, f"{sum(1 for x in self.claims if x['status'] == 'locked')} claims")
        self.stages["language"].tick(0.0)
        self.emit({"type": "verdict", "claim": self.claim_public(c)})
        # dai file l'LLM lavora solo sul passaggio finale (le frasi si ricalcolano a fine file)
        if self.llm is not None and (self.live or self._final_pass) and not c.get("llm_sent"):
            c["llm_sent"] = True
            self.q_llm.put(c["id"])

    def _live_running(self) -> None:
        """Dal vivo, mentre il soggetto parla: indice parziale del tratto aperto."""
        if not self.vad.speaking or self.vad.open_start is None:
            return
        now = min(self.video_t if self.has_video else self.audio_t, self.audio_t)
        if now - self._last_live < 0.4:
            return
        self._last_live = now
        a = self.vad.open_start
        if now - a < 0.8:
            return
        try:
            feat, det, _ = self.window_features(a, now, [], "", None, 0.0, quality={})
            res = self.scorer.score(feat, det, self.baseline, prev=self._last_verdict)
        except Exception:  # noqa: BLE001
            log.exception("indice dal vivo")
            return
        with self.lock:
            self.pcurve.append((round(now, 2), res["p"]))
        self.emit({"type": "live", "t": round(now, 2), "start": a, "p": res["p"], "rows": res["rows"],
                   "zones": res["zones"], "label": res["label"]})

    # --- thread: LLM -------------------------------------------------------

    def _llm_loop(self) -> None:
        while True:
            cid = self.q_llm.get()
            if cid is None:
                break
            if self.llm is None:
                continue
            c = self.claims[cid]
            t0 = time.perf_counter()
            try:
                upd = self.llm.analyze_claim(self, c)
            except Exception as e:  # noqa: BLE001 - un fornitore giù non ferma l'analisi
                self.stages["llm"].detail = f"error: {str(e)[:80]}"
                self.stages["llm"].state = "error"
                continue
            if not upd:
                continue
            c["llm"] = {**(c.get("llm") or {}), **upd}
            if upd.get("llm_language") is not None or upd.get("contradiction") is not None:
                feat = dict(c.get("features") or {})
                det = dict(c.get("details") or {})
                for k in ("llm_language", "contradiction"):
                    if c["llm"].get(k) is not None:
                        feat[k] = c["llm"][k]
                        det[k + "_why"] = c["llm"].get(k + "_why", "")
                res = self.scorer.score(feat, det, self.baseline, llm=c["llm"])
                c["verdict"] = {k: res[k] for k in ("p", "S", "label", "profile")}
                c.update({"rows": res["rows"], "zones": res["zones"], "contribs": res["contribs"],
                          "explanation": res["explanation"]})
            if upd.get("explanation_llm"):
                c["explanation_llm"] = upd["explanation_llm"]
            self.stages["llm"].tick(time.perf_counter() - t0, upd.get("_route", ""))
            self.emit({"type": "claim_update", "claim": self.claim_public(c)})

    # --- thread: stato -----------------------------------------------------

    def _status_loop(self) -> None:
        while not self.done.is_set():
            self.emit({"type": "status", "processes": self.status(),
                       "video_t": None if self.video_t == float("inf") else round(self.video_t, 2),
                       "audio_t": None if self.audio_t == float("inf") else round(self.audio_t, 2),
                       "dropped": self.dropped, "subject": self.subject(),
                       "persons": {str(k): round(v, 1) for k, v in self.log.persons_seconds().items()},
                       "baseline": self.baseline_state()})
            self.done.wait(1.0)

    def status(self) -> list[dict]:
        out = []
        for k, label in STAGES:
            st = self.stages[k]
            d = st.json()
            if k in ("face", "landmarks", "gaze", "blink", "expr", "micro", "head", "hands", "pulse") and not self.has_video:
                d["state"] = "off"
            if k == "pulse":
                d["state"] = "running" if self.st.rppg and self.has_video and self.stages["face"].n else "off"
            if k == "hands" and not self.st.hands:
                d["state"] = "off"
            if k == "llm" and self.llm is None:
                d["state"] = "off"
            out.append({"id": k, "label": label, **d})
        return out

    def baseline_state(self) -> dict:
        n = sum(1 for c in self.claims if c.get("in_baseline"))
        _, b = self._baseline_window() if self._base_end is not None else (0, None)
        return {"claims": n, "until": b, "mode": self.st.baseline_mode,
                "ready": n >= self.scorer.cal["min_baseline"]}

    # --- fine e salvataggio ------------------------------------------------

    def _finish(self) -> None:
        # Secondo passaggio a sorgente finita: i parlanti e la linea di base ora sono noti, e le
        # prime frasi (decise quando c'era una voce sola) prendono il ruolo giusto. Dal vivo si
        # rifanno solo le frasi il cui ruolo è cambiato, per non stravolgere ciò che si è visto.
        self._final_pass = True
        if not self.live or self.st.baseline_mode == "session":
            self.rescore_all()
        else:
            for c in self.claims:
                want = "subject" if self.is_subject_speaker(c["spk"]) else "other"
                if c.get("role") != want:
                    self.finalize_claim(c)
        self.q_llm.put(None)
        for th in self._threads:
            if th.name.startswith("argus-llm") and th.is_alive():
                th.join(timeout=600)
        try:
            self.save()
        except Exception:  # noqa: BLE001
            log.exception("salvataggio della sessione")
        try:
            self._profile_after()
        except Exception:  # noqa: BLE001
            log.exception("profilo della persona")
        for s in self.stages.values():
            if s.state == "running":
                s.state = "done"
        self.session.set(status="done", duration=round(self.duration(), 3), subject=self.subject(),
                         language=self.language)
        if self.face is not None:
            try:
                self.face.close()
            except Exception:  # noqa: BLE001 - a fine processo MediaPipe può essere già chiuso
                pass
        self.emit({"type": "done", "duration": self.duration()})
        self.done.set()

    def use_profile(self, profile_id: str | None) -> None:
        """Parte dalla linea di base e dai pesi personali di un profilo (se c'è)."""
        self.profile_id = profile_id
        self.baseline = Baseline()
        self.scorer.signal_mult = {}
        if not profile_id:
            return
        from . import profiles
        p = profiles.load(profile_id)
        if p is None:
            self.profile_id = None
            return
        profiles.seed_baseline(p, self.baseline, exclude_session=self.session.id)
        if p.get("weights", {}).get("active"):
            self.scorer.signal_mult = dict(p["weights"].get("mult") or {})

    def _profile_after(self) -> None:
        """A sessione chiusa: si aggiorna il profilo scelto, oppure se ne suggerisce uno somigliante."""
        from . import profiles
        if self.profile_id:
            p = profiles.load(self.profile_id)
            if p is not None:
                if self.session.id not in p["sessions"]:
                    p["sessions"].append(self.session.id)
                    profiles.save(p)
                profiles.recompute(self.profile_id)
                self.session.set(profile=self.profile_id)
            return
        sug = profiles.match(self.identity())
        if sug:
            self.session.set(profile_suggestion=sug)
            self.emit({"type": "profile_suggestion", **sug})

    def rescore_all(self) -> None:
        """Ricalcola tutte le frasi: cambio di soggetto, base su tutta la sessione, fine del file."""
        self.use_profile(self.profile_id)
        self._gbase = self._mscale = None
        self._base_end = None
        self._last_verdict = None
        for s in self.segments:
            s["voted"] = False
        self.spk_votes.clear()
        with self.lock:
            self.pcurve = []
        for c in self.claims:
            c["status"] = "pending"
        # i voti dei parlanti si rifanno tutti prima di decidere i ruoli
        if self.has_video:
            subj = self.subject()
            for seg in self.segments:
                self._vote_speaker(seg, subj)
        if self.st.baseline_mode == "session":
            # la base è fatta di tutte le frasi del soggetto
            for c in self.claims:
                if self.is_subject_speaker(c["spk"]):
                    feat, _, _ = self.window_features(c["start"], c["end"], c["words"], c["text"],
                                                      c.get("latency"), self.st.tail_seconds)
                    self.baseline.add(feat)
            self.baseline.frozen = True
        for c in self.claims:
            self.finalize_claim(c)

    def duration(self) -> float:
        vt = self.log.last_t() if len(self.log) else 0.0
        return max(vt, self._audio_n / SR)

    def save(self, frames: bool = True) -> None:
        s = self.session
        if frames and len(self.log):
            self.log.save(s.path("frames.npz"))
        if self._audio_n:
            sf.write(s.path("audio.wav"), self.audio_between(0, float("inf")), SR, subtype="PCM_16")
        f0, db = self.prosody_between(0, float("inf"))
        if self._pro_cache is not None:
            np.savez_compressed(s.path("prosody.npz"), t=self._pro_cache[1], f0=self._pro_cache[2],
                                db=self._pro_cache[3])
        np.save(s.path("wave.npy"), np.frombuffer(bytes(self.wave), np.uint8))
        s.write_json("transcript.json", {
            "language": self.language,
            "segments": [{k: v for k, v in seg.items() if k != "voted"} for seg in self.segments],
            "words": self.words,
            "speakers": {str(k): {"subject": self.is_subject_speaker(k), "votes": v}
                         for k, v in list(self.spk_votes.items())},
            "n_speakers": len(self.clusters.centroids),
        })
        s.write_json("evidence.json", self.evidence())

    def identity(self) -> dict:
        """Impronte del soggetto (volto SFace, voce WavLM): servono ai profili delle persone."""
        out: dict = {"face": None, "voice": None}
        subj = self.subject()
        if self.face is not None and 0 <= subj < len(self.face.persons):
            e = self.face.persons[subj].emb
            if e is not None:
                out["face"] = [round(float(x), 5) for x in e]
        voices = [np.asarray(c) for k, c in enumerate(self.clusters.centroids)
                  if np.asarray(c).size > 1 and self.is_subject_speaker(k)]
        if voices:
            v = np.mean(voices, axis=0)
            v = v / (np.linalg.norm(v) + 1e-9)
            out["voice"] = [round(float(x), 5) for x in v]
        return out

    def evidence(self) -> dict:
        ident = self.identity()
        if ident["face"] is None and ident["voice"] is None and self._identity_saved:
            ident = self._identity_saved
        return {
            "identity": ident, "profile": self.profile_id,
            "claims": [self.claim_full(c) for c in self.claims],
            "micro": self.micro, "blinks": self.blinks, "heads": self.heads,
            "pcurve": self.pcurve, "baseline": self.baseline.to_json(),
            "subject": self.subject(), "persons": {str(k): v for k, v in self.log.persons_seconds().items()},
            "thresholds": {"attention": self.st.attention_threshold, "lie": self.st.lie_threshold},
        }

    def claim_public(self, c: dict) -> dict:
        keys = ("id", "seg", "spk", "start", "end", "text", "status", "role", "verdict", "rows", "zones",
                "explanation", "explanation_llm", "explanation_detail", "progress", "latency", "in_baseline",
                "llm", "micro", "external_check", "note", "judgement", "human")
        return {k: c.get(k) for k in keys if k in c}

    def claim_full(self, c: dict) -> dict:
        d = self.claim_public(c)
        for k in ("features", "details", "contribs", "words"):
            if k in c:
                d[k] = c[k]
        return d


def _jsonable(d: dict) -> dict:
    out = {}
    for k, v in d.items():
        if isinstance(v, (np.floating, np.integer)):
            out[k] = v.item()
        elif isinstance(v, np.ndarray):
            out[k] = v.tolist()
        elif isinstance(v, dict):
            out[k] = _jsonable(v)
        elif isinstance(v, list):
            out[k] = [_jsonable(x) if isinstance(x, dict) else x for x in v]
        else:
            out[k] = v
    return out
