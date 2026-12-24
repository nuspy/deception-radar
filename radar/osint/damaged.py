"""Ricostruzione di scritte danneggiate: sbiadite, macchiate, bruciate, strappate, sfocate.

1. Con più foto o un video dello stesso testo, i fotogrammi si allineano e si mediano (meno rumore).
2. Si producono più «letture» dell'immagine (luce spianata, contrasto, canale migliore, separazione
   degli inchiostri, messa a fuoco, bianco e nero): ognuna fa emergere cose diverse.
3. L'OCR legge ogni variante; per ogni punto si tiene la lettura più sicura e si mostrano le altre.
4. Facoltativo: un LLM propone le parti mancanti, sempre tra parentesi quadre perché sono ipotesi.
"""
from __future__ import annotations

from collections import defaultdict

import cv2
import numpy as np

from ..llm import router
from . import common as cm
from .cases import kind_of

SYS = ("You restore damaged writing for a forensic reviewer. You get the readings of several enhanced versions of the "
       "same picture, line by line, with confidences, and what the reviewer knows. Rebuild the most likely text. Put "
       "every part you guessed (not clearly read) inside [square brackets]; use [...] where you cannot guess. Never "
       "invent names, numbers, dates or codes that were not read: use [...] for them. Reply with JSON only: "
       '{"text": "restored text with line breaks", "doubts": ["short notes on uncertain points"]}')


def _flat(g: np.ndarray) -> np.ndarray:
    """Spiana la luce e le macchie larghe."""
    bg = cv2.morphologyEx(g, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25)))
    bg = cv2.GaussianBlur(bg, (0, 0), 12)
    return cv2.normalize(cv2.divide(g, bg, scale=255), None, 0, 255, cv2.NORM_MINMAX)


def _wiener(g: np.ndarray, sigma: float, nsr: float = 0.012) -> np.ndarray:
    """Messa a fuoco (deconvoluzione di Wiener) con una sfocatura gaussiana supposta."""
    pad = int(4 * sigma) + 4
    a = cv2.copyMakeBorder(g, pad, pad, pad, pad, cv2.BORDER_REFLECT).astype(np.float32)
    fy = np.fft.fftfreq(a.shape[0])[:, None]
    fx = np.fft.rfftfreq(a.shape[1])[None, :]
    H = np.exp(-2 * (np.pi * sigma) ** 2 * (fx ** 2 + fy ** 2))
    out = np.fft.irfft2(np.fft.rfft2(a) * H / (H ** 2 + nsr), s=a.shape)
    return np.clip(out[pad:-pad, pad:-pad], 0, 255).astype(np.uint8)


def variants(img: np.ndarray) -> list[tuple[str, str, np.ndarray]]:
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    flat = _flat(g)
    out = [("original", "As it is", g),
           ("flat", "Light and stains evened out", flat),
           ("contrast", "Local contrast (faded ink)", cv2.createCLAHE(3.0, (8, 8)).apply(flat))]
    # il canale dove l'inchiostro si stacca di più (le macchie spesso hanno un colore proprio)
    best = max(cv2.split(img), key=lambda c: float(c.std()) / (float(np.median(c)) + 1))
    out.append(("channel", "Best colour channel", _flat(best)))
    x = img.reshape(-1, 3).astype(np.float32)
    x -= x.mean(axis=0)
    _, _, vt = np.linalg.svd(x[:: max(1, len(x) // 20000)], full_matrices=False)
    for k in (1, 2):
        p = (x @ vt[k]).reshape(g.shape)
        lo, hi = np.percentile(p, [1, 99])
        p = np.clip((p - lo) / max(1e-3, hi - lo) * 255, 0, 255).astype(np.uint8)
        if np.median(p) < 128:
            p = 255 - p
        out.append((f"ink{k}", f"Ink separation {k} (overwriting, stains)", p))
    for s in (1.2, 2.4):
        out.append((f"focus{int(s * 10)}", f"Refocused (blur radius {s})", _wiener(flat, s)))
    bw = cv2.adaptiveThreshold(cv2.fastNlMeansDenoising(flat, None, 7), 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                               cv2.THRESH_BINARY, 41, 12)
    out.append(("bw", "Black and white", bw))
    return out


def stack(frames: list[np.ndarray]) -> tuple[np.ndarray, int]:
    """Allinea i fotogrammi al più nitido e ne fa la mediana, al doppio della risoluzione."""
    sharp = [float(cv2.Laplacian(cv2.cvtColor(f, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()) for f in frames]
    ref = frames[int(np.argmax(sharp))]
    big = cv2.resize(ref, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    orb = cv2.ORB_create(3000)
    ka, da = orb.detectAndCompute(cv2.cvtColor(big, cv2.COLOR_BGR2GRAY), None)
    good = [big]
    for f in frames:
        if f is ref:
            continue
        up = cv2.resize(f, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        kb, db = orb.detectAndCompute(cv2.cvtColor(up, cv2.COLOR_BGR2GRAY), None)
        if da is None or db is None:
            continue
        m = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(db, da)
        if len(m) < 12:
            continue
        H, mask = cv2.findHomography(np.float32([kb[x.queryIdx].pt for x in m]), np.float32([ka[x.trainIdx].pt for x in m]),
                                     cv2.RANSAC, 3.0)
        if H is not None and int(mask.sum()) >= 12:
            good.append(cv2.warpPerspective(up, H, (big.shape[1], big.shape[0]), borderMode=cv2.BORDER_REPLICATE))
    return np.median(np.stack(good), axis=0).astype(np.uint8), len(good)


def _same_place(a, b) -> bool:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return False
    return w * h > 0.5 * min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))


def run(case, job) -> dict:
    files = case.inputs("image", "video")
    if not files:
        raise RuntimeError("add a photo or a video of the damaged writing")
    opt = case.meta.get("options", {})
    media = [case.media(f"m{k}", name, p) for k, (name, p) in enumerate(files)]
    job.update(0.05, "collecting the pictures")
    frames = []
    for name, p in files:
        if kind_of(p) == "image":
            frames.append(cm.imread(p))
        else:
            got = list(cm.frames(p, every=0.25, max_side=1280))
            frames += [f for _, f in got[:: max(1, len(got) // 24)][:24]]
    if opt.get("stack", True) and len(frames) > 1:
        job.update(0.1, f"aligning {len(frames)} pictures")
        img, used = stack(frames)
    else:
        img, used = frames[0], 1
    s = min(1.0, 2000 / max(img.shape[:2]))
    if s < 1:
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    elif max(img.shape[:2]) < 900:
        img = cv2.resize(img, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    from .ocr import _load
    reader = _load()["text"]
    images, found = [], []
    vs = variants(img)
    for k, (vid, label, v) in enumerate(vs):
        job.update(0.2 + 0.6 * k / len(vs), f"reading: {label.lower()}")
        images.append({"file": cm.save(case, f"v_{vid}.jpg", v), "caption": label})
        res, _ = reader(v)
        for quad, text, conf in res or []:
            q = np.array(quad, np.float32)
            if text.strip() and float(conf) >= 0.4:
                found.append({"box": [float(q[:, 0].min()), float(q[:, 1].min()), float(q[:, 0].max()), float(q[:, 1].max())],
                              "text": text.strip(), "conf": float(conf), "variant": label, "vid": vid})
    # per ogni punto del foglio: tutte le letture, la più sostenuta davanti
    spots: list[list[dict]] = []
    for f in sorted(found, key=lambda f: -f["conf"]):
        for g in spots:
            if _same_place(g[0]["box"], f["box"]):
                g.append(f)
                break
        else:
            spots.append([f])
    spots.sort(key=lambda g: (round(g[0]["box"][1] / 24), g[0]["box"][0]))
    items, lines = [], []
    for i, g in enumerate(spots):
        votes: dict = defaultdict(float)
        for f in g:
            votes[f["text"]] += f["conf"] ** 3 * (1 + 0.02 * len(f["text"]))
        ranked = sorted(votes, key=lambda t: -votes[t])
        best = max((f for f in g if f["text"] == ranked[0]), key=lambda f: f["conf"])
        agree = sum(f["text"] == ranked[0] for f in g)
        x0, y0, x1, y1 = (int(v) for v in best["box"])
        source = next(v for vid, _, v in vs if vid == best["vid"])
        tone = "ok" if best["conf"] > 0.85 and agree >= 3 else "warn" if best["conf"] > 0.6 else "alert"
        items.append({"id": i, "media": "m0", "title": ranked[0], "tone": tone, "box": cm.norm_box(best["box"], img),
                      "text": f"{best['conf']:.0%}, {agree} version(s) agree · best: {best['variant'].lower()}"
                              + (f" · other readings: {' / '.join(ranked[1:4])}" if len(ranked) > 1 else ""),
                      "image": cm.save(case, f"spot{i:03d}.jpg", source[max(0, y0 - 4):y1 + 4, max(0, x0 - 4):x1 + 4], 800)})
        lines.append({"y": best["box"][1], "read": ranked[0], "conf": round(best["conf"], 2), "other": ranked[1:4]})
    reading = "\n".join(x["read"] for x in lines)
    texts = [{"name": "Text read (most supported version of each part)", "text": reading}]
    notes = []
    if opt.get("llm"):
        if router.configured("restauro"):
            job.update(0.85, "asking the model for the missing parts")
            try:
                raw, route = router.complete("restauro", SYS, f"What the reviewer knows: {opt.get('known') or '(nothing)'}\n\n"
                                             "Lines read: " + str(lines), max_tokens=1200)
                d = router.parse_json(raw)
                texts.append({"name": "Hypothesis by the model — [brackets] were NOT read on the picture",
                              "text": str(d.get("text", ""))})
                notes += [f"Model doubt: {x}" for x in d.get("doubts", [])][:8]
            except Exception as e:  # noqa: BLE001 - senza modello restano le letture
                notes.append(f"the model did not answer: {e}")
        else:
            notes.append("No LLM assigned to “Damaged writing” (Settings → LLM routing), or LLMs are switched off.")
    sure = sum(x["tone"] == "ok" for x in items)
    mean = float(np.mean([x["conf"] for x in lines])) if lines else 0.0
    signals = [cm.signal("Pictures combined", str(used), min(1, used / 10), "ok" if used > 1 else "info",
                         "" if used > 1 else "more photos or a video of the same text reduce noise and blur"),
               cm.signal("Parts read", f"{len(items)} ({sure} solid)", sure / max(1, len(items)), "ok" if sure else "warn"),
               cm.signal("Average confidence", f"{mean:.0%}", mean, "ok" if mean > 0.85 else "warn")]
    res = cm.result("damaged", f"{sure} OF {len(items)} PARTS SOLID" if items else "NOTHING READABLE",
                    "ok" if items and sure == len(items) else "warn",
                    "Compare every reading with the enhanced versions: an OCR can be confidently wrong on damaged text.",
                    mean or None, signals=signals, media=media, items=items, images=images, texts=texts, notes=notes)
    ink = 1 - _flat(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)).astype(np.float32) / 255
    res["media"][0] = {**res["media"][0], "kind": "image", "file": cm.save(case, "base.jpg", img, 2000)}
    res["scenes"].append(cm.surface("Ink relief", "Height is how dark each point is once stains are evened out: "
                                    "faint strokes stand up.", ink, res["media"][0]["file"], cols=80))
    return res
