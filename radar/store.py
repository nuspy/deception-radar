"""Registro dei volti di una sessione, fotogramma per fotogramma.

Si tengono tutti i volti (non solo il soggetto): se il soggetto cambia — un clic sulla GUI,
o la scelta automatica che si corregge — i segnali si ricalcolano senza ripassare il video.
Le righe di un volto ancora senza persona (servono cinque fotogrammi frontali per la firma)
ricevono la persona appena la si conosce.
"""
from __future__ import annotations

import bisect
import threading
from collections import defaultdict
from pathlib import Path

import numpy as np

from .video.face import FaceObs

_NAN3 = np.full(3, np.nan, np.float32)


class FaceLog:
    def __init__(self) -> None:
        self.frame_t: list[float] = []
        self.r_frame: list[int] = []
        self.r_t: list[float] = []
        self.r_person: list[int] = []
        self.r_track: list[int] = []
        self.r_bbox: list[np.ndarray] = []
        self.r_lm: list[np.ndarray] = []
        self.r_bs: list[np.ndarray] = []
        self.r_pose: list[np.ndarray] = []
        self.r_gaze: list[np.ndarray] = []
        self.r_hand: list[bool] = []
        self.r_rgb: list[np.ndarray] = []
        self.by_person: dict[int, list[int]] = defaultdict(list)
        self.by_track: dict[int, list[int]] = defaultdict(list)
        self.track_person: dict[int, int] = {}
        self.lock = threading.RLock()

    def __len__(self) -> int:
        return len(self.frame_t)

    def add(self, t: float, faces: list[FaceObs]) -> None:
        with self.lock:
            fi = len(self.frame_t)
            self.frame_t.append(t)
            for f in faces:
                ri = len(self.r_t)
                self.r_frame.append(fi)
                self.r_t.append(t)
                self.r_track.append(f.track)
                self.r_bbox.append(f.bbox)
                self.r_lm.append(f.lm.astype(np.float16))
                self.r_bs.append(f.bs.astype(np.float16))
                self.r_pose.append(f.pose)
                self.r_gaze.append(f.gaze)
                self.r_hand.append(bool(f.hand))
                self.r_rgb.append(f.rgb if f.rgb is not None else _NAN3)
                self.by_track[f.track].append(ri)
                p = f.person
                if p >= 0 and self.track_person.get(f.track, -1) < 0:
                    # la persona è appena nota: le righe precedenti dello stesso volto passano a lei
                    self.track_person[f.track] = p
                    for rj in self.by_track[f.track][:-1]:
                        self.r_person[rj] = p
                    lst = self.by_person[p]
                    lst.extend(self.by_track[f.track][:-1])
                    lst.sort()
                self.r_person.append(p)
                if p >= 0:
                    self.by_person[p].append(ri)

    def merge_person(self, drop: int, keep: int) -> None:
        """Le righe di `drop` passano a `keep` (stessa persona riconosciuta tardi)."""
        with self.lock:
            rows = self.by_person.pop(drop, [])
            for r in rows:
                self.r_person[r] = keep
            for tr, p in list(self.track_person.items()):
                if p == drop:
                    self.track_person[tr] = keep
            if rows:
                lst = self.by_person[keep]
                lst.extend(rows)
                lst.sort()

    # --- interrogazioni ----------------------------------------------------

    def persons_seconds(self) -> dict[int, float]:
        with self.lock:
            if len(self.frame_t) < 2:
                return {}
            dt = (self.frame_t[-1] - self.frame_t[0]) / max(1, len(self.frame_t) - 1)
            return {p: len(rows) * dt for p, rows in self.by_person.items()}

    def series(self, person: int, a: float | None = None, b: float | None = None) -> dict:
        """Gli andamenti di una persona tra `a` e `b` (secondi). Array vuoti se non c'è."""
        with self.lock:
            rows = self.by_person.get(person, [])
            if rows and (a is not None or b is not None):
                ts = [self.r_t[r] for r in rows]
                i0 = bisect.bisect_left(ts, a) if a is not None else 0
                i1 = bisect.bisect_right(ts, b) if b is not None else len(rows)
                rows = rows[i0:i1]
            if not rows:
                return {"t": np.zeros(0), "lm": np.zeros((0, 478, 3), np.float32),
                        "bs": np.zeros((0, 52), np.float32), "pose": np.zeros((0, 3), np.float32),
                        "gaze": np.zeros((0, 2), np.float32), "hand": np.zeros(0, bool),
                        "rgb": np.zeros((0, 3), np.float32), "bbox": np.zeros((0, 4), np.float32)}
            return {
                "t": np.array([self.r_t[r] for r in rows]),
                "lm": np.stack([self.r_lm[r] for r in rows]).astype(np.float32),
                "bs": np.stack([self.r_bs[r] for r in rows]).astype(np.float32),
                "pose": np.stack([self.r_pose[r] for r in rows]),
                "gaze": np.stack([self.r_gaze[r] for r in rows]),
                "hand": np.array([self.r_hand[r] for r in rows]),
                "rgb": np.stack([self.r_rgb[r] for r in rows]),
                "bbox": np.stack([self.r_bbox[r] for r in rows]),
            }

    def persons_between(self, a: float, b: float) -> dict[int, int]:
        """Quanti fotogrammi ha ciascuna persona tra `a` e `b`."""
        with self.lock:
            out = {}
            for p, rows in self.by_person.items():
                ts = [self.r_t[r] for r in rows]
                n = bisect.bisect_right(ts, b) - bisect.bisect_left(ts, a)
                if n:
                    out[p] = n
            return out

    def frames_between(self, a: float, b: float) -> int:
        with self.lock:
            return bisect.bisect_right(self.frame_t, b) - bisect.bisect_left(self.frame_t, a)

    def last_t(self) -> float:
        with self.lock:
            return self.frame_t[-1] if self.frame_t else 0.0

    def faces_at_frame(self, fi: int) -> list[int]:
        """Righe del fotogramma `fi` (per la vista)."""
        with self.lock:
            out = []
            # le righe sono in ordine di fotogramma: ricerca dall'ultima
            i = len(self.r_frame) - 1
            while i >= 0 and self.r_frame[i] > fi:
                i -= 1
            while i >= 0 and self.r_frame[i] == fi:
                out.append(i)
                i -= 1
            return out[::-1]

    # --- disco -------------------------------------------------------------

    def save(self, path: Path) -> None:
        with self.lock:
            n = len(self.r_t)
            np.savez_compressed(
                path,
                frame_t=np.array(self.frame_t, np.float64),
                r_frame=np.array(self.r_frame, np.int32),
                r_t=np.array(self.r_t, np.float64),
                r_person=np.array(self.r_person, np.int32),
                r_track=np.array(self.r_track, np.int32),
                r_bbox=np.stack(self.r_bbox).astype(np.float32) if n else np.zeros((0, 4), np.float32),
                r_lm=np.stack(self.r_lm) if n else np.zeros((0, 478, 3), np.float16),
                r_bs=np.stack(self.r_bs) if n else np.zeros((0, 52), np.float16),
                r_pose=np.stack(self.r_pose).astype(np.float32) if n else np.zeros((0, 3), np.float32),
                r_gaze=np.stack(self.r_gaze).astype(np.float32) if n else np.zeros((0, 2), np.float32),
                r_hand=np.array(self.r_hand, bool),
                r_rgb=np.stack(self.r_rgb).astype(np.float32) if n else np.zeros((0, 3), np.float32),
            )

    @classmethod
    def load(cls, path: Path) -> "FaceLog":
        z = np.load(path)
        log = cls()
        log.frame_t = z["frame_t"].tolist()
        log.r_frame = z["r_frame"].tolist()
        log.r_t = z["r_t"].tolist()
        log.r_person = z["r_person"].tolist()
        log.r_track = z["r_track"].tolist()
        log.r_bbox = list(z["r_bbox"])
        log.r_lm = list(z["r_lm"])
        log.r_bs = list(z["r_bs"])
        log.r_pose = list(z["r_pose"])
        log.r_gaze = list(z["r_gaze"])
        log.r_hand = z["r_hand"].tolist()
        log.r_rgb = list(z["r_rgb"])
        for i, (p, tr) in enumerate(zip(log.r_person, log.r_track)):
            log.by_track[tr].append(i)
            if p >= 0:
                log.by_person[p].append(i)
                log.track_person.setdefault(tr, p)
        return log
