"""Fotogrammi, cartelli e targhe.

Testi: RapidOCR (PP-OCR in ONNX). Targhe: gli stessi due modelli di NeBuntesd (rilevatore YOLOv9-t di
open-image-models e lettore fast-plate-ocr, MIT) con il voto tra fotogrammi: una targa conta quando lo
stesso testo esce più volte.
"""
from __future__ import annotations

import math
import re
import threading
from collections import defaultdict

import cv2
import numpy as np

from ..config import MODELS_DIR
from . import common as cm
from .cases import kind_of

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ_"
_lock = threading.Lock()
_models: dict = {}


def _load():
    with _lock:
        if not _models:
            import onnxruntime as ort
            from rapidocr_onnxruntime import RapidOCR
            det = MODELS_DIR / "yolo_v9_t_384_license_plates_end2end.onnx"
            rec = MODELS_DIR / "cct_xs_v2_global.onnx"
            if not det.is_file() or not rec.is_file():
                raise RuntimeError("plate models missing: run python tools/download_models.py")
            prov = ["CPUExecutionProvider"]
            _models.update(det=ort.InferenceSession(str(det), providers=prov),
                           rec=ort.InferenceSession(str(rec), providers=prov), text=RapidOCR())
    return _models


def detect_plates(img: np.ndarray, threshold: float = 0.25) -> list[list[float]]:
    """Riquadri [x0, y0, x1, y1, punteggio] in pixel."""
    m = _load()
    h, w = img.shape[:2]
    r = min(384 / w, 384 / h)
    nw, nh = max(1, round(w * r)), max(1, round(h * r))
    canvas = np.full((384, 384, 3), 114, np.uint8)
    left, top = (384 - nw) // 2, (384 - nh) // 2
    canvas[top:top + nh, left:left + nw] = cv2.resize(img, (nw, nh))
    t = canvas[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255
    out = m["det"].run(None, {m["det"].get_inputs()[0].name: t})[0]
    boxes = []
    for row in out:
        if row[6] < threshold:
            continue
        x0, y0, x1, y1 = (row[1] - left) / r, (row[2] - top) / r, (row[3] - left) / r, (row[4] - top) / r
        if x1 - x0 >= 8 and y1 - y0 >= 4:
            boxes.append([max(0.0, float(x0)), max(0.0, float(y0)), min(float(w), float(x1)),
                          min(float(h), float(y1)), float(row[6])])
    return boxes


def read_plate(img: np.ndarray) -> tuple[str, float]:
    m = _load()
    data = cv2.cvtColor(cv2.resize(img, (128, 64)), cv2.COLOR_BGR2RGB)[None]
    probs = m["rec"].run(None, {m["rec"].get_inputs()[0].name: data.astype(np.uint8)})[0]
    probs = probs.reshape(-1, len(ALPHABET))
    text, logs = "", []
    for row in probs:
        i = int(np.argmax(row))
        if ALPHABET[i] != "_":
            text += ALPHABET[i]
            logs.append(math.log(max(1e-6, min(1.0, float(row[i])))))
    return text, (math.exp(sum(logs) / len(logs)) if logs else 0.0)


def plates_in(img: np.ndarray) -> list[dict]:
    """Targhe di un'immagine, con due margini di ritaglio provati per ciascuna (come in NeBuntesd)."""
    boxes = detect_plates(img)
    if not any(b[4] >= 0.3 for b in boxes):  # targhe lontane: il centro ingrandito
        h, w = img.shape[:2]
        x, y = int(0.2 * w), int(0.25 * h)
        boxes += [[b[0] + x, b[1] + y, b[2] + x, b[3] + y, b[4]]
                  for b in detect_plates(img[y:y + h // 2, x:x + int(0.6 * w)])]
    out: list[dict] = []
    for b in sorted(boxes, key=lambda b: -b[4])[:5]:
        best = ("", 0.0)
        for pad in (0.05, 0.15):
            px, py = pad * (b[2] - b[0]), pad * (b[3] - b[1])
            c = img[max(0, int(b[1] - py)):int(b[3] + py), max(0, int(b[0] - px)):int(b[2] + px)]
            if c.size:
                r = read_plate(c)
                if r[0] and r[1] > best[1]:
                    best = r
        if len(best[0]) >= 3 and best[1] >= 0.45 and not any(_iou(b, o["box"]) > 0.4 for o in out):
            out.append({"box": b[:4], "text": best[0], "conf": best[1]})
    return out


def texts_in(img: np.ndarray) -> list[dict]:
    res, _ = _load()["text"](img)
    out = []
    for quad, text, conf in res or []:
        q = np.array(quad, np.float32)
        text = text.strip()
        if float(conf) < 0.6 or len(text) < 2:
            continue
        out.append({"box": [float(q[:, 0].min()), float(q[:, 1].min()), float(q[:, 0].max()), float(q[:, 1].max())],
                    "quad": q, "text": text, "conf": float(conf)})
    return out


def plate_near(img: np.ndarray, box) -> dict | None:
    """Una scritta che ha l'aria di una targa: il rilevatore la riguarda da vicino (da lontano la perde)."""
    w, h = box[2] - box[0], box[3] - box[1]
    x0, y0 = max(0, int(box[0] - 0.8 * w)), max(0, int(box[1] - 2 * h))
    near = img[y0:int(box[3] + 2 * h), x0:int(box[2] + 0.8 * w)]
    if near.size == 0:
        return None
    for p in plates_in(near):
        b = [p["box"][0] + x0, p["box"][1] + y0, p["box"][2] + x0, p["box"][3] + y0]
        if _iou(b, box) > 0.3:
            return {**p, "box": b}
    return None


def looks_like_plate(text: str) -> bool:
    k = _key(text)
    return 4 <= len(k) <= 10 and any(c.isdigit() for c in k) and any(c.isalpha() for c in k)


def rectify(img: np.ndarray, quad: np.ndarray) -> np.ndarray:
    """Il cartello visto di fronte, dal quadrilatero trovato dall'OCR."""
    w = int(max(np.linalg.norm(quad[0] - quad[1]), np.linalg.norm(quad[2] - quad[3])))
    h = int(max(np.linalg.norm(quad[0] - quad[3]), np.linalg.norm(quad[1] - quad[2])))
    w, h = max(w, 8), max(h, 8)
    dst = np.array([[0, 0], [w, 0], [w, h], [0, h]], np.float32)
    out = cv2.warpPerspective(img, cv2.getPerspectiveTransform(quad.astype(np.float32), dst), (w, h))
    s = max(1.0, 96 / h)
    return cv2.resize(out, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)


def _iou(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    i = w * h
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i)


def _key(text: str) -> str:
    return re.sub(r"[^\w]", "", text.upper())


def run(case, job) -> dict:
    files = case.inputs("video", "image")
    if not files:
        raise RuntimeError("add a video or a photo")
    opt = case.meta.get("options", {})
    every = float(opt.get("every") or 0.5)
    want_text, want_plates = opt.get("texts", True), opt.get("plates", True)
    job.update(0.0, "loading the readers")
    _load()
    media, hits, overlays, images = [], [], {}, []
    for k, (name, p) in enumerate(files):
        mid = f"m{k}"
        media.append(case.media(mid, name, p))
        overlays[mid] = []
        source = [(0.0, cm.imread(p))] if kind_of(p) == "image" else \
            cm.frames(p, every=every, job=job, span=(k / len(files), (k + 1) / len(files) * 0.95))
        prev = None
        kept = 0
        for t, img in source:
            job.update(message=f"reading {name} at {cm.mmss(t)}")
            small = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (64, 36)).astype(np.float32)
            if kind_of(p) == "video" and (prev is None or np.abs(small - prev).mean() > 18) and kept < 40:
                images.append({"file": cm.save(case, f"{mid}_frame{kept:02d}.jpg", img, 960),
                               "caption": f"{name} · new view at {cm.mmss(t)}", "t": round(t, 2), "media": mid})
                kept += 1
            prev = small
            found = []
            if want_plates:
                found += [{**h, "kind": "plate", "crop": cm.crop(img, h["box"], 0.08)} for h in plates_in(img)]
            if want_text:
                for h in texts_in(img):
                    if any(_iou(h["box"], f["box"]) > 0.3 for f in found):
                        continue
                    plate = plate_near(img, h["box"]) if want_plates and looks_like_plate(h["text"]) else None
                    if plate:
                        found.append({**plate, "kind": "plate", "crop": cm.crop(img, plate["box"], 0.08)})
                        continue
                    found.append({**h, "kind": "text", "crop": rectify(img, h["quad"])})
            for h in found:
                nb = cm.norm_box(h["box"], img)
                hits.append({"media": mid, "t": t, "box": nb, "text": h["text"], "conf": h["conf"],
                             "kind": h["kind"], "crop": h["crop"]})
                overlays[mid].append({"t": round(t, 2), "t1": round(t + every, 2), "box": nb, "label": h["text"],
                                      "tone": "warn" if h["kind"] == "plate" else "ok"})
    # voto tra fotogrammi: stesso testo nello stesso file (le targhe che differiscono di un segno si uniscono)
    groups: dict = defaultdict(list)
    for h in hits:
        key = (h["media"], h["kind"], _key(h["text"]))
        if h["kind"] == "plate":
            for g in groups:
                if g[:2] == key[:2] and len(g[2]) == len(key[2]) and sum(a != b for a, b in zip(g[2], key[2])) == 1:
                    key = g
                    break
        groups[key].append(h)
    items = []
    video_media = {m["id"] for m in media if m["kind"] == "video"}
    for (mid, kind, _), g in groups.items():
        best = max(g, key=lambda h: h["conf"])
        votes: dict = defaultdict(float)
        for h in g:
            votes[h["text"]] += h["conf"]
        text = max(votes, key=votes.get)
        conf = sum(h["conf"] for h in g) / len(g)
        confirmed = mid not in video_media or len(g) >= 3 or (len(g) >= 2 and conf >= 0.9)
        if not confirmed and conf < 0.85:
            continue
        i = len(items)
        items.append({"id": i, "media": mid, "t": round(min(h["t"] for h in g), 2),
                      "t1": round(max(h["t"] for h in g) + every, 2),
                      "title": ("Plate " if kind == "plate" else "") + text, "kind": kind,
                      "text": f"{len(g)} reading(s), confidence {conf:.0%}" + ("" if confirmed else " · seen once, check it"),
                      "tone": ("warn" if kind == "plate" else "ok") if confirmed else "info",
                      "box": best["box"], "image": cm.save(case, f"hit{i:03d}.jpg", best["crop"], 640)})
    items.sort(key=lambda x: (x["media"], x["t"]))
    for i, x in enumerate(items):
        x["id"] = i
    np_, nt = sum(x["kind"] == "plate" for x in items), sum(x["kind"] == "text" for x in items)
    signals = [cm.signal("Number plates", str(np_), min(1, np_ / 5), "warn" if np_ else "info",
                         "the plate format hints at the country; no owner lookup is made"),
               cm.signal("Signs and writings", str(nt), min(1, nt / 20), "ok" if nt else "info"),
               cm.signal("Distinct views", str(len(images)), min(1, len(images) / 40))]
    res = cm.result("ocr", f"{np_ + nt} READINGS" if items else "NOTHING READ", "ok" if items else "info",
                    "Texts and plates, each confirmed on more than one frame when the source is a video.",
                    signals=signals, media=media, items=items, overlays=overlays, images=images)
    if items:
        dur = max((x["t1"] for x in items), default=1) or 1
        sc = cm.scene("Readings in space and time",
                      "Each reading sits where it was seen in the frame; depth is time. Drag to turn.", yaw=-35, pitch=18)
        for z in (-1.2, 1.2):
            sc["lines"].append({"pts": [[-1.6, -0.9, z], [1.6, -0.9, z], [1.6, 0.9, z], [-1.6, 0.9, z], [-1.6, -0.9, z]],
                                "color": "#1D3A54", "width": 1})
        sc["lines"].append({"pts": [[-1.6, -0.9, -1.2], [-1.6, -0.9, 1.2]], "color": "#5CD6F0", "width": 2})
        for x in items[:60]:
            x0, y0, x1, y1 = x["box"]
            z = 1.2 - 2.4 * (x["t"] / dur)
            pts = [[(u - 0.5) * 3.2, (0.5 - v) * 1.8, z] for u, v in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
            sc["quads"].append({"pts": pts, "image": x["image"], "label": x["title"]})
        res["scenes"].append(sc)
    return res
