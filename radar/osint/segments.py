"""Ogni oggetto ritagliato con SAM2 (Meta, Apache 2.0), da cercare per immagine e da riconoscere.

Le persone non si ritagliano e i volti rimasti nei ritagli sono sfocati: si cercano cose e luoghi.
La ricerca per immagine la fa la persona con un bottone (copia e incolla su Yandex o Google Lens), oppure,
se c'è una chiave, il servizio ufficiale Google Vision «web detection».
"""
from __future__ import annotations

import base64
import threading

import cv2
import numpy as np
import requests

from ..llm import routing
from . import common as cm

SAM = "facebook/sam2.1-hiera-large"
VISION = "https://vision.googleapis.com/v1/images:annotate"
_pipe: list = []
_lock = threading.Lock()


def masks(img: np.ndarray) -> list[np.ndarray]:
    with _lock:
        if not _pipe:
            import torch
            from transformers import pipeline
            _pipe.append(pipeline("mask-generation", model=SAM, device=0 if torch.cuda.is_available() else -1))
    from PIL import Image
    out = _pipe[0](Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)), points_per_batch=64,
                   pred_iou_thresh=0.8, stability_score_thresh=0.9)
    return [np.asarray(m, dtype=bool) for m in out["masks"]]


def pick(found: list[np.ndarray], size: tuple[int, int], limit: int = 12) -> list[list[int]]:
    """I riquadri che vale la pena cercare: né briciole né tutta l'immagine, senza doppioni."""
    from .ocr import _iou
    h, w = size
    rows = []
    for m in found:
        ys, xs = np.nonzero(m)
        if not len(xs):
            continue
        box = [int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1]
        area = (box[2] - box[0]) * (box[3] - box[1]) / (w * h)
        solid = m.sum() / max(1, (box[2] - box[0]) * (box[3] - box[1]))
        if 0.004 <= area <= 0.45 and min(box[2] - box[0], box[3] - box[1]) >= 32 and solid > 0.25:
            rows.append((area * solid, box))
    kept: list[list[int]] = []
    for _, box in sorted(rows, key=lambda r: -r[0]):
        if len(kept) < limit and not any(_iou(box, k) > 0.45 for k in kept):
            kept.append(box)
    return kept


def web_detection(crop: np.ndarray) -> dict | None:
    """Google Vision, solo con la chiave della persona (segreto `google_vision`)."""
    key = routing.secret("google_vision")
    if not key:
        return None
    _, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 90])
    r = requests.post(VISION, params={"key": key}, timeout=60, json={"requests": [{
        "image": {"content": base64.b64encode(buf.tobytes()).decode("ascii")},
        "features": [{"type": "WEB_DETECTION", "maxResults": 8}, {"type": "LANDMARK_DETECTION", "maxResults": 3}]}]})
    r.raise_for_status()
    d = r.json()["responses"][0]
    web = d.get("webDetection") or {}
    return {"guess": [x.get("label") for x in web.get("bestGuessLabels") or []],
            "entities": [x.get("description") for x in web.get("webEntities") or [] if x.get("description")][:8],
            "pages": [x.get("url") for x in web.get("pagesWithMatchingImages") or []][:5],
            "landmarks": [{"name": x.get("description"), **(x.get("locations") or [{}])[0].get("latLng", {})}
                          for x in d.get("landmarkAnnotations") or []]}


def crops(case, img: np.ndarray, k: int = 0) -> list[dict]:
    """[{file, label, web}] un ritaglio per oggetto."""
    from .reverse import blur_faces
    from .scene import detect
    boxes = pick(masks(img), img.shape[:2])
    names = detect(img, 0.25)
    from .ocr import _iou
    out = []
    for i, b in enumerate(boxes):
        label = next((d["label"] for d in names if _iou(d["box"], b) > 0.35), "object")
        if label in ("person", "coat", "uniform"):
            continue
        c = img[b[1]:b[3], b[0]:b[2]]
        s = min(4.0, 640 / max(c.shape[:2]))
        if s > 1:
            c = cv2.resize(c, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
        c = blur_faces(c)
        row = {"file": cm.save(case, f"crop{k}_{i:02d}.png", c, 900), "label": label}
        try:
            row["web"] = web_detection(c)
        except requests.RequestException as e:
            row["web_error"] = str(e)[:200]
        out.append(row)
    return out
