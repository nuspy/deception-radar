"""Provenienza di un'immagine o di un video: fotogrammi chiave, impronte percettive, confronto con il
materiale già sul PC e i motori di ricerca inversa da aprire a mano.

I volti nei fotogrammi da cercare sono sfocati (si può togliere): la ricerca serve a trovare da dove
viene la scena, non a dare un nome a chi c'è.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from ..config import DATA_DIR
from . import common as cm
from .cases import Case, kind_of, root

ENGINES = [("Google Lens", "https://lens.google.com/"), ("Yandex Images", "https://yandex.com/images/"),
           ("TinEye", "https://tineye.com/"), ("Bing Visual Search", "https://www.bing.com/visualsearch")]


def phash(img: np.ndarray) -> int:
    g = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    d = cv2.dct(g)[:8, :8].reshape(-1)
    bits = d > np.median(d[1:])
    return int("".join("1" if b else "0" for b in bits), 2)


def distance(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def keyframes(path, job=None, span=(0.0, 1.0), limit: int = 24) -> list[tuple[float, np.ndarray]]:
    """Un fotogramma per ogni vista nuova, il più nitido dei primi istanti."""
    out: list[tuple[float, np.ndarray, int, float]] = []
    for t, img in cm.frames(path, every=0.4, max_side=1280, job=job, span=span):
        h = phash(img)
        sharp = float(cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
        if not out or all(distance(h, o[2]) > 12 for o in out):
            if len(out) >= limit:
                break
            out.append((t, img, h, sharp))
        elif distance(h, out[-1][2]) <= 6 and t - out[-1][0] < 1.5 and sharp > out[-1][3]:
            out[-1] = (t, img, h, sharp)
    return [(t, img) for t, img, _, _ in out]


def blur_faces(img: np.ndarray) -> np.ndarray:
    out = img.copy()
    for f in cm.faces_in(img, embed=False, min_size=12):
        x0, y0, x1, y1 = (int(v) for v in f["box"])
        roi = out[y0:y1, x0:x1]
        if roi.size:
            k = max(9, (x1 - x0) // 2) | 1
            out[y0:y1, x0:x1] = cv2.GaussianBlur(roi, (k, k), 0)
    return out


def _verify(a: np.ndarray, b: np.ndarray):
    """Allinea `b` su `a` con ORB: (punti coerenti, immagine allineata o None)."""
    orb = cv2.ORB_create(3000)
    ka, da = orb.detectAndCompute(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), None)
    kb, db = orb.detectAndCompute(cv2.cvtColor(b, cv2.COLOR_BGR2GRAY), None)
    if da is None or db is None or len(ka) < 8 or len(kb) < 8:
        return 0, None
    m = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(db, da)
    if len(m) < 8:
        return 0, None
    src = np.float32([kb[x.queryIdx].pt for x in m]).reshape(-1, 1, 2)
    dst = np.float32([ka[x.trainIdx].pt for x in m]).reshape(-1, 1, 2)
    H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 4.0)
    if H is None or int(mask.sum()) < 15:
        return int(mask.sum()) if mask is not None else 0, None
    return int(mask.sum()), cv2.warpPerspective(b, H, (a.shape[1], a.shape[0]))


def _sparse(path):
    """Solo i fotogrammi chiave del video (senza decodificare gli altri): per le impronte basta."""
    import av
    with av.open(str(path)) as c:
        s = c.streams.video[0]
        s.codec_context.skip_frame = "NONKEY"
        base = c.start_time / av.time_base if c.start_time else 0.0
        last = -9.0
        for f in c.decode(s):
            if f.time is None or f.time - base - last < 2.0:
                continue
            last = f.time - base
            yield max(0.0, last), f.to_ndarray(format="bgr24")


def _library(case, job) -> list[tuple[str, int, str]]:
    """Impronte del materiale già sul PC (sessioni del radar e altri casi): (descrizione, impronta, percorso)."""
    sources = []
    for d in sorted(DATA_DIR.iterdir()) if DATA_DIR.is_dir() else []:
        if d.is_dir() and (d / "original.mp4").is_file():
            sources.append((f"radar session {d.name}", d / "original.mp4", d / "phash.json"))
    for d in root().iterdir():
        if d.is_dir() and d.name != case.id:
            for i, (name, p) in enumerate(Case(d.name).inputs("image", "video")):
                sources.append((f"case {d.name}: {name}", p, d / f"phash{i}.json"))
    out = []
    for k, (label, p, cache) in enumerate(sources):
        job.update(0.5 + 0.4 * k / max(1, len(sources)), "comparing with the material on this PC")
        try:
            if cache.is_file():
                rows = json.loads(cache.read_text(encoding="utf-8"))
            else:
                if kind_of(p) == "image":
                    rows = [[0.0, str(phash(cm.imread(p)))]]
                else:
                    rows = [[round(t, 1), str(phash(img))] for t, img in _sparse(p)]
                cache.write_text(json.dumps(rows), encoding="utf-8")
        except Exception:  # noqa: BLE001 - un file rovinato non ferma il confronto
            continue
        out += [(f"{label} at {cm.mmss(t)}", int(h), str(p)) for t, h in rows]
    return out


def _still(path: str, label: str) -> np.ndarray | None:
    p = Path(path)
    if kind_of(p) == "image":
        return cm.imread(p)
    m, s = label.rsplit(" at ", 1)[1].split(":")
    want = int(m) * 60 + float(s)
    import av
    with av.open(str(p)) as c:
        s = c.streams.video[0]
        c.seek(int(max(0.0, want - 0.1) / s.time_base), stream=s, backward=True)
        for f in c.decode(s):
            if f.time is not None and f.time >= want - 0.1:
                return f.to_ndarray(format="bgr24")
    return None


def run(case, job) -> dict:
    files = case.inputs("image", "video")
    if not files:
        raise RuntimeError("add a photo or a video")
    blur = case.meta.get("options", {}).get("blur_faces", True)
    media, items, images, frames = [], [], [], []
    for k, (name, p) in enumerate(files):
        mid = f"m{k}"
        media.append(case.media(mid, name, p))
        kf = [(0.0, cm.imread(p))] if kind_of(p) == "image" else keyframes(p, job, (0.0, 0.4))
        for t, img in kf:
            n = len(frames)
            frames.append({"media": mid, "name": name, "t": t, "img": img, "hash": phash(img), "kind": kind_of(p)})
            f = cm.save(case, f"key{n:03d}.jpg", blur_faces(img) if blur else img)
            items.append({"id": n, "media": mid, "t": round(t, 2), "t1": round(t + 0.4, 2), "title": f"{name} · {cm.mmss(t)}",
                          "text": f"perceptual hash {frames[-1]['hash']:016x}", "tone": "info", "image": f, "download": True})
    job.update(0.45, "comparing with the material on this PC")
    lib = _library(case, job)
    matches: list[dict] = []
    for n, fr in enumerate(frames):
        near = sorted((distance(fr["hash"], h), label, path) for label, h, path in lib)[:3]
        for d, label, path in near:
            if d > 16 or any(m["label"].rsplit(" at ", 1)[0] == label.rsplit(" at ", 1)[0] for m in matches):
                continue
            other = _still(path, label)
            if other is None:
                continue
            inl, warped = _verify(fr["img"], other)
            if d <= 8 or inl >= 25:
                matches.append({"n": n, "label": label, "warped": warped})
    compare = [(m["n"], m["label"], m["warped"]) for m in matches]
    stills = [(n, f) for n, f in enumerate(frames) if f["kind"] == "image"]
    if len(stills) == 2:  # due foto caricate: si confrontano tra loro
        a, b = stills[0][1], stills[1][1]
        inl, warped = _verify(a["img"], b["img"])
        compare.insert(0, (stills[0][0], f"{b['name']} aligned on {a['name']} ({inl} matching points)", warped))
    scenes = []
    for i, (n, label, warped) in enumerate(compare[:6]):
        if warped is None:
            continue
        a = frames[n]["img"]
        covered = (cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY) > 0).astype(np.uint8)
        diff = cv2.absdiff(cv2.GaussianBlur(a, (5, 5), 0), cv2.GaussianBlur(warped, (5, 5), 0)).max(axis=2)
        diff[~cv2.erode(covered, np.ones((9, 9), np.uint8)).astype(bool)] = 0
        heat = a.copy()
        heat[diff > 40] = (106, 77, 255)
        shown = [blur_faces(x) if blur else x for x in (a, warped, heat)]
        images.append({"file": cm.save(case, f"cmp{i}.jpg", np.hstack(shown)),
                       "caption": f"Left: this file · middle: {label}, aligned · right: differences in red"})
        scenes.append(cm.surface(f"Differences {len(scenes) + 1}", "Raised areas differ between the two versions.",
                                 diff / 255.0, items[n]["image"]))
    signals = [cm.signal("Key frames", str(len(frames)), min(1, len(frames) / 24)),
               cm.signal("Already on this PC", f"{len(matches)} match(es)", min(1, len(matches) / 3),
                         "warn" if matches else "info", "; ".join(m["label"] for m in matches[:3])),
               cm.signal("Faces in exported frames", "blurred" if blur else "left visible", 0, "info")]
    stack = cm.scene("Key frames in time", "The views of the file, front to back in time order. Drag to turn.",
                     yaw=-40, pitch=15)
    shown_n = min(len(items), 24)
    for i, it in enumerate(items[:24]):
        img = frames[i]["img"]
        w, h = 0.8 * img.shape[1] / img.shape[0], 0.8
        z = 1.3 - 2.6 * i / (shown_n - 1) if shown_n > 1 else 0
        stack["quads"].append({"pts": [[-w / 2, h / 2, z], [w / 2, h / 2, z], [w / 2, -h / 2, z], [-w / 2, -h / 2, z]],
                               "image": it["image"], "label": it["title"]})
    return cm.result("reverse", f"{len(matches)} LOCAL MATCH(ES)" if matches else "READY TO SEARCH",
                     "warn" if matches else "info",
                     "Download a key frame and drop it on a reverse search engine: the oldest page that shows it is the lead to follow.",
                     signals=signals, media=media, items=items, images=images, scenes=[stack, *scenes],
                     links=[{"label": n, "url": u} for n, u in ENGINES])
