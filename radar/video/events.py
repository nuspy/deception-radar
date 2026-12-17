"""Eventi dagli andamenti del volto di una persona.

Ogni funzione lavora su array (tempo + valori) e restituisce eventi con inizio e fine: si
usa sia dal vivo (sugli ultimi secondi, con un piccolo ritardo per vedere la fine di un
evento) sia a posteriori (su tutta la sessione).
"""
from __future__ import annotations

import numpy as np

from .face import BS

# canali delle micro-espressioni: (coefficienti, zona, è un canale della bocca)
# i canali della bocca si ignorano mentre la persona parla: il parlato li muove di continuo
# movimenti che accompagnano le parole quando si parla (enfasi): non contano come micro-espressioni
SPEECH_BATONS = {"inner brow raise", "outer brow raise"}

MICRO_CHANNELS: dict[str, tuple[list[str], str, bool]] = {
    "brow lowerer": (["browDownLeft", "browDownRight"], "brows", False),
    "inner brow raise": (["browInnerUp"], "brows", False),
    "outer brow raise": (["browOuterUpLeft", "browOuterUpRight"], "brows", False),
    "nose wrinkle": (["noseSneerLeft", "noseSneerRight"], "nose", False),
    "eye squint": (["eyeSquintLeft", "eyeSquintRight"], "eyes", False),
    "eye widen": (["eyeWideLeft", "eyeWideRight"], "eyes", False),
    "cheek raise": (["cheekSquintLeft", "cheekSquintRight"], "cheeks", False),
    "lip press": (["mouthPressLeft", "mouthPressRight"], "mouth", True),
    "lip corner depressor": (["mouthFrownLeft", "mouthFrownRight"], "mouth", True),
    "upper lip raise": (["mouthUpperUpLeft", "mouthUpperUpRight"], "mouth", True),
    "chin raise": (["mouthShrugLower"], "jaw", True),
    "one-sided smile": (["mouthSmileLeft", "-mouthSmileRight"], "mouth", True),
}


def channel(bs: np.ndarray, names: list[str]) -> np.ndarray:
    if bs.shape[0] == 0:
        return np.zeros(0, np.float32)
    if any(n.startswith("-") for n in names):
        # canale di asimmetria: differenza assoluta tra i due lati
        a = bs[:, BS[names[0]]]
        b = bs[:, BS[names[1][1:]]]
        return np.abs(a - b)
    return bs[:, [BS[n] for n in names]].mean(axis=1)


def blink_score(bs: np.ndarray) -> np.ndarray:
    if bs.shape[0] == 0:
        return np.zeros(0, np.float32)
    return (bs[:, BS["eyeBlinkLeft"]] + bs[:, BS["eyeBlinkRight"]]) / 2


def _rolling_median(x: np.ndarray, n: int) -> np.ndarray:
    if len(x) == 0:
        return x
    n = max(1, n | 1)
    pad = n // 2
    xp = np.pad(x, pad, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(xp, n)
    return np.median(win, axis=1)


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Tratti consecutivi True: (inizio, fine esclusa)."""
    if mask.size == 0:
        return []
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def detect_blinks(t: np.ndarray, bs: np.ndarray) -> list[dict]:
    """Ammiccamenti: soglia con isteresi, adattata a chi tiene gli occhi socchiusi."""
    b = blink_score(bs)
    if len(b) < 3:
        return []
    base = float(np.median(b))
    on = max(0.42, base + 0.22)
    off = max(0.28, base + 0.10)
    events, start, peak = [], None, 0.0
    for i, v in enumerate(b):
        if start is None and v > on:
            j = i
            while j > 0 and b[j - 1] > off:
                j -= 1
            start, peak = j, v
        elif start is not None:
            peak = max(peak, v)
            if v < off:
                dur = t[i] - t[start]
                if 0.03 <= dur <= 0.8:
                    events.append({"start": float(t[start]), "end": float(t[i]), "peak": float(peak)})
                start = None
    return events


def detect_micro(t: np.ndarray, bs: np.ndarray, speaking: np.ndarray | None = None,
                 scale: dict[str, float] | None = None) -> list[dict]:
    """Micro-espressioni: attivazioni che salgono e tornano giù in meno di mezzo secondo.

    `speaking`: maschera per fotogramma (True = la persona parla). `scale`: per canale, la
    dispersione tipica della persona (dalla linea di base); se manca si usa quella del tratto.
    """
    if len(t) < 8:
        return []
    fps = (len(t) - 1) / max(1e-6, t[-1] - t[0])
    med_n = int(round(fps * 1.0))
    # in un sorriso gli occhi si stringono e le guance salgono: lì non sono micro-espressioni
    smile = (bs[:, BS["mouthSmileLeft"]] + bs[:, BS["mouthSmileRight"]]) / 2
    out = []
    for name, (names, zone, is_mouth) in MICRO_CHANNELS.items():
        x = channel(bs, names)
        r = x - _rolling_median(x, med_n)
        s = (scale or {}).get(name)
        if s is None:
            s = float(np.median(np.abs(r - np.median(r)))) * 1.4826
        thr = max(0.14, 4.5 * s)
        for i0, i1 in _runs(r > thr / 2):
            if i1 - i0 < 2:
                continue
            seg = r[i0:i1]
            if seg.max() < thr:
                continue
            dur = t[min(i1, len(t) - 1)] - t[i0]
            # sotto 0,1 s a 25-30 fps sono due fotogrammi: più rumore che espressione
            if not (0.1 <= dur <= 0.5):
                continue
            if is_mouth and speaking is not None and speaking[i0:i1].any():
                continue
            # alzare le sopracciglia mentre si parla è enfasi del discorso (un gesto che batte il
            # tempo delle parole), non una micro-espressione
            if name in SPEECH_BATONS and speaking is not None and speaking[i0:i1].any():
                continue
            k = i0 + int(np.argmax(seg))
            if name in ("eye squint", "cheek raise") and smile[max(0, i0 - 3):i1 + 3].max() > 0.3:
                continue
            out.append({"start": float(t[i0]), "end": float(t[min(i1, len(t) - 1)]),
                        "apex": float(t[k]), "kind": name, "zone": zone,
                        "amp": float(seg.max()), "dur": float(dur)})
    out.sort(key=lambda e: e["start"])
    return out


def micro_scale(t: np.ndarray, bs: np.ndarray) -> dict[str, float]:
    """La dispersione tipica di ogni canale (per la soglia delle micro-espressioni)."""
    if len(t) < 30:
        return {}
    fps = (len(t) - 1) / max(1e-6, t[-1] - t[0])
    out = {}
    for name, (names, _, _) in MICRO_CHANNELS.items():
        x = channel(bs, names)
        r = x - _rolling_median(x, int(round(fps)))
        out[name] = float(np.median(np.abs(r - np.median(r)))) * 1.4826
    return out


def detect_head(t: np.ndarray, pose: np.ndarray) -> list[dict]:
    """Cenni (su e giù) e scuotimenti (destra-sinistra): almeno due inversioni ampie in poco tempo."""
    out = []
    if len(t) < 10:
        return out
    for axis, kind in ((1, "nod"), (0, "shake")):
        x = pose[:, axis].astype(np.float64)
        x = x - _rolling_median(x, max(3, int(len(x) / max(1e-6, t[-1] - t[0]) * 1.5)))
        ext = []  # estremi locali con ampiezza
        for i in range(1, len(x) - 1):
            if (x[i] - x[i - 1]) * (x[i + 1] - x[i]) < 0:
                ext.append(i)
        i = 0
        while i + 2 < len(ext):
            a, b, c = ext[i], ext[i + 1], ext[i + 2]
            amp1, amp2 = abs(x[b] - x[a]), abs(x[c] - x[b])
            if amp1 > 3.0 and amp2 > 3.0 and t[c] - t[a] < 1.4:
                out.append({"start": float(t[a]), "end": float(t[c]), "kind": kind,
                            "amp": float(max(amp1, amp2))})
                i += 2
            else:
                i += 1
    out.sort(key=lambda e: e["start"])
    return out


def aversion(gaze: np.ndarray, pose: np.ndarray, base: dict) -> np.ndarray:
    """Per fotogramma: lo sguardo è lontano dalla direzione abituale della persona?"""
    if len(gaze) == 0:
        return np.zeros(0, bool)
    dyaw = np.abs(pose[:, 0] - base.get("yaw", 0.0))
    dpitch = np.abs(pose[:, 1] - base.get("pitch", 0.0))
    dgx = np.abs(gaze[:, 0] - base.get("gx", 0.0))
    dgy = np.abs(gaze[:, 1] - base.get("gy", 0.0))
    # testa e occhi si sommano: un piccolo giro di testa con gli occhi che seguono conta
    combined = dyaw / 15.0 + dpitch / 15.0 + dgx / 0.35 + dgy / 0.35
    return (dyaw > 15) | (dpitch > 15) | (dgx > 0.35) | (dgy > 0.35) | (combined > 1.6)


def gaze_base(gaze: np.ndarray, pose: np.ndarray) -> dict:
    if len(gaze) == 0:
        return {"yaw": 0.0, "pitch": 0.0, "gx": 0.0, "gy": 0.0}
    return {"yaw": float(np.median(pose[:, 0])), "pitch": float(np.median(pose[:, 1])),
            "gx": float(np.median(gaze[:, 0])), "gy": float(np.median(gaze[:, 1]))}
