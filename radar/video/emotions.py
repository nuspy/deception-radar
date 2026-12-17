"""Emozioni visibili delle altre persone inquadrate (chi ascolta, chi interviene).

Non entrano mai nell'indice: sono un'etichetta sopra il loro volto, perché chi guarda il video
sappia come reagisce chi ascolta. Si leggono dalle espressioni (blendshape di MediaPipe) e dai
movimenti della testa, a passi di mezzo secondo; ogni valore si confronta anche con l'aspetto
abituale di quella persona, così un viso sempre accigliato non risulta sempre arrabbiato.
"""
from __future__ import annotations

import numpy as np

from . import events as vev
from .face import BS

STEP = 0.5
WINDOW = 1.5
MIN_SCORE = 0.18


def _m(bs: np.ndarray, *names: str) -> np.ndarray:
    return bs[:, [BS[n] for n in names]].mean(axis=1)


def _scores(bs: np.ndarray, nods: float, shakes: float) -> dict[str, float]:
    smile = _m(bs, "mouthSmileLeft", "mouthSmileRight")
    cheek = _m(bs, "cheekSquintLeft", "cheekSquintRight")
    brow_down = _m(bs, "browDownLeft", "browDownRight")
    brow_inner = _m(bs, "browInnerUp")
    brow_outer = _m(bs, "browOuterUpLeft", "browOuterUpRight")
    eye_wide = _m(bs, "eyeWideLeft", "eyeWideRight")
    jaw = _m(bs, "jawOpen")
    press = _m(bs, "mouthPressLeft", "mouthPressRight")
    roll = _m(bs, "mouthRollLower", "mouthRollUpper")
    frown = _m(bs, "mouthFrownLeft", "mouthFrownRight")
    sneer = _m(bs, "noseSneerLeft", "noseSneerRight")
    smile_asym = np.abs(bs[:, BS["mouthSmileLeft"]] - bs[:, BS["mouthSmileRight"]])
    brow_asym = np.abs(bs[:, BS["browOuterUpLeft"]] - bs[:, BS["browOuterUpRight"]])
    f = lambda x: float(np.mean(x))  # noqa: E731
    return {
        "JOY": f(smile * 0.6 + cheek * 0.6),
        "ANGER": f(brow_down * 0.7 + sneer * 0.6 + press * 0.4),
        "DISBELIEF": f(brow_outer * 0.5 + brow_inner * 0.3 + eye_wide * 0.5 + jaw * 0.2) + 0.08 * shakes,
        "DOUBT": f(brow_asym * 1.2 + press * 0.5 + roll * 0.5 + brow_down * 0.2),
        "CONTEMPT": f(smile_asym * 1.4 + sneer * 0.3),
        "SADNESS": f(brow_inner * 0.6 + frown * 0.7),
        "HOPE": f(brow_inner * 0.5 + smile * 0.4) - f(frown * 0.5),
        "TRUST": 0.12 * nods + f(smile * 0.2) - f(brow_down * 0.3),
    }


def others(log, subject: int) -> list[dict]:
    """Per ogni altra persona inquadrata, ogni mezzo secondo: riquadro ed emozione prevalente."""
    out: list[dict] = []
    with log.lock:
        persons = [p for p in log.by_person if p != subject and p >= 0]
    for p in persons:
        S = log.series(p)
        t = S["t"]
        if len(t) < 8:
            continue
        # aspetto abituale: mezza mediana di ogni espressione si toglie
        rest = np.median(S["bs"], axis=0) * 0.5
        heads = vev.detect_head(t, S["pose"])
        tau = float(t[0])
        while tau <= float(t[-1]):
            m = (t >= tau - WINDOW / 2) & (t <= tau + WINDOW / 2)
            if m.sum() >= 5:
                bs = np.clip(S["bs"][m] - rest, 0, None)
                nods = sum(1 for h in heads if h["kind"] == "nod" and abs(h["start"] - tau) < WINDOW)
                shakes = sum(1 for h in heads if h["kind"] == "shake" and abs(h["start"] - tau) < WINDOW)
                sc = _scores(bs, nods, shakes)
                label, val = max(sc.items(), key=lambda kv: kv[1])
                near = np.abs(t - tau)
                i = int(np.argmin(near))
                if near[i] <= 0.3:
                    bb = np.clip(S["bbox"][i] * 10000, -32000, 32000).astype(int).tolist()
                    out.append({"t": round(tau, 2), "p": int(p), "bbox": bb,
                                "label": label if val >= MIN_SCORE else "LISTENING",
                                "score": round(val, 3)})
            tau += STEP
    out.sort(key=lambda x: x["t"])
    return out
