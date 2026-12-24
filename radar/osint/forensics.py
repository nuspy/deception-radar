"""Controllo di manipolazioni: immagini e video generati, volti sostituiti, parti copiate o ritoccate.

Nessuno di questi controlli «dimostra» un falso: la compressione delle piattaforme li inganna in un
senso e nell'altro. Ognuno produce una mappa o un numero da guardare.
"""
from __future__ import annotations

import threading

import cv2
import numpy as np

from . import common as cm
from .cases import kind_of
from .meta import GENERATORS, image_meta, video_meta

# rilevatori neurali facoltativi (Apache 2.0), scaricati da Hugging Face alla prima richiesta
DETECTORS = {"generated": "haywoodsloan/ai-image-detector-deploy",
             "faceswap": "prithivMLmods/Deep-Fake-Detector-v2-Model"}
FAKE_WORDS = ("fake", "artificial", "deepfake", "generated", "synthetic")
_pipes: dict = {}
_lock = threading.Lock()


def classify(which: str, bgr: np.ndarray) -> float:
    """Probabilità «falso» secondo il rilevatore."""
    with _lock:
        if which not in _pipes:
            import torch
            from transformers import pipeline
            _pipes[which] = pipeline("image-classification", model=DETECTORS[which],
                                     device=0 if torch.cuda.is_available() else -1)
    from PIL import Image
    out = _pipes[which](Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)), top_k=5)
    for r in out:
        label = r["label"].lower()
        if label == "ai" or any(w in label for w in FAKE_WORDS):
            return float(r["score"])
    return 1.0 - float(out[0]["score"])


def ela(img: np.ndarray, q: int = 90) -> np.ndarray:
    """Error Level Analysis: quanto cambia ogni punto risalvando in JPEG. 0..1."""
    _, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])
    d = cv2.absdiff(img, cv2.imdecode(buf, cv2.IMREAD_COLOR)).max(axis=2).astype(np.float32)
    return np.clip(d / max(8.0, float(np.percentile(d, 99.5))), 0, 1)


def noise_map(img: np.ndarray, block: int = 16) -> tuple[np.ndarray, float]:
    """Rumore per blocco, confrontato con i blocchi di pari luminosità e dettaglio: mappa 0..1 e quota anomala."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    res = g.astype(np.float32) - cv2.medianBlur(g, 3).astype(np.float32)
    h, w = g.shape[0] // block, g.shape[1] // block
    if h < 4 or w < 4:
        return np.zeros((max(h, 1), max(w, 1)), np.float32), 0.0

    def blocks(a):
        return a[:h * block, :w * block].reshape(h, block, w, block).swapaxes(1, 2).reshape(h, w, -1)

    nz = np.log1p(np.median(np.abs(blocks(res)), axis=2) + blocks(res).std(axis=2))
    lum = blocks(g.astype(np.float32)).mean(axis=2)
    tex = np.log1p(blocks(cv2.GaussianBlur(g, (0, 0), 2).astype(np.float32)).std(axis=2))
    A = np.stack([np.ones(h * w), lum.ravel() / 255, (lum.ravel() / 255) ** 2, tex.ravel()], axis=1)
    y = nz.ravel()
    keep = np.ones(len(y), bool)
    for _ in range(3):
        coef, *_ = np.linalg.lstsq(A[keep], y[keep], rcond=None)
        r = y - A @ coef
        s = 1.4826 * np.median(np.abs(r - np.median(r))) + 0.02
        keep = np.abs(r) < 2.5 * s
    z = (np.abs(y - A @ coef) / s).reshape(h, w)
    return np.clip((z - 1.5) / 4, 0, 1).astype(np.float32), float((z > 4).mean())


def copy_move(img: np.ndarray) -> tuple[int, np.ndarray]:
    """Zone duplicate dentro la stessa immagine: coppie di punti con lo stesso spostamento."""
    s = min(1.0, 1200 / max(img.shape[:2]))
    small = cv2.resize(img, None, fx=s, fy=s) if s < 1 else img.copy()
    sift = cv2.SIFT_create(4000, contrastThreshold=0.02)
    kp, des = sift.detectAndCompute(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), None)
    if des is None or len(kp) < 20:
        return 0, small
    pairs = []
    for m in cv2.BFMatcher().knnMatch(des, des, k=3):
        if len(m) < 3 or m[1].distance > 0.6 * m[2].distance or m[1].distance > 150:
            continue
        a, b = np.array(kp[m[1].queryIdx].pt), np.array(kp[m[1].trainIdx].pt)
        v = b - a
        if np.linalg.norm(v) < 40:
            continue
        if v[0] < 0 or (v[0] == 0 and v[1] < 0):
            a, b, v = b, a, -v
        pairs.append((a, b, v))
    bins: dict = {}
    for p in pairs:
        bins.setdefault(tuple(np.round(p[2] / 12).astype(int)), []).append(p)
    best = max(bins.values(), key=len, default=[])
    uniq = {(int(p[0][0] // 8), int(p[0][1] // 8)): p for p in best}
    if len(uniq) < 12:
        return 0, small
    for a, b, _ in uniq.values():
        cv2.line(small, tuple(int(v) for v in a), tuple(int(v) for v in b), (106, 77, 255), 1, cv2.LINE_AA)
        for c in (a, b):
            cv2.circle(small, tuple(int(v) for v in c), 4, (240, 214, 92), 1, cv2.LINE_AA)
    return len(uniq), small


def spectrum(img: np.ndarray) -> tuple[float, np.ndarray]:
    """Picchi regolari nello spettro del rumore (tipici di alcuni ingrandimenti e generatori)."""
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    n = 512
    g = cv2.copyMakeBorder(g, 0, max(0, n - g.shape[0]), 0, max(0, n - g.shape[1]), cv2.BORDER_REFLECT)
    y, x = (g.shape[0] - n) // 2, (g.shape[1] - n) // 2
    g = g[y:y + n, x:x + n]
    res = g.astype(np.float32) - cv2.GaussianBlur(g, (0, 0), 1.5).astype(np.float32)
    res *= np.outer(np.hanning(n), np.hanning(n))
    mag = np.log1p(np.abs(np.fft.fftshift(np.fft.fft2(res))))
    peaks = mag - cv2.medianBlur(mag.astype(np.float32), 5)
    yy, xx = np.mgrid[-n // 2:n // 2, -n // 2:n // 2]
    # fuori dal centro, dagli assi e dalla griglia del JPEG (multipli di n/8)
    mask = (np.hypot(xx, yy) > 40) & (np.abs(xx) > 3) & (np.abs(yy) > 3) & ~((xx % 64 == 0) | (yy % 64 == 0))
    score = float((peaks[mask] > 2.2).sum())
    vis = cv2.applyColorMap((mag / (mag.max() + 1e-9) * 255).astype(np.uint8), cv2.COLORMAP_INFERNO)
    return min(1.0, score / 60), vis


def _heat(img: np.ndarray, m: np.ndarray) -> np.ndarray:
    m = cv2.resize(m.astype(np.float32), (img.shape[1], img.shape[0]), interpolation=cv2.INTER_LINEAR)
    color = cv2.applyColorMap((m * 255).astype(np.uint8), cv2.COLORMAP_TURBO)
    a = (0.25 + 0.6 * m)[..., None]
    return (img * (1 - a) + color * a).astype(np.uint8)


def _image(case, job, k: int, name: str, p, use_models: bool, signals, images, scenes, items):
    img = cm.imread(p)
    mid = f"m{k}"
    pre = f"{name} · " if k else ""
    base = cm.save(case, f"{mid}_base.jpg", img)
    nm, share = noise_map(img)
    e = ela(img)
    images.append({"file": cm.save(case, f"{mid}_noise.jpg", _heat(img, nm)),
                   "caption": f"{name}: noise that does not match the rest"})
    images.append({"file": cm.save(case, f"{mid}_ela.jpg", _heat(img, e)),
                   "caption": f"{name}: error level. Edges always light up; a flat area that lights up alone is worth a look"})
    scenes.append(cm.surface(f"{pre}Noise relief", "Peaks: areas whose noise differs from comparable areas of the same picture.",
                             nm, base))
    scenes.append(cm.surface(f"{pre}Error level relief", "Peaks: areas that change more when saved again.", e, base))
    signals.append(cm.signal(f"{pre}Noise consistency", f"{share:.1%} of blocks stand out", share * 12,
                             "warn" if share > 0.03 else "ok"))
    n, vis = copy_move(img)
    if n:
        images.append({"file": cm.save(case, f"{mid}_clone.jpg", vis), "caption": f"{name}: areas that repeat each other"})
    signals.append(cm.signal(f"{pre}Duplicated areas", f"{n} matching points" if n else "none found", n / 40,
                             "warn" if n else "ok", "repeated patterns (windows, fences) also match" if n else ""))
    sp, spec = spectrum(img)
    images.append({"file": cm.save(case, f"{mid}_spectrum.jpg", spec),
                   "caption": f"{name}: spectrum of the noise (isolated bright dots = regular pattern)"})
    signals.append(cm.signal(f"{pre}Periodic pattern", "present" if sp > 0.5 else "weak" if sp > 0.15 else "none", sp,
                             "warn" if sp > 0.5 else "ok"))
    if use_models:
        job.update(message="neural detectors (the first time they are downloaded from Hugging Face)")
        g = classify("generated", img)
        signals.append(cm.signal(f"{pre}AI-generated (detector)", f"{g:.0%}", g,
                                 "alert" if g > 0.8 else "warn" if g > 0.5 else "ok",
                                 "a classifier: often wrong on recompressed or unusual pictures"))
        for j, f in enumerate(cm.faces_in(img, embed=False, min_size=64)[:6]):
            c = cm.crop(img, f["box"], 0.3)
            s = classify("faceswap", c)
            items.append({"id": len(items), "media": mid, "t": 0, "t1": 0, "box": cm.norm_box(f["box"], img),
                          "title": f"Face {j + 1}: manipulation detector {s:.0%}", "text": "face-swap classifier on this face",
                          "tone": "alert" if s > 0.8 else "warn" if s > 0.5 else "ok",
                          "image": cm.save(case, f"{mid}_face{j}.jpg", c, 240)})


def _video(case, job, k: int, name: str, p, use_models: bool, signals, scenes, items, overlays):
    mid = f"m{k}"
    dur = cm.probe(p).get("duration") or 0
    every = max(0.5, dur / 120)
    rows = []
    prev = None
    dup = total = 0
    for t, img in cm.frames(p, every=every, max_side=1280, job=job, span=(0.05, 0.85)):
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        small = cv2.resize(g, (160, 90)).astype(np.float32)
        total += 1
        if prev is not None and np.abs(small - prev).mean() < 0.3:
            dup += 1
        prev = small
        for f in cm.faces_in(img, embed=False, min_size=64)[:2]:
            x0, y0, x1, y1 = (int(v) for v in f["box"])
            face = g[y0:y1, x0:x1]
            around = cm.crop(g, f["box"], 0.6)
            if face.size < 100:
                continue
            ratio = float(cv2.Laplacian(face, cv2.CV_64F).var()) / (float(cv2.Laplacian(around, cv2.CV_64F).var()) + 1e-6)
            c = cm.crop(img, f["box"], 0.3)
            rows.append({"t": t, "ratio": ratio, "score": classify("faceswap", c) if use_models else None,
                         "box": cm.norm_box(f["box"], img), "crop": c.copy()})
    if rows:
        ratios = np.log([r["ratio"] + 1e-6 for r in rows])
        med = float(np.median(ratios))
        mad = float(np.median(np.abs(ratios - med))) * 1.4826 + 0.05
        for r, v in zip(rows, ratios):
            r["z"] = float(abs(v - med) / mad)
        picked: list = []
        for r in sorted(rows, key=lambda r: -max(r["z"] / 6, r["score"] or 0)):
            if (r["z"] > 3.5 or (r["score"] or 0) > 0.5) and all(abs(r["t"] - q["t"]) > 2 * every for q in picked):
                picked.append(r)
        for r in sorted(picked[:12], key=lambda r: r["t"]):
            why = []
            if r["z"] > 3.5:
                why.append("face sharpness unlike the rest of the video")
            if (r["score"] or 0) > 0.5:
                why.append(f"detector {r['score']:.0%}")
            i = len(items)
            items.append({"id": i, "media": mid, "t": round(r["t"], 2), "t1": round(r["t"] + every, 2), "box": r["box"],
                          "title": f"{cm.mmss(r['t'])} · " + " + ".join(why),
                          "text": "look at the face edges, teeth, eyes and reflections",
                          "tone": "alert" if (r["score"] or 0) > 0.8 else "warn",
                          "image": cm.save(case, f"{mid}_s{i:02d}.jpg", r["crop"], 320)})
        for r in rows:
            sc = r["score"] if r["score"] is not None else min(1.0, r["z"] / 6)
            overlays.setdefault(mid, []).append({"t": round(r["t"], 2), "t1": round(r["t"] + every, 2), "box": r["box"],
                                                 "label": f"{sc:.0%}" if r["score"] is not None else "face",
                                                 "tone": "alert" if sc > 0.8 else "warn" if sc > 0.5 else "ok"})
        odd = float(np.mean([r["z"] > 3.5 for r in rows]))
        signals.append(cm.signal("Face vs background sharpness", f"{odd:.0%} of frames unusual", odd * 5,
                                 "warn" if odd > 0.08 else "ok"))
        if use_models:
            s = np.array([r["score"] for r in rows])
            m = float(np.median(s))
            signals.append(cm.signal("Manipulated face (detector)", f"median {m:.0%}, peak {s.max():.0%}", m,
                                     "alert" if m > 0.8 else "warn" if m > 0.5 else "ok"))
        sc = cm.scene("Faces over time", "Time runs left to right; height is how unusual the face is. Drag to turn.",
                      yaw=-15, pitch=20)
        span = max(1e-3, dur)
        line = [[-1.6 + 3.2 * r["t"] / span, -0.6 + 1.4 * (r["score"] if r["score"] is not None else min(1.0, r["z"] / 6)), 0]
                for r in rows]
        sc["lines"].append({"pts": [[-1.6, -0.6, 0], [1.6, -0.6, 0]], "color": "#1D3A54", "width": 1})
        sc["lines"].append({"pts": [[-1.6, 0.1, 0], [1.6, 0.1, 0]], "color": "#FF9F43", "width": 1})
        sc["lines"].append({"pts": line, "color": "#5CD6F0", "width": 2})
        for it in [x for x in items if x["media"] == mid]:
            x = -1.6 + 3.2 * it["t"] / span
            sc["quads"].append({"pts": [[x - 0.16, 1.1, 0], [x + 0.16, 1.1, 0], [x + 0.16, 0.78, 0], [x - 0.16, 0.78, 0]],
                                "image": it["image"], "label": cm.mmss(it["t"])})
        scenes.append(sc)
    else:
        signals.append(cm.signal("Faces", "none large enough", 0))
    signals.append(cm.signal("Repeated frames", f"{dup} of {total}", dup / max(1, total),
                             "warn" if dup > 0.2 * total else "ok", "still pictures and re-timed videos repeat frames"))


def run(case, job) -> dict:
    files = case.inputs("image", "video")
    if not files:
        raise RuntimeError("add a photo or a video")
    use_models = bool(case.meta.get("options", {}).get("models"))
    signals, images, scenes, items, media, overlays = [], [], [], [], [], {}
    for k, (name, p) in enumerate(files):
        job.update(k / len(files) * 0.9, f"examining {name}")
        media.append(case.media(f"m{k}", name, p))
        meta = image_meta(p) if kind_of(p) == "image" else video_meta(p)
        blob = " ".join(f"{a} {b}" for a, b in meta["fields"].items()).lower()
        gen = [g for g in GENERATORS if g in blob] or \
            (["prompt stored in the file"] if "Text: parameters" in meta["fields"] else [])
        signals.append(cm.signal(f"{name} · Declared origin", ", ".join(gen) or "no generator declared", 1 if gen else 0,
                                 "alert" if gen else "info"))
        if kind_of(p) == "image":
            _image(case, job, k, name, p, use_models, signals, images, scenes, items)
        else:
            _video(case, job, k, name, p, use_models, signals, scenes, items, overlays)
    alerts = sum(s["tone"] == "alert" for s in signals) + sum(x["tone"] == "alert" for x in items)
    warns = sum(s["tone"] == "warn" for s in signals) + sum(x["tone"] == "warn" for x in items)
    if alerts:
        label, tone = "STRONG INDICATORS", "alert"
    elif warns:
        label, tone = "POINTS TO CHECK", "warn"
    else:
        label, tone = "NO INDICATORS FOUND", "ok"
    return cm.result("forensics", label, tone,
                     ("Neural detectors on. " if use_models else "Neural detectors off. ")
                     + "Finding nothing does not prove the material is genuine.",
                     signals=signals, media=media, items=items, images=images, scenes=scenes, overlays=overlays)
