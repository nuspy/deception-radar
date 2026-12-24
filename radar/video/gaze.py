"""Dove guarda ogni persona inquadrata: verso chi/cosa è rivolta di solito, e quando se ne stacca.

Si combina la posa della testa (dove è girata) con la posizione dell'iride dentro l'occhio (dove
puntano gli occhi). Come nel resto del motore, si misura rispetto alla linea abituale di quella
persona: stare «fermi sulla propria linea» è la norma, gli scarti sono gli sguardi altrove. È una
lettura descrittiva, sopra il volto — mai nell'indice di menzogna. A passi di mezzo secondo.
"""
from __future__ import annotations

import numpy as np

STEP = 0.5
WINDOW = 1.0
# quanti gradi di sguardo corrispondono a un'iride tutta spostata (offset 1.0)
IRIS_DEG = 24.0
# oltre questo scarto (sguardo normalizzato) dalla propria linea, è uno sguardo altrove
GLANCE = 0.34


def _screen(gaze: np.ndarray, pose: np.ndarray) -> np.ndarray:
    """Sguardo in coordinate dell'immagine (x a destra, y in basso): testa + iride, per fotogramma."""
    return np.stack([pose[:, 0] / IRIS_DEG + gaze[:, 0], pose[:, 1] / IRIS_DEG + gaze[:, 1]], axis=1)


def _dirwords(ax: float, ay: float) -> str:
    horiz = "right" if ax > 0 else "left"
    vert = "down" if ay > 0 else "up"
    if abs(ax) >= 1.6 * abs(ay):
        return horiz
    if abs(ay) >= 1.6 * abs(ax):
        return vert
    return f"{horiz} and {vert}"


def facing(yaw0: float, pitch0: float, gx0: float, gy0: float) -> tuple[str, bool]:
    """Dove è rivolta di solito: la telecamera (chi guarda il video) o altrove. Si è indulgenti sul
    pitch: chinare un po' la testa da seduti è normale e si guarda comunque avanti."""
    hx = yaw0 / IRIS_DEG + gx0
    hy = pitch0 / IRIS_DEG + gy0
    if abs(hx) < 0.5 and abs(hy) < 0.8:
        return "the camera", True
    return f"off to the {_dirwords(hx, hy * 0.6)}", False


def looking(log, persons: list[int]) -> list[dict]:
    """Per ogni persona: la direzione dello sguardo ogni mezzo secondo, rispetto alla sua linea abituale."""
    out: list[dict] = []
    for p in persons:
        if p < 0:
            continue
        S = log.series(p)
        t = S["t"]
        if len(t) < 6:
            continue
        screen = _screen(S["gaze"], S["pose"])
        base = np.median(screen, axis=0)
        gx0, gy0 = float(base[0]), float(base[1])
        face_label, at_cam = facing(float(np.median(S["pose"][:, 0])), float(np.median(S["pose"][:, 1])),
                                    float(np.median(S["gaze"][:, 0])), float(np.median(S["gaze"][:, 1])))
        k = float(t[0])
        while k <= float(t[-1]):
            m = (t >= k) & (t < k + WINDOW)
            if m.sum() >= 3:
                ax, ay = (float(v) for v in np.median(screen[m], axis=0))
                dx, dy = ax - gx0, ay - gy0
                away = float(np.hypot(dx, dy)) >= GLANCE
                label = f"glancing {_dirwords(dx, dy)}" if away else ("at the camera" if at_cam else face_label)
                bb = np.clip(S["bbox"][m].mean(axis=0) * 10000, -32000, 32000).astype(int).tolist()
                out.append({"t": round(float(k), 2), "person": int(p), "bbox": bb,
                            "dir": [round(ax, 3), round(ay, 3)],
                            "label": label, "away": away, "facing": face_label, "at_camera": at_cam})
            k += STEP
    return out


def summary(view: list[dict], person: int) -> dict | None:
    """Per una persona: dove è rivolta e quanto spesso guarda altrove."""
    mine = [g for g in view if g["person"] == person]
    if not mine:
        return None
    away = [g["label"].removeprefix("glancing ") for g in mine if g["away"]]
    where = max(set(away), key=away.count) if away else "—"
    return {"person": person, "facing": mine[0]["facing"], "at_camera": mine[0]["at_camera"],
            "away_share": round(len(away) / len(mine), 3), "mostly_glances": where, "samples": len(mine)}
