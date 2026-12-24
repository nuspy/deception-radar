"""La ricerca del luogo fatta da sola: schiarire, segmentare il paesaggio, trovare riferimenti e scritte, far
decidere a un LLM (solo testo) che cosa cercare, cercarlo sulla mappa. La conferma è con le immagini stradali."""
from __future__ import annotations

import cv2
import numpy as np

from ..config import ASSETS
from . import common as cm
from . import mapsearch, scene
from ..llm import router

FUNC = "geolocalizzazione"
LANDSCAPE = ("water", "sea", "river", "lake", "road", "sidewalk", "earth", "grass", "field", "tree", "building", "mountain",
             "bridge", "railway", "snow", "sky", "fence", "tower")


def enhance(img: np.ndarray) -> np.ndarray:
    """Più chiara e più leggibile, senza inventare: curva sui toni, contrasto locale, un filo di nitidezza."""
    lab = cv2.cvtColor(cv2.fastNlMeansDenoisingColored(img, None, 3, 3, 5, 15), cv2.COLOR_BGR2LAB)
    l = lab[:, :, 0].astype(np.float32) / 255
    if l.mean() < 0.45:
        l = l ** 0.65
    lab[:, :, 0] = cv2.createCLAHE(2.2, (8, 8)).apply((l * 255).astype(np.uint8))
    out = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
    return cv2.addWeighted(out, 1.35, cv2.GaussianBlur(out, (0, 0), 1.6), -0.35, 0)


def zones(img: np.ndarray) -> list[tuple[str, np.ndarray, int, int, float]]:
    """(nome, ritaglio ingrandito, x0, y0, scala): l'intero, e le fasce lontana, media e vicina."""
    h, w = img.shape[:2]
    out = [("whole", img, 0, 0, 1.0)]
    for label, a, b in (("far", 0.0, 0.36), ("middle", 0.24, 0.62), ("near", 0.55, 1.0)):
        for i, (x0, x1) in enumerate(((0, int(0.56 * w)), (int(0.44 * w), w))):
            crop = img[int(a * h):int(b * h), x0:x1]
            s = min(3.0, 1400 / max(crop.shape[:2]))
            out.append((f"{label} {'left' if i == 0 else 'right'}", cv2.resize(crop, None, fx=s, fy=s,
                        interpolation=cv2.INTER_CUBIC), x0, int(a * h), s))
    return out


def references(img: np.ndarray, job=None) -> tuple[list[dict], list[dict]]:
    """Oggetti di riferimento trovati nei vari ingrandimenti (in pixel dell'immagine) e parti di paesaggio."""
    refs: list[dict] = []
    parts: dict = {}
    zs = zones(img)
    for k, (label, z, x0, y0, s) in enumerate(zs):
        if job is not None:
            job.update(0.45 + 0.08 * k / len(zs), f"looking for landscape and landmarks: {label}")
        seg = scene.segment(z)
        names = scene._load()["seg"].config.id2label
        for c in np.unique(seg):
            name = str(names[int(c)]).split(",")[0]
            share = float((seg == c).mean())
            if name in LANDSCAPE and name != "sky" and share > 0.03:
                ys, xs = np.nonzero(seg == c)
                bx = [x0 + xs.min() / s, y0 + ys.min() / s, x0 + xs.max() / s, y0 + ys.max() / s]
                key = (name, label.split()[0])
                if key not in parts or share > parts[key]["share"]:
                    parts[key] = {"label": name, "zone": label, "share": share, "box": bx}
        for o in scene.detect(z):
            b = o["box"]
            box = [x0 + b[0] / s, y0 + b[1] / s, x0 + b[2] / s, y0 + b[3] / s]
            if o["label"] in ("car", "person", "street lamp", "car taxi") or (box[3] - box[1]) > 0.6 * img.shape[0]:
                continue
            refs.append({"label": o["label"], "score": o["score"], "box": box, "zone": label})
    from .ocr import _iou
    kept: list[dict] = []
    for r in sorted(refs, key=lambda r: -r["score"]):
        if not any(_iou(r["box"], q["box"]) > 0.3 for q in kept):
            kept.append(r)
    return kept[:14], sorted(parts.values(), key=lambda p: -p["share"])[:12]


def marked(img: np.ndarray, refs: list[dict]) -> np.ndarray:
    out = img.copy()
    t = max(2, img.shape[1] // 500)
    for i, r in enumerate(refs):
        x0, y0, x1, y1 = (int(v) for v in r["box"])
        cv2.rectangle(out, (x0, y0), (x1, y1), (40, 220, 255), t)
        cv2.putText(out, str(i + 1), (x0, max(20, y0 - 5)), cv2.FONT_HERSHEY_SIMPLEX, img.shape[1] / 1500, (40, 220, 255), t,
                    cv2.LINE_AA)
    return out


def guide() -> str:
    return (ASSETS / "geoguide.md").read_text(encoding="utf-8")


PLAN = ('No picture is given to you: you get what detectors and segmentation measured on it. Positions are in percent of '
        'the picture (x from the left, y from the top; lower y usually means farther away).\n'
        'The investigator says: %s\nObjects: %s\nLandscape areas: %s\nWritings read: %s\n'
        'Also list in "clues" every item that can be looked up in a map database: chain or shop names, transit line numbers, '
        'readable names of places or streets, fire hydrant type: '
        '"clues":[{"kind":"brand|transit_line|name|street|hydrant","value":"","route":"bus|tram|trolleybus"}]. '
        'Reply with JSON only: {"layers":["from near to far"],"anchor":"one of %s",'
        '"features":[{"kind":"one of %s","min":0,"max":0,"weight":1,"why":""}],"area_names":["district, city"],'
        '"hypotheses":[{"place":"","confidence":0.0,"supports":[""],"against":[""]}],"doubts":[""],"clues":[]}. '
        'Features are what lies beyond the anchor in the viewing direction, distances in metres from the anchor; '
        'weight 2 = certainly there, 1 = likely, 0.5 = perhaps. Do not invent what was not measured.')


def _features(raw) -> list[dict]:
    out = []
    for f in raw or []:
        try:
            if f.get("kind") in mapsearch.KINDS and float(f["max"]) > float(f["min"]) >= 0:
                out.append({"kind": f["kind"], "min": float(f["min"]), "max": min(4000.0, float(f["max"])),
                            "weight": max(0.25, min(2.0, float(f.get("weight") or 1))), "why": str(f.get("why", ""))[:160]})
        except (TypeError, ValueError, KeyError):
            continue
    return out[:8]


def understand(case, img: np.ndarray, area: str, said: list[str], job) -> dict:
    """Schiarire, segmentare, cercare i riferimenti e le scritte; poi un LLM decide che cosa cercare."""
    bright = enhance(img)
    refs, parts = references(bright, job)
    from .ocr import texts_in
    writings = sorted({h["text"] for h in texts_in(bright) if h["conf"] > 0.8 and len(h["text"]) > 2})
    out: dict = {"images": [{"file": cm.save(case, "enhanced.jpg", bright), "caption": "The picture brightened and sharpened"},
                            {"file": cm.save(case, "references.jpg", marked(bright, refs)),
                             "caption": "Reference objects found, numbered"}], "model": router.describe(FUNC).get("label", "?"),
                 "references": refs, "bright": bright}
    h, w = img.shape[:2]
    where = lambda b: f"x {int(100 * (b[0] + b[2]) / 2 / w)}%, y {int(100 * (b[1] + b[3]) / 2 / h)}%"  # noqa: E731
    objects_ = [f"{i + 1}. {r['label']} at {where(r['box'])}" for i, r in enumerate(refs)]
    areas = [f"{p['label']} at {where(p['box'])}" for p in parts]
    job.update(0.57, "the model decides what to search")
    kinds = ", ".join(mapsearch.KINDS)
    prompt = PLAN % ("; ".join(said) or "(nothing)", objects_, areas, writings or "(none)", kinds, kinds)
    if area:
        prompt += f"\nArea suspected by the investigator: {area}"
    text, _ = router.complete(FUNC, guide(), prompt, max_tokens=2200, cancel=job.cancel)
    d = router.parse_json(text)
    out.update(layers=[str(x) for x in d.get("layers") or []][:10], anchor=d.get("anchor"),
               features=_features(d.get("features")), area_names=[str(x) for x in d.get("area_names") or []][:3],
               hypotheses=d.get("hypotheses") or [], clues=d.get("clues") or [],
               doubts=[str(x) for x in d.get("doubts") or []][:6])
    return out


def panorama_links(lat: float, lon: float, bearing: float) -> list[dict]:
    """La street view dalla parte di chi scatta, rivolta come la foto."""
    fr = mapsearch.Frame(lat, lon)
    b = np.radians(bearing)
    plat, plon = fr.geo(-np.sin(b) * 70, -np.cos(b) * 70)
    return [{"label": "Yandex street view", "url": f"https://yandex.com/maps/?ll={plon:.6f}%2C{plat:.6f}&z=18&l=stv%2Csta"
             f"&panorama%5Bpoint%5D={plon:.6f}%2C{plat:.6f}&panorama%5Bdirection%5D={bearing:.0f}%2C0"},
            {"label": "Google Street View", "url": f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint="
             f"{plat:.6f},{plon:.6f}&heading={bearing:.0f}"}]
