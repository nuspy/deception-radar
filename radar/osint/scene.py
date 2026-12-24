"""Cosa si vede in un'immagine: ogni zona segmentata, gli oggetti utili a collocarla, le scritte.

- segmentazione semantica (Mask2Former su ADE20K): edifici, cielo, alberi, strade, neve, acqua, veicoli…
- ricerca di oggetti a parole (Grounding DINO, Apache 2.0): idranti, autobus, tram, cartelli, chiese, gru…
- un LLM con visione (facoltativo) traduce la scena in ipotesi e in vincoli da cercare sulla mappa.
"""
from __future__ import annotations

import base64
import threading

import cv2
import numpy as np

from ..llm import router, routing
from . import common as cm

SEG = "facebook/mask2former-swin-large-ade-semantic"
DET = "IDEA-Research/grounding-dino-tiny"
WANTED = ("fire hydrant", "bus", "tram", "trolleybus", "train", "traffic sign", "shop sign", "street lamp", "traffic light",
          "church", "mosque", "tower", "construction crane", "bridge", "chimney", "monument", "car", "truck", "taxi",
          "person", "coat", "uniform", "palm tree", "pine tree", "birch tree", "garage", "fence", "playground")
_models: dict = {}
_lock = threading.Lock()


def _load():
    with _lock:
        if not _models:
            import torch
            from transformers import (AutoImageProcessor, AutoModelForZeroShotObjectDetection, AutoProcessor,
                                      Mask2FormerForUniversalSegmentation)
            dev = "cuda" if torch.cuda.is_available() else "cpu"
            _models.update(
                dev=dev,
                seg_p=AutoImageProcessor.from_pretrained(SEG),
                seg=Mask2FormerForUniversalSegmentation.from_pretrained(SEG).to(dev).eval(),
                det_p=AutoProcessor.from_pretrained(DET),
                det=AutoModelForZeroShotObjectDetection.from_pretrained(DET).to(dev).eval())
    return _models


def segment(img: np.ndarray) -> np.ndarray:
    """Mappa delle classi ADE20K (una per pixel)."""
    import torch
    m = _load()
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    x = m["seg_p"](images=rgb, return_tensors="pt").to(m["dev"])
    with torch.no_grad():
        out = m["seg"](**x)
    return m["seg_p"].post_process_semantic_segmentation(out, target_sizes=[img.shape[:2]])[0].cpu().numpy()


def detect(img: np.ndarray, threshold: float = 0.28) -> list[dict]:
    """Gli oggetti cercati per nome: [{label, score, box in pixel}]."""
    import torch
    m = _load()
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    out: list[dict] = []
    for k in range(0, len(WANTED), 7):  # poche parole per volta: il testo lungo confonde il modello
        text = " ".join(f"{w}." for w in WANTED[k:k + 7])
        x = m["det_p"](images=rgb, text=text, return_tensors="pt").to(m["dev"])
        with torch.no_grad():
            res = m["det"](**x)
        r = m["det_p"].post_process_grounded_object_detection(res, x.input_ids, threshold=threshold, text_threshold=0.25,
                                                              target_sizes=[img.shape[:2]])[0]
        for s, label, box in zip(r["scores"], r.get("text_labels", r["labels"]), r["boxes"]):
            out.append({"label": str(label), "score": float(s), "box": [float(v) for v in box]})
    from .ocr import _iou
    kept: list[dict] = []
    for d in sorted(out, key=lambda d: -d["score"]):
        if d["label"] and not any(_iou(d["box"], o["box"]) > 0.6 for o in kept):
            kept.append(d)
    return kept[:60]


def analyse(case, img: np.ndarray, mid: str, k: int) -> dict:
    """Inventario di un'immagine: parti segmentate (con quanto spazio occupano), oggetti, immagine colorata."""
    seg = segment(img)
    names = _load()["seg"].config.id2label
    colors = np.random.default_rng(11).integers(40, 235, (len(names), 3), np.uint8)
    paint = (0.45 * img + 0.55 * colors[seg]).astype(np.uint8)
    parts = []
    for c in np.unique(seg):
        share = float((seg == c).mean())
        if share < 0.006:
            continue
        ys, xs = np.nonzero(seg == c)
        name = str(names[int(c)]).split(",")[0]
        parts.append({"label": name, "share": share})
        cv2.putText(paint, name, (int(np.median(xs)) - 30, int(np.median(ys))), cv2.FONT_HERSHEY_SIMPLEX,
                    max(0.45, img.shape[1] / 2200), (255, 255, 255), 2, cv2.LINE_AA)
    objects = detect(img)
    boxed = img.copy()
    for o in objects:
        x0, y0, x1, y1 = (int(v) for v in o["box"])
        cv2.rectangle(boxed, (x0, y0), (x1, y1), (240, 214, 92), 2)
        cv2.putText(boxed, o["label"], (x0, max(14, y0 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (240, 214, 92), 1, cv2.LINE_AA)
    return {"media": mid, "parts": sorted(parts, key=lambda p: -p["share"]), "objects": objects,
            "images": [{"file": cm.save(case, f"seg{k}.jpg", paint), "caption": "Every area of the picture, segmented"},
                       {"file": cm.save(case, f"obj{k}.jpg", boxed), "caption": "Objects that can help place it"}]}


def inventory(found: list[dict]) -> dict:
    """Riassunto su più immagini: parti e oggetti con il loro peso."""
    parts: dict = {}
    objects: dict = {}
    for f in found:
        for p in f["parts"]:
            parts[p["label"]] = max(parts.get(p["label"], 0), p["share"])
        here: dict = {}
        for o in f["objects"]:
            here[o["label"]] = here.get(o["label"], 0) + 1
        for label, n in here.items():
            objects[label] = max(objects.get(label, 0), n)
    return {"parts": sorted(parts.items(), key=lambda x: -x[1]), "objects": sorted(objects.items(), key=lambda x: -x[1])}


SYS = (
    "You are an expert at geolocating photographs for open-source verification. From the pictures, the measured inventory, "
    "the writings and the investigator's notes, describe where this could be: architecture, building series, vehicles and "
    "transit liveries, road markings and signs, script and language, vegetation, clothing, terrain. Then turn what is seen "
    "into a map query: one anchor feature near the camera and the features that appear beyond it, with rough distances in "
    "metres from the anchor along the viewing direction. Use only these kinds: {kinds}. Never identify or locate a person: "
    "the subject is the place. Reply with JSON only: "
    '{{"hypotheses":[{{"place":"","confidence":0.0,"supports":[""],"against":[""]}}],"area_name":"","anchor":"school",'
    '"features":[{{"kind":"wide_road","min":100,"max":500,"weight":1}}],"questions":[""]}}'
)


def ask_model(stills: list[np.ndarray], context: str, kinds: list[str], job) -> dict | None:
    """Ipotesi e vincoli dal modello con visione (i volti sono sfocati prima di mandare le immagini)."""
    if not router.configured("geolocalizzazione"):
        return None
    from .reverse import blur_faces
    system = SYS.format(kinds=", ".join(kinds))
    if routing.route("geolocalizzazione").get("mode") == "harness":
        text, _ = router.complete("geolocalizzazione", system, context, max_tokens=2000, cancel=job.cancel)
    else:
        imgs = []
        for f in stills[:4]:
            f = blur_faces(f)
            s = min(1.0, 1280 / max(f.shape[:2]))
            _, buf = cv2.imencode(".jpg", cv2.resize(f, None, fx=s, fy=s), [cv2.IMWRITE_JPEG_QUALITY, 85])
            imgs.append(base64.b64encode(buf.tobytes()).decode("ascii"))
        text, _ = router.complete_vision("geolocalizzazione", system, context, imgs, max_tokens=2000)
    return router.parse_json(text)
