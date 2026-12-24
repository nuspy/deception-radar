"""La ricerca del luogo fatta da sola, nell'ordine di un analista.

1. Schiarire l'immagine (notte, foschia) e guardare anche a pezzi ingranditi: le cose lontane sono piccole.
2. Segmentare prima il paesaggio (acqua, strade, campi, alberi, edifici), poi cercare i punti di riferimento.
3. Far guardare ogni pezzo da vicino al modello: che cos'è, quanto è lontano, quanto è raro.
4. Il modello, seguendo le regole di `assets/geoguide.md`, sceglie il punto di partenza e ciò che sta oltre.
5. Ricerca sulla mappa; il modello confronta la foto con le piante dei candidati e, se serve, corregge.
6. L'ultima parola è della persona, con la street view (collegamenti pronti, o una sua schermata da confrontare).
"""
from __future__ import annotations

import cv2
import numpy as np

from ..config import ASSETS
from . import common as cm
from . import mapsearch, scene, vlm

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


LOOK = ('Each extra picture is an enlarged crop of one numbered reference of the first picture. Say what each one really is. '
        'Reply with JSON only: {"references":[{"n":1,"what":"","kind":"one of %s or other","distance_m":[0,0],'
        '"distinctive":0.0,"reliable":true}]}')
PLAN = ('Also list in "clues" every item that can be looked up in a map database: chain or shop names, transit line '
        'numbers, readable names of places or streets, fire hydrant type: '
        '"clues":[{"kind":"brand|transit_line|name|street|hydrant","value":"","route":"bus|tram|trolleybus"}]. '
        'First look at the whole picture (brightened) and at its far half enlarged. The detector and the segmentation '
        'found these, numbered on the picture, but they miss things, especially far away: trust your eyes, add what is '
        'missing (water, large roads, open land, rows of garages or sheds, rails). The investigator says: %s\n'
        'Detections: %s\nLandscape areas: %s\n'
        'Reply with JSON only: {"layers":["from near to far, what you see"],"anchor":"one of %s",'
        '"features":[{"kind":"one of %s","min":0,"max":0,"weight":1,"why":""}],"area_names":["district, city"],'
        '"hypotheses":[{"place":"","confidence":0.0,"supports":[""],"against":[""]}],"doubts":[""]}. '
        'Features are what lies beyond the anchor in the viewing direction, distances in metres from the anchor; '
        'weight 2 = certainly visible, 1 = visible, 0.5 = perhaps.')
CHECK = ('The first picture is the photo to place. The others are map plans of candidate places, in this order: %s. In each '
         'plan the viewing direction is UP; the yellow dot at the bottom is the anchor, the red circle where the camera '
         'would be; blue water, grey roads (wide = highway), pink rows garages, light blocks buildings, green open land, '
         'green dot church. Which plan agrees with the photo layer by layer (order, distances, sides left and right)? '
         'Reply with JSON only: {"ranking":[{"candidate":1,"agreement":0.0,"agrees":[""],"disagrees":[""]}],'
         '"verdict":"","revise":{"features":[]}}. Leave revise.features empty unless the constraints were clearly wrong.')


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


def understand(case, img: np.ndarray, area: str, notes: list[str], job) -> dict:
    """Passi 1-4: schiarire, segmentare, guardare da vicino, decidere che cosa cercare."""
    bright = enhance(img)
    refs, parts = references(bright, job)
    out: dict = {"images": [{"file": cm.save(case, "enhanced.jpg", bright), "caption": "The picture brightened and sharpened"},
                            {"file": cm.save(case, "references.jpg", marked(bright, refs)),
                             "caption": "Reference objects found, numbered"}], "model": vlm.name()}
    kinds = ", ".join(mapsearch.KINDS)
    if refs:
        job.update(0.54, "the model looks at each reference up close")
        crops = []
        for r in refs[:8]:
            c = cm.crop(bright, r["box"], 0.35)
            s = min(6.0, 448 / max(1, max(c.shape[:2])))
            crops.append(cv2.resize(c, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC))
        d = vlm.ask(guide(), LOOK % kinds, [marked(bright, refs[:8]), *crops], job, 1400)
        out["looked"] = d.get("references") or []
    job.update(0.57, "the model reads the scene and decides what to search")
    far = bright[: int(0.5 * bright.shape[0])]
    detections = [{"n": i + 1, "label": r["label"], "zone": r["zone"]} for i, r in enumerate(refs)]
    prompt = PLAN % ("; ".join(notes) or "(nothing)", out.get("looked") or detections,
                     [f"{p['label']} ({p['zone']})" for p in parts], kinds, kinds)
    d = vlm.ask(guide(), prompt + (f"\nArea suspected by the investigator: {area}" if area else ""),
                [marked(bright, refs), cv2.resize(far, None, fx=1.6, fy=1.6, interpolation=cv2.INTER_CUBIC)], job, 2200)
    out.update(layers=[str(x) for x in d.get("layers") or []][:10], anchor=d.get("anchor"),
               features=_features(d.get("features")), area_names=[str(x) for x in d.get("area_names") or []][:3],
               hypotheses=d.get("hypotheses") or [], clues=d.get("clues") or [], doubts=[str(x) for x in d.get("doubts") or []][:6], bright=bright)
    return out


def verify(img: np.ndarray, plans: list[np.ndarray], places: list[dict], job) -> dict:
    """Passo 5: la foto contro le piante dei candidati."""
    names = ", ".join(f"candidate {i + 1} = {p['name'] or 'unnamed'} ({p['score']:.0%})" for i, p in enumerate(places))
    return vlm.ask(guide(), CHECK % names, [img, *plans], job, 1600)


def panorama_links(lat: float, lon: float, bearing: float) -> list[dict]:
    """La street view dalla parte di chi scatta, rivolta come la foto."""
    fr = mapsearch.Frame(lat, lon)
    b = np.radians(bearing)
    plat, plon = fr.geo(-np.sin(b) * 70, -np.cos(b) * 70)
    return [{"label": "Yandex street view", "url": f"https://yandex.com/maps/?ll={plon:.6f}%2C{plat:.6f}&z=18&l=stv%2Csta"
             f"&panorama%5Bpoint%5D={plon:.6f}%2C{plat:.6f}&panorama%5Bdirection%5D={bearing:.0f}%2C0"},
            {"label": "Google Street View", "url": f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint="
             f"{plat:.6f},{plon:.6f}&heading={bearing:.0f}"}]


COMPARE = ('The first picture is the photo to place (maybe at night). The others are street-level pictures of the candidate '
           'place. Is it the same place? Compare structure only: number of floors, rhythm of windows, ends of the building, '
           'roof, fences, paths, lamp posts. Colours change with light and season. Reply with JSON only: '
           '{"same_place":0.0,"matches":[""],"differences":[""],"verdict":""}')


def compare(img: np.ndarray, references_: list[np.ndarray], job) -> dict:
    return vlm.ask(guide(), COMPARE, [img, *references_[:3]], job, 900)
