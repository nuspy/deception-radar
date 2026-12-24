"""Attrezzi comuni degli strumenti: immagini, fotogrammi, risultato, scene 3D, volti."""
from __future__ import annotations

import json
import math
import threading
from pathlib import Path

import cv2
import numpy as np

from ..config import ASSETS, MODELS_DIR
from ..ingest.file import iter_video, probe  # noqa: F401 - riesportati per gli strumenti
from . import NOTE


def imread(p: Path) -> np.ndarray:
    """BGR; anche con percorsi non ASCII, ruotata secondo l'EXIF."""
    from PIL import Image, ImageOps
    with Image.open(p) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)


def imwrite(p: Path, img: np.ndarray, quality: int = 90) -> None:
    ok, buf = cv2.imencode(p.suffix or ".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError(f"immagine non salvata: {p.name}")
    p.write_bytes(buf.tobytes())


def save(case, name: str, img: np.ndarray, max_side: int = 1600) -> str:
    h, w = img.shape[:2]
    if max(h, w) > max_side:
        s = max_side / max(h, w)
        img = cv2.resize(img, (max(1, int(w * s)), max(1, int(h * s))), interpolation=cv2.INTER_AREA)
    imwrite(case.artifact(name), img)
    return f"artifacts/{name}"


def frames(path: Path, every: float = 0.5, max_side: int = 1600, job=None, span=(0.0, 1.0)):
    """(t, BGR) ogni `every` secondi."""
    dur = probe(path).get("duration") or 0
    nxt = 0.0
    for t, rgb in iter_video(path, max_side=max_side):
        if job is not None and job.cancel.is_set():
            return
        if t + 1e-6 < nxt:
            continue
        nxt = t + every
        if job is not None and dur:
            job.update(span[0] + (span[1] - span[0]) * min(1.0, t / dur))
        yield t, cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def mmss(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:04.1f}"


# --- risultato ---------------------------------------------------------------

def result(tool: str, label: str, tone: str, summary: str, score: float | None = None, **kw) -> dict:
    base = {"tool": tool, "status": {"label": label, "tone": tone, "summary": summary, "score": score},
            "signals": [], "media": [], "items": [], "overlays": {}, "scenes": [], "images": [], "links": [],
            "notes": [], "tables": [], "texts": [], "disclaimer": NOTE}
    base.update(kw)
    return base


def signal(name: str, value: str, level: float = 0.0, tone: str = "info", note: str = "") -> dict:
    return {"name": name, "value": value, "level": round(float(max(0.0, min(1.0, level))), 3), "tone": tone, "note": note}


# --- scene 3D (disegnate da ui/src/render/scene3d.ts) ------------------------

def scene(name: str, hint: str, **kw) -> dict:
    return {"name": name, "hint": hint, "points": [], "lines": [], "quads": [], **kw}


def sphere(lat: float, lon: float, r: float = 1.0) -> list[float]:
    la, lo = math.radians(lat), math.radians(lon)
    return [round(r * math.cos(la) * math.sin(lo), 4), round(r * math.sin(la), 4),
            round(r * math.cos(la) * math.cos(lo), 4)]


def globe(name: str, hint: str, center: tuple[float, float] = (30.0, 10.0)) -> dict:
    s = scene(name, hint, globe=True, yaw=-center[1], pitch=center[0])
    for ring in json.loads((ASSETS / "land110.json").read_text(encoding="utf-8")):
        s["lines"].append({"pts": [sphere(y, x) for x, y in ring], "color": "#2A8FB0", "width": 1})
    for lat in range(-60, 61, 30):
        s["lines"].append({"pts": [sphere(lat, lo) for lo in range(-180, 181, 6)], "color": "#16304A", "width": 1})
    for lon in range(-180, 180, 30):
        s["lines"].append({"pts": [sphere(la, lon) for la in range(-88, 89, 4)], "color": "#16304A", "width": 1})
    return s


def surface(name: str, hint: str, values: np.ndarray, texture: str, cols: int = 64) -> dict:
    """Rilievo 3D di una mappa (0..1) sopra l'immagine: dove si alza, lì conviene guardare."""
    h, w = values.shape[:2]
    rows = max(8, int(round(cols * h / w)))
    z = cv2.resize(values.astype(np.float32), (cols, rows), interpolation=cv2.INTER_AREA)
    return scene(name, hint, yaw=0, pitch=50,
                 surface={"cols": cols, "rows": rows, "z": [round(float(v), 3) for v in z.reshape(-1)],
                          "texture": texture, "aspect": w / h})


# --- volti (YuNet + SFace), per foto e fotogrammi --------------------------------

_face_lock = threading.Lock()
_det = None
_rec = None


def faces_in(img: np.ndarray, embed: bool = True, min_size: int = 24) -> list[dict]:
    """Volti di un'immagine BGR: riquadro in pixel, punteggio e (se richiesto) impronta SFace."""
    global _det, _rec
    det_path = MODELS_DIR / "face_detection_yunet_2023mar.onnx"
    if not det_path.is_file():
        raise RuntimeError("face detector missing: run python tools/download_models.py")
    h, w = img.shape[:2]
    s = min(1.0, 1600 / max(h, w))
    small = cv2.resize(img, (int(w * s), int(h * s))) if s < 1 else img
    with _face_lock:
        if _det is None:
            _det = cv2.FaceDetectorYN.create(str(det_path), "", (320, 320), 0.7, 0.3, 500)
            _rec = cv2.FaceRecognizerSF.create(str(MODELS_DIR / "face_recognition_sface_2021dec.onnx"), "")
        _det.setInputSize((small.shape[1], small.shape[0]))
        _, found = _det.detect(small)
        out = []
        for row in (found if found is not None else []):
            x, y, bw, bh = (float(v) / s for v in row[:4])
            if min(bw, bh) < min_size:
                continue
            f = {"box": [max(0.0, x), max(0.0, y), min(float(w), x + bw), min(float(h), y + bh)],
                 "score": float(row[14])}
            if embed:
                c = _rec.alignCrop(small, row)
                e = _rec.feature(c).reshape(-1).astype(np.float32)
                f["emb"] = e / (np.linalg.norm(e) + 1e-9)
            out.append(f)
    return out


def crop(img: np.ndarray, box, margin: float = 0.25) -> np.ndarray:
    h, w = img.shape[:2]
    x0, y0, x1, y1 = box
    m = margin * max(x1 - x0, y1 - y0)
    return img[max(0, int(y0 - m)):min(h, int(math.ceil(y1 + m))), max(0, int(x0 - m)):min(w, int(math.ceil(x1 + m)))]


def norm_box(box, img: np.ndarray) -> list[float]:
    h, w = img.shape[:2]
    return [round(box[0] / w, 4), round(box[1] / h, 4), round(box[2] / w, 4), round(box[3] / h, 4)]
