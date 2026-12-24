"""Ricostruzione della scrittura da video: segue la punta della penna (o la parte superiore della
penna, la presa), disegna la traiettoria, segmenta i tratti e prova a indovinare lettere e numeri
con modelli di caratteri, senza addestramento.

Usa MediaPipe Hand Landmarker (già sul PC): il polpastrello dell'indice (landmark 8) è il punto che
scrive; la presa (indice + pollice) è la «parte superiore della penna». Le lettere sono suggestioni
confrontate con caratteri renderizzati da un font: mai-certezze, da verificare a occhio.
"""
from __future__ import annotations

import math
import string
import threading
from pathlib import Path

import cv2
import numpy as np

from ..config import MODELS_DIR
from . import common as cm

# connectioni della mano (21 punti) per lo scheletro 3D
HAND_EDGES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8),
              (0, 9), (9, 10), (10, 11), (11, 12), (0, 13), (13, 14), (14, 15), (15, 16),
              (0, 17), (17, 18), (18, 19), (19, 20), (5, 9), (9, 13), (13, 17)]

_lock = threading.Lock()
_hands = None
_fonts_lock = threading.Lock()
_glyph_cache: dict[str, np.ndarray] | None = None

CHARS = string.ascii_lowercase + string.digits


def _load_hands():
    global _hands
    if _hands is not None:
        return _hands
    with _lock:
        if _hands is None:
            from mediapipe.tasks.python import BaseOptions, vision
            path = MODELS_DIR / "hand_landmarker.task"
            if not path.is_file():
                raise RuntimeError("hand_landmarker.task missing: run python tools/download_models.py")
            opts = vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(path)),
                running_mode=vision.RunningMode.VIDEO, num_hands=2,
                min_hand_detection_confidence=0.4)
            _hands = vision.HandLandmarker.create_from_options(opts)
        return _hands


def _observe(lms, w: int, h: int, track: str) -> dict | None:
    """Punta della penna (o presa), altezza relativa e dimensione della mano in pixel."""
    if not lms:
        return None
    lm = lms[0]
    if len(lm) < 21:
        return None
    p = np.array([(m.x * w, m.y * h) for m in lm], float)
    z = np.array([m.z for m in lm], float)
    wrist, tip_mcp = p[0], p[9]
    size = float(np.hypot(*(tip_mcp - wrist))) or 1.0
    if track == "grip":  # la parte superiore della penna: fra indice e pollice
        x, y = (p[8] + p[4]) / 2
    else:
        x, y = p[8]
    return {"tip": (float(x), float(y)), "size": size,
            "height": float((z[8] - z[0]) / size), "lm": p, "lz": z, "wrist": p[0]}


def _strokes(points, lifts, min_pts: int = 5) -> list[list]:
    """Segmenta la traiettoria nei tratti fra un sollevamento e l'altro."""
    out: list[list] = []
    cur: list = []
    for i, pt in enumerate(points):
        if lifts[i] and cur:
            if len(cur) >= min_pts:
                out.append(cur)
            cur = []
        cur.append(pt)
    if len(cur) >= min_pts:
        out.append(cur)
    return out


def _lifts(points, ts, obs_h) -> np.ndarray:
    """Sollevamenti della penna: velocità anomala o punta che risale verso il polso."""
    n = len(points)
    out = np.zeros(n, bool)
    if n < 4:
        return out
    pts = np.array([p[:2] for p in points])
    dt = np.maximum(np.diff(ts), 1e-3)
    sp = np.linalg.norm(np.diff(pts, axis=0), axis=1) / dt
    med = float(np.median(sp)) or 1.0
    fast = sp > 3.0 * med
    rise = np.zeros(n, bool)
    if obs_h and len(obs_h) == n:
        hv = np.array(obs_h)
        base = float(np.median(hv))
        spread = float(np.std(hv)) or 1.0
        rise[:-1] = hv[:-1] > base + 0.8 * spread  # la punta sopra la media: aria
    for i in range(1, n):
        if fast[i - 1] or rise[i - 1]:
            out[i] = True
    return out


def _glyphs() -> dict[str, np.ndarray]:
    """Caratteri renderizzati da un font del sistema, binarizzati, incorniciati a 48×48."""
    global _glyph_cache
    if _glyph_cache is not None:
        return _glyph_cache
    with _fonts_lock:
        if _glyph_cache is not None:
            return _glyph_cache
        from PIL import Image, ImageDraw, ImageFont
        font = None
        for name in ("C:/Windows/Fonts/arial.ttf", "arial.ttf",
                     "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVuSans.ttf",
                     "LiberationSans-Regular.ttf"):
            try:
                font = ImageFont.truetype(name, 96)
                break
            except OSError:
                continue
        if font is None:
            font = ImageFont.load_default()
        out = {}
        for ch in CHARS:
            im = Image.new("L", (160, 160), 0)
            d = ImageDraw.Draw(im)
            d.text((80, 80), ch, font=font, fill=255, anchor="mm")
            out[ch] = _frame(np.array(im) > 40)
        _glyph_cache = out
        return _glyph_cache


def _frame(bw: np.ndarray, size: int = 48) -> np.ndarray:
    """Ritaglia l'inchiostro, lo adatta al quadrato mantenendo le proporzioni e lo centra."""
    ys, xs = np.nonzero(bw)
    if not len(xs):
        return np.zeros((size, size), bool)
    crop = bw[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    ch, cw = crop.shape
    s = (size - 4) / max(ch, cw)
    nh, nw = max(1, int(ch * s)), max(1, int(cw * s))
    im = np.zeros((size, size), bool)
    canvas = _resize(crop, nw, nh)
    y0, x0 = (size - nh) // 2, (size - nw) // 2
    im[y0:y0 + nh, x0:x0 + nw] = canvas
    return im


def _resize(bw: np.ndarray, w: int, h: int) -> np.ndarray:
    return cv2.resize(bw.astype(np.uint8) * 255, (w, h), interpolation=cv2.INTER_AREA) > 100


def _stroke_image(stroke: list, size: int = 48, thick: int = 3) -> np.ndarray:
    pts = np.array([(p[0], p[1]) for p in stroke], float)
    pts -= pts.mean(axis=0)
    span = np.abs(pts).max(axis=0)
    s = (size - 6) / max(float(span.max()), 1e-6)
    pts = pts * s + size / 2
    im = np.zeros((size, size), np.uint8)
    seq = pts.astype(np.int32)
    for i in range(1, len(seq)):
        cv2.line(im, tuple(seq[i - 1]), tuple(seq[i]), 255, thick, cv2.LINE_AA)
    return im > 100


def _score(a: np.ndarray, b: np.ndarray) -> float:
    inter = float((a & b).sum())
    union = float((a | b).sum()) or 1.0
    iou = inter / union
    ca = np.array(np.nonzero(a)).mean(axis=1) if a.any() else np.array([24.0, 24.0])
    cb = np.array(np.nonzero(b)).mean(axis=1) if b.any() else np.array([24.0, 24.0])
    dist = float(np.hypot(*(ca - cb))) / (math.sqrt(2) * 48)
    return 0.7 * iou + 0.3 * (1 - dist)


def _match(stroke_img: np.ndarray, k: int = 3) -> list[tuple[str, float]]:
    scored = sorted(((_score(stroke_img, g), ch) for ch, g in _glyphs().items()), reverse=True)
    return [(ch, round(s, 3)) for s, ch in scored[:k]]


def _overlay_video(src: Path, case, name: str) -> str | None:
    """Il video con la punta segnata e la scia della traiettoria (H.264, riproducibile ovunque)."""
    try:
        from ..export.video import _Writer
        from ..ingest.file import iter_video
        import mediapipe as mp
        hands = _load_hands()
        out = case.artifact(name)
        writer = None
        trail: list[tuple[int, int]] = []
        n = 0
        for t, rgb in iter_video(src, max_side=640):
            h, w = rgb.shape[:2]
            img = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
            if n % 2 == 0:
                mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
                try:
                    res = hands.detect_for_video(mp_img, int(t * 1000))
                except Exception:
                    res = None
                if res and res.hand_landmarks:
                    o = _observe(res.hand_landmarks, w, h, "tip")
                    if o:
                        trail.append((int(o["tip"][0]), int(o["tip"][1])))
                        if len(trail) > 24:
                            trail.pop(0)
            for i in range(1, len(trail)):
                cv2.line(img, trail[i - 1], trail[i], (240, 214, 92), 2, cv2.LINE_AA)
            if trail:
                cv2.circle(img, trail[-1], 7, (92, 214, 240), 2, cv2.LINE_AA)
            if writer is None:
                writer = _Writer(out, w, h, 25, silent=True)
            writer.write(img)
            n += 1
        if writer is not None:
            writer.close()
            return str(out)
    except Exception:
        return None
    return None


def _paper(points: list, w: int, h: int, case, name: str) -> str | None:
    """La traiettoria su «carta»: tratto per tratto, colore per velocità."""
    try:
        img = np.full((h, w, 3), 250, np.uint8)
        pts = np.array([p[:2] for p in points])
        if len(pts) < 2:
            return None
        sp = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        med = float(np.median(sp)) or 1.0
        seq = pts.astype(np.int32)
        for i in range(1, len(seq)):
            r = int(min(230, 60 + 170 * sp[i - 1] / (3 * med)))
            cv2.line(img, tuple(seq[i - 1]), tuple(seq[i]), (40, 60, 255 - r // 2), 2, cv2.LINE_AA)
        return cm.save(case, name, img, 1400)
    except Exception:
        return None


def run(case, job) -> dict:
    opts = case.meta.get("options") or {}
    track = "grip" if opts.get("track") == "grip" else "tip"
    files = case.inputs("video")
    if not files:
        raise RuntimeError("add a video of the hand writing")
    signals: list[dict] = []
    media: list[dict] = []
    images: list[dict] = []
    items: list[dict] = []
    scenes: list[dict] = []
    notes = ["Letters and numbers are guesses from the shape of the strokes, compared with font "
             "characters: check them against the video before using them.",
             "A lift of the pen (or a fast jump) ends a stroke: punctuation and crossed letters can "
             "fool the segmentation."]
    iid = 0
    for k, (name, p) in enumerate(files):
        job.update(0.0, f"reading {name}")
        from ..ingest.file import iter_video, probe
        import mediapipe as mp
        dur = probe(p).get("duration") or 0
        hands = _load_hands()
        points: list[tuple[float, float, float]] = []
        ts: list[float] = []
        hs: list[float] = []
        frames_with = frames_tot = 0
        last_obs = None
        for t, rgb in iter_video(p, max_side=640):
            if job.cancel.is_set():
                break
            h, w = rgb.shape[:2]
            frames_tot += 1
            if frames_tot % 2:  # un frame su due basta per la traiettoria
                continue
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
            try:
                res = hands.detect_for_video(mp_img, int(t * 1000))
            except Exception:
                continue
            if res.hand_landmarks:
                o = _observe(res.hand_landmarks, w, h, track)
                if o:
                    frames_with += 1
                    points.append((o["tip"][0], o["tip"][1], o["height"]))
                    ts.append(t)
                    hs.append(o["height"])
                    last_obs = o
            if dur and frames_tot % 20 == 0:
                job.update(0.05 + 0.75 * min(1.0, t / dur), f"tracking {name}")
        cov = frames_with / max(1, frames_tot // 2)
        if len(points) < 6:
            signals.append(cm.signal(name, "hand not followed", 0, "warn",
                                     "the writing hand was not visible: record from above, well lit"))
            media.append(case.media(f"v{k}", name, p))
            continue
        media.append(case.media(f"v{k}", name, p))
        lifts = _lifts(points, ts, hs)
        strokes = _strokes(points, lifts)
        job.update(0.85, f"measuring {name}")
        # scena 3D della traiettoria: x, y e l'altezza della punta
        sc = cm.scene(f"Traiettoria · {name}", "Drag to rotate: the line is the pen tip, the height "
                      "is how far the pen is from the paper.", yaw=20, pitch=55)
        arr = np.array([pt[:2] for pt in points])
        cx, cy = arr.mean(axis=0)
        scale = max(float(np.abs(arr - [cx, cy]).max()), 1.0)
        hv = np.array(hs)
        hmed = float(np.median(hv)) if len(hv) else 0.0
        hspread = float(np.std(hv)) or 1.0
        for i in range(1, len(points)):
            a = ((points[i - 1][0] - cx) / scale * 2, -(points[i - 1][1] - cy) / scale * 2,
                 float(np.clip((hmed - hv[i - 1]) / hspread, -0.2, 1.5)) * 0.5)
            b = ((points[i][0] - cx) / scale * 2, -(points[i][1] - cy) / scale * 2,
                 float(np.clip((hmed - hv[i]) / hspread, -0.2, 1.5)) * 0.5)
            lift = bool(lifts[i])
            sc["lines"].append({"pts": [list(a), list(b)],
                                "color": "#FF9F43" if lift else "#5CD6F0", "width": 2 if lift else 3})
        scenes.append(sc)
        # scena 3D della mano: lo scheletro nel fotogramma in cui la penna è più abbassata
        if last_obs is not None and hs:
            hand_sc = cm.scene(f"Mano e penna · {name}", "The hand that holds the pen, in 3D: check "
                               "the grip and the point that writes.", yaw=0, pitch=0)
            o = last_obs
            pts3 = [[float((o["lm"][i, 0] - o["lm"][9, 0]) / o["size"] * 1.6),
                     float(-(o["lm"][i, 1] - o["lm"][9, 1]) / o["size"] * 1.6),
                     float(o["lz"][i] / o["size"] * 1.6)] for i in range(21)]
            for a, b in HAND_EDGES:
                hand_sc["lines"].append({"pts": [pts3[a], pts3[b]], "color": "#86A0B6", "width": 2})
            for i, pt in enumerate(pts3):
                hand_sc["points"].append({"p": pt, "color": "#FF9F43" if i == 8 else "#5CD6F0",
                                          "size": 4 if i == 8 else 2.5,
                                          "label": "tip" if i == 8 else None})
            scenes.append(hand_sc)
        # immagine della traiettoria
        h0, w0 = 480, 640
        if points:
            xs = [pt[0] for pt in points]
            ys = [pt[1] for pt in points]
            w0 = int(max(xs) - min(xs)) + 80 or 640
            h0 = int(max(ys) - min(ys)) + 80 or 480
        paper = _paper(points, max(200, min(1400, w0)), max(150, min(1400, h0)), case, f"paper_{k}.png")
        if paper:
            images.append({"file": paper, "caption": f"{name}: pen tip trajectory (red = faster)"})
        # il video con la punta segnata e la scia
        ov = _overlay_video(p, case, f"penov_{k}.mp4")
        if ov:
            media.append(case.media(f"penov{k}", f"{name} (pen tracked)", Path(ov)))
        # tratti e lettere
        confs = []
        for si, st in enumerate(strokes[:60]):
            img = _stroke_image(st)
            top = _match(img)
            confs.append(top[0][1])
            iid += 1
            best, s = top[0]
            items.append({"id": iid, "media": f"v{k}", "t": ts[min(len(st) - 1, len(st) - 1)] if st else 0,
                          "title": f"Stroke {si + 1} · likely «{best}» ({round(s * 100)}%)",
                          "text": "then: " + ", ".join(f"{c} {round(v * 100)}%" for c, v in top[1:]),
                          "tone": "ok" if s >= 0.55 else ("warn" if s >= 0.4 else "info"),
                          "image": None, "download": False})
        if confs:
            signals.append(cm.signal(f"{name}: likely letters", f"mean {round(100 * float(np.mean(confs)))}%",
                                     float(np.mean(confs)), "ok" if np.mean(confs) >= 0.55 else "warn",
                                     "shape comparison with font characters"))
        signals.append(cm.signal(f"{name}: hand followed", f"{round(100 * cov)}% of frames", cov,
                                 "ok" if cov > 0.6 else "warn"))
        sp = np.linalg.norm(np.diff(np.array([pt[:2] for pt in points]), axis=0), axis=1)
        dt = np.maximum(np.diff(ts), 1e-3)
        speed = float(np.mean(sp / dt))
        signals.append(cm.signal(f"{name}: speed", f"{speed:.0f} px/s", min(1, speed / 800), "info"))
        trem = _tremor(np.array([pt[:2] for pt in points]), ts)
        signals.append(cm.signal(f"{name}: tremor", f"{trem:.2f}", min(1, trem * 3),
                                 "warn" if trem > 0.2 else "info",
                                 "high-frequency shake of the tip"))
        signals.append(cm.signal(f"{name}: strokes", f"{len(strokes)} · {int(lifts.sum())} lifts",
                                 min(1, len(strokes) / 40), "info"))
        job.update(1.0)
    label = "WRITING REBUILT" if items else "NO WRITING FOUND"
    tone = "ok" if items else "warn"
    return cm.result("pen", label, tone,
                     f"{len(files)} video(s): trajectory, strokes and likely letters.",
                     signals=signals, media=media, images=images, items=items, scenes=scenes, notes=notes)


def _tremor(pts: np.ndarray, ts: list[float]) -> float:
    """Energia nella banda 6-14 Hz del movimento della punta, sul totale."""
    if len(pts) < 32:
        return 0.0
    dt = float(np.median(np.diff(ts))) if len(ts) > 1 else 0.033
    if dt <= 0:
        return 0.0
    v = np.diff(pts, axis=0) / dt
    mag = np.linalg.norm(v, axis=1)
    mag -= mag.mean()
    try:
        from scipy.signal import welch
        f, p = welch(mag, fs=1.0 / dt, nperseg=min(256, len(mag)))
        band = (f >= 6) & (f <= 14)
        return float(p[band].sum() / (p.sum() + 1e-12))
    except Exception:
        return 0.0
