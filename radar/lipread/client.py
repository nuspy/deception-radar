"""Il lato del radar: prepara le richieste per il processo di lettura labiale e ne legge le risposte."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading

import numpy as np

from ..config import ROOT
from ..store import FaceLog

log = logging.getLogger("radar.lipread")

FPS = 25.0
# punti di MediaPipe Face Mesh che corrispondono ai quattro del rilevatore che i modelli si aspettano:
# iride destra (a sinistra nell'immagine), iride sinistra, punta del naso, centro della bocca
KEYPOINTS = (468, 473, 1)
MOUTH = (13, 14)


def grid(a: float, b: float) -> list[float]:
    """Istanti a 25 fotogrammi al secondo tra a e b."""
    n = max(1, int(round((b - a) * FPS)))
    return [round(a + k / FPS, 4) for k in range(n)]


def points_for(log_: FaceLog, person: int, times: list[float], width: int, height: int,
               tol: float = 0.08) -> tuple[list, float]:
    """Per ogni istante i quattro punti della persona in pixel (None se lì non c'è) e la quota di istanti
    con il volto."""
    S = log_.series(person, times[0] - tol, times[-1] + tol)
    t = S["t"]
    out: list = []
    seen = 0
    for x in times:
        if len(t) == 0:
            out.append(None)
            continue
        i = int(np.argmin(np.abs(t - x)))
        if abs(t[i] - x) > tol:
            out.append(None)
            continue
        lm = S["lm"][i]
        pts = [lm[k, :2] for k in KEYPOINTS] + [(lm[MOUTH[0], :2] + lm[MOUTH[1], :2]) / 2]
        out.append([[float(p[0] * width), float(p[1] * height)] for p in pts])
        seen += 1
    return out, seen / max(1, len(times))


class LipReader:
    """Un processo di lettura labiale per una lingua, tenuto aperto finché serve."""

    def __init__(self, lang: str, cpu: bool = False) -> None:
        cmd = [sys.executable, "-m", "radar.lipread.worker", lang] + (["--cpu"] if cpu else [])
        # il codice dei modelli apre i suoi file senza dire la codifica: su Windows serve UTF-8 di base
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
        self.p = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env,
                                  stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", bufsize=1)
        self.lang = lang
        self._err: list[str] = []
        threading.Thread(target=self._drain, daemon=True).start()
        ready = self._next()
        if not ready.get("ready"):
            raise RuntimeError("lip reading model did not start: " + " ".join(self._err[-5:]))
        self._n = 0

    def _drain(self) -> None:
        for line in self.p.stderr:
            self._err.append(line.rstrip())
            del self._err[:-50]

    def _next(self) -> dict:
        # il codice di terze parti può scrivere su stdout: valgono solo le righe JSON
        while True:
            line = self.p.stdout.readline()
            if not line:
                raise RuntimeError("lip reading process ended: " + " ".join(self._err[-5:]))
            line = line.strip()
            if line.startswith("{"):
                try:
                    return json.loads(line)
                except ValueError:
                    continue

    def read(self, video: str, times: list[float], points: list) -> dict:
        self._n += 1
        self.p.stdin.write(json.dumps({"id": self._n, "video": video, "times": times, "points": points}) + "\n")
        self.p.stdin.flush()
        return self._next()

    def close(self) -> None:
        try:
            self.p.stdin.close()
            self.p.wait(timeout=10)
        except Exception:  # noqa: BLE001
            self.p.kill()

    def __enter__(self) -> "LipReader":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
