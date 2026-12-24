"""Le immagini stradali dei candidati, confrontate con la foto per punti corrispondenti (nessun modello che
«descrive»: geometria).

Fonti, con le chiavi della persona: Google Street View Static API (segreto `google_streetview`), Mapillary
(segreto `mapillary`), più le schermate caricate a mano. Il confronto regge quando punto di vista e luce si
somigliano: una foto notturna dall'alto contro un'immagine diurna da terra non si distingue dal caso.
"""
from __future__ import annotations

import math
import threading

import cv2
import numpy as np
import requests

from ..llm import routing
from . import common as cm
from . import mapsearch

MATCHER = "zju-community/efficientloftr"  # Apache 2.0
CHANCE = 18   # punti coerenti che capitano anche tra immagini che non c'entrano
SURE = 40     # sopra, le due immagini mostrano con buona probabilità la stessa cosa
_model: list = []
_lock = threading.Lock()


def inliers(a: np.ndarray, b: np.ndarray) -> tuple[int, np.ndarray]:
    """Punti corrispondenti coerenti con un'unica geometria, e l'immagine che li mostra."""
    import torch
    from PIL import Image
    with _lock:
        if not _model:
            from transformers import AutoImageProcessor, AutoModelForKeypointMatching
            dev = "cuda" if torch.cuda.is_available() else "cpu"
            _model.extend([AutoImageProcessor.from_pretrained(MATCHER),
                           AutoModelForKeypointMatching.from_pretrained(MATCHER).to(dev).eval(), dev])
    proc, model, dev = _model
    imgs = [Image.fromarray(cv2.cvtColor(x, cv2.COLOR_BGR2RGB)) for x in (a, b)]
    x = proc(imgs, return_tensors="pt").to(dev)
    with torch.no_grad():
        out = model(**x)
    r = proc.post_process_keypoint_matching(out, [[(i.height, i.width) for i in imgs]], threshold=0.2)[0]
    k0, k1 = (r[k].cpu().numpy().astype(np.float32) for k in ("keypoints0", "keypoints1"))
    keep = np.zeros(len(k0), bool)
    if len(k0) >= 8:
        _, mask = cv2.findFundamentalMat(k0, k1, cv2.USAC_MAGSAC, 2.0, 0.999, 10000)
        if mask is not None:
            keep = mask.ravel().astype(bool)
    h = 600
    sa, sb = h / a.shape[0], h / b.shape[0]
    left, right = cv2.resize(a, None, fx=sa, fy=sa), cv2.resize(b, None, fx=sb, fy=sb)
    view = np.hstack([left, right])
    for p, q in zip(k0[keep][:80], k1[keep][:80]):
        p0, p1 = (int(p[0] * sa), int(p[1] * sa)), (int(q[0] * sb) + left.shape[1], int(q[1] * sb))
        cv2.line(view, p0, p1, (240, 214, 92), 1, cv2.LINE_AA)
    return int(keep.sum()), view


def google(lat: float, lon: float, heading: float, key: str) -> list[np.ndarray]:
    out = []
    for turn in (-35, 0, 35):
        r = requests.get("https://maps.googleapis.com/maps/api/streetview", timeout=40, params={
            "size": "640x640", "location": f"{lat},{lon}", "heading": (heading + turn) % 360, "fov": 80, "pitch": 5,
            "return_error_code": "true", "key": key})
        if r.status_code == 404:
            return out
        r.raise_for_status()
        out.append(cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR))
    return out


def mapillary(lat: float, lon: float, heading: float, token: str, limit: int = 4) -> list[np.ndarray]:
    d = 0.0012
    r = requests.get("https://graph.mapillary.com/images", timeout=40, params={
        "access_token": token, "fields": "thumb_1024_url,compass_angle", "limit": 60,
        "bbox": f"{lon - d},{lat - d / 2},{lon + d},{lat + d / 2}"})
    r.raise_for_status()
    rows = sorted(r.json().get("data") or [],
                  key=lambda x: abs((float(x.get("compass_angle") or 0) - heading + 180) % 360 - 180))
    out = []
    for x in rows[:limit]:
        got = requests.get(x["thumb_1024_url"], timeout=40)
        got.raise_for_status()
        out.append(cv2.imdecode(np.frombuffer(got.content, np.uint8), cv2.IMREAD_COLOR))
    return out


def sources() -> list[str]:
    return [n for n in ("google_streetview", "mapillary") if routing.secret(n)]


def check(case, photo: np.ndarray, places: list[dict], job=None, notes: list | None = None) -> list[dict]:
    """Per ogni candidato, la migliore immagine stradale trovata e quanti punti coincidono."""
    out = []
    for i, p in enumerate(places[:6]):
        if job is not None:
            job.update(0.94, f"comparing street-level pictures of candidate {i + 1}")
        fr = mapsearch.Frame(p["lat"], p["lon"])
        b = math.radians(p["bearing"])
        lat, lon = fr.geo(-math.sin(b) * 60, -math.cos(b) * 60)
        views: list = []
        for name, fetch in (("google_streetview", google), ("mapillary", mapillary)):
            if routing.secret(name):
                try:
                    views += [(name, v) for v in fetch(lat, lon, p["bearing"], routing.secret(name)) if v is not None]
                except requests.RequestException as e:
                    if notes is not None:
                        notes.append(f"{name}: {str(e).split('key=')[0][:160]}")
        best = None
        for name, v in views:
            n, shown = inliers(photo, v)
            if best is None or n > best[0]:
                best = (n, shown, name)
        if best:
            out.append({"candidate": i + 1, "inliers": best[0], "source": best[2],
                        "file": cm.save(case, f"street{i}.jpg", best[1], 1800)})
    return sorted(out, key=lambda x: -x["inliers"])
