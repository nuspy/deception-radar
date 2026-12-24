"""Forense di screen recording: finestre, barra del titolo, orologio di sistema, posizione del cursore,
icone della barra delle applicazioni. Da un video dello schermo si ricava dove era puntata
l'attenzione e se le cose dichiarate (ora, software) tornano.

Usa OpenCV per i bordi e RapidOCR (già nel progetto) per il testo. Nessuna addestramento:
le forme delle finestre e delle barre si cercano per struttura geometrica.
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from . import common as cm
from .ocr import _load as _load_ocr, texts_in

# colori tipici delle barre del titolo Windows (approssimazione)
TITLEBAR_COLORS = [(240, 240, 240), (50, 50, 50), (255, 255, 255)]
CLOCK_REGION = (0.85, 0.0, 1.0, 0.05)  # angolo in alto a destra


def _side_covered(edges: np.ndarray, horizontal: bool, a: int, b: int, fixed: int,
                  band: int = 2, n: int = 30) -> float:
    """Quanto un lato del riquadro è coperto da bordi: campiona la striscia e prende il massimo."""
    H, W = edges.shape
    ts = np.linspace(a, b, n).astype(int)
    best = 0.0
    for off in range(-band, band + 1):
        if horizontal:
            yy = np.clip(fixed + off, 0, H - 1)
            row = edges[yy, ts] > 0
        else:
            xx = np.clip(fixed + off, 0, W - 1)
            row = edges[ts, xx] > 0
        best = max(best, float(row.mean()))
    return best


def _detect_windows(img: np.ndarray) -> list[dict]:
    """Le finestre: i grandi riquadri con bordi netti su almeno tre lati.

    Una finestra è un rettangolo: si cercano i contorni dei bordi e si controlla che ogni lato
    sia coperto da linee di bordo (almeno 3 su 4). Lo std del titolo è fragile (temi scuri,
    wallpaper): la forma geometrica è più affidabile.
    """
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    # chiude i bordi spezzati
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    H, W = img.shape[:2]
    windows: list[dict] = []
    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        if w < 120 or h < 100 or w * h < H * W * 0.08:
            continue
        top = _side_covered(edges, True, x, x + w, y)
        bot = _side_covered(edges, True, x, x + w, y + h)
        left = _side_covered(edges, False, y, y + h, x)
        right = _side_covered(edges, False, y, y + h, x + w)
        covered = sum(s >= 0.5 for s in (top, bot, left, right))
        if covered >= 3:
            windows.append({"box": [x / W, y / H, (x + w) / W, (y + h) / H]})
    # rimuove i duplicati (lo stesso riquadro trovato più volte)
    out: list[dict] = []
    for wd in windows:
        x0, y0, x1, y1 = wd["box"]
        if not any(abs(x0 - o["box"][0]) < 0.03 and abs(y0 - o["box"][1]) < 0.03 and
                   abs(x1 - o["box"][2]) < 0.03 and abs(y1 - o["box"][3]) < 0.03 for o in out):
            out.append(wd)
    return out


def _detect_clock(img: np.ndarray) -> dict | None:
    """L'orologio di sistema: testo nell'angolo in alto a destra."""
    h, w = img.shape[:2]
    x0, y0, x1, y1 = int(w * CLOCK_REGION[0]), int(h * CLOCK_REGION[1]), int(w * CLOCK_REGION[2]), int(h * CLOCK_REGION[3])
    region = img[y0:y1, x0:x1]
    if region.size == 0:
        return None
    texts = texts_in(region)
    # cerca un orario (pattern HH:MM)
    for t in texts:
        if ":" in t.get("text", ""):
            return {"box": [(x0 + t["box"][0] * (x1 - x0)) / w, (y0 + t["box"][1] * (y1 - y0)) / h,
                            (x0 + t["box"][2] * (x1 - x0)) / w, (y0 + t["box"][3] * (y1 - y0)) / h],
                    "text": t["text"]}
    return None


def _detect_cursor(img: np.ndarray) -> dict | None:
    """Il cursore del mouse: una forma triangolare bianca o nera."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # il cursore è un piccolo contorno con una forma caratteristica
    contours, _ = cv2.findContours(gray, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        # il cursore è piccolo (10-40 pixel) e ha un aspect ratio verticale
        if 10 <= w <= 40 and 10 <= h <= 40 and h > w:
            # controlla se è bianco o nero (il cursore standard)
            region = gray[y:y + h, x:x + w]
            mean_val = float(np.mean(region))
            if mean_val < 50 or mean_val > 200:
                return {"box": [x / img.shape[1], y / img.shape[0],
                                (x + w) / img.shape[1], (y + h) / img.shape[0]]}
    return None


def _detect_taskbar(img: np.ndarray) -> dict | None:
    """La barra delle applicazioni: una striscia in basso con icone."""
    h, w = img.shape[:2]
    taskbar = img[int(h * 0.92):, :]
    if taskbar.size == 0:
        return None
    # cerca icone:小 riquadri quadrati in fila
    gray = cv2.cvtColor(taskbar, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    icons = []
    for cnt in contours:
        x, y, bw, bh = cv2.boundingRect(cnt)
        if 16 <= bw <= 64 and 16 <= bh <= 64:
            icons.append([x / taskbar.shape[1], y / taskbar.shape[0],
                          (x + bw) / taskbar.shape[1], (y + bh) / taskbar.shape[0]])
    if len(icons) >= 2:
        return {"box": [0, 0.92, 1.0, 1.0], "icons": icons}
    return None


def run(case, job) -> dict:
    files = case.inputs("image", "video")
    if not files:
        raise RuntimeError("add a screenshot or a screen recording")
    signals: list[dict] = []
    media: list[dict] = []
    items: list[dict] = []
    scenes: list[dict] = []
    texts: list[dict] = []
    notes = ["A screen recording shows the desktop, not the mind: check the context before drawing "
             "conclusions about what the person was doing.",
             "A dark theme or a custom theme can hide the window borders and the taskbar."]
    iid = 0
    for k, (name, p) in enumerate(files):
        job.update(0.0, f"reading {name}")
        from ..ingest.file import iter_video, probe
        dur = probe(p).get("duration") or 0
        # processa il primo fotogramma (o l'immagine se è una foto)
        if dur:
            for t, rgb in iter_video(p, max_side=1280):
                img = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                break
        else:
            img = cm.imread(p)
        media.append(case.media(f"m{k}", name, p))
        job.update(0.3, f"analysing {name}")
        # cerca le finestre
        windows = _detect_windows(img)
        # cerca l'orologio
        clock = _detect_clock(img)
        # cerca il cursore
        cursor = _detect_cursor(img)
        # cerca la barra delle applicazioni
        taskbar = _detect_taskbar(img)
        # i segnali
        signals.append(cm.signal(f"{name}: windows", str(len(windows)),
                                 min(1, len(windows) / 5), "info"))
        if clock:
            signals.append(cm.signal(f"{name}: system clock", clock["text"], 0.5, "info",
                                     "the time shown by the operating system"))
        if cursor:
            signals.append(cm.signal(f"{name}: cursor", "visible", 0.5, "info",
                                     "where the mouse was pointing"))
        if taskbar:
            signals.append(cm.signal(f"{name}: taskbar", f"{len(taskbar['icons'])} icons",
                                     min(1, len(taskbar["icons"]) / 10), "info",
                                     "the applications open at the bottom"))
        # le ipotesi
        hyp = []
        if len(windows) > 3:
            hyp.append("Many windows open: possibly multitasking or busy.")
        if clock and len(windows) == 0:
            hyp.append("A clock but no windows: possibly a clean desktop or a fullscreen app.")
        if not hyp:
            hyp.append("Nothing strong: a typical desktop.")
        texts.append({"name": f"Hypotheses about {name}",
                      "text": "\n".join(f"- {h}" for h in hyp) +
                              "\n\nEvery hypothesis is a suggestion: check the video and the context."})
        # la scena 3D: le finestre nello schermo
        if windows:
            sc = cm.scene(f"Desktop · {name}", "Drag to rotate: the windows in 3D space.",
                          yaw=0, pitch=45)
            for w in windows:
                x0, y0, x1, y1 = w["box"]
                # proietta le 4 angolazioni su un piano 3D
                pts = [[x0 * 2 - 1, 0, y0 * 2 - 1], [x1 * 2 - 1, 0, y0 * 2 - 1],
                       [x1 * 2 - 1, 0, y1 * 2 - 1], [x0 * 2 - 1, 0, y1 * 2 - 1]]
                for i in range(4):
                    sc["lines"].append({"pts": [pts[i], pts[(i + 1) % 4]], "color": "#5CD6F0", "width": 2})
            scenes.append(sc)
        job.update(1.0)
    label = "SCREEN ANALYSED" if media else "NO SCREEN FOUND"
    tone = "ok" if media else "warn"
    return cm.result("screen", label, tone,
                     f"{len(files)} file(s): windows, clock, cursor, taskbar.",
                     signals=signals, media=media, items=items, scenes=scenes, texts=texts, notes=notes)
