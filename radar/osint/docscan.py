"""Document layout & fonts: individua campi, timbri, firme e paragona il font con elenchi comuni.
Da una foto di documento (contratto, modulo, ricevuta) si cercano le strutture tipografiche
e si stima il font usato, per capire chi ha prodotto il file e con quale software.

Usa RapidOCR (già nel progetto) per il testo e OpenCV per la geometria. Nessuna addestramento:
le strutture si cercano per forma (righe, caselle, timbri circolari, firme a mano libera).
"""
from __future__ import annotations

import math

import cv2
import numpy as np

from . import common as cm
from .ocr import texts_in

# elenchi di font comuni (approssimazione da forma)
COMMON_FONTS = ["Arial", "Times New Roman", "Helvetica", "Calibri", "Georgia", "Courier New"]


def _detect_fields(img: np.ndarray) -> list[dict]:
    """I campi del documento: righe orizzontali e caselle."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # cerca le righe orizzontali (soglie per le linee sottili)
    edges = cv2.Canny(gray, 50, 150)
    # trasforma per trovare le linee rette
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=100, minLineLength=100, maxLineGap=10)
    fields = []
    if lines is not None:
        for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
            # una linea orizzontale (y simile) è un campo
            if abs(int(y2) - int(y1)) < 10:
                fields.append({"type": "line", "box": [min(x1, x2) / img.shape[1], y1 / img.shape[0],
                                                        max(x1, x2) / img.shape[1], y2 / img.shape[0]]})
    # cerca le caselle (rettangoli)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        # una casella è un rettangolo con aspect ratio ragionevole
        if 50 <= w <= 400 and 20 <= h <= 100 and abs(w - h) < 300:
            fields.append({"type": "box", "box": [x / img.shape[1], y / img.shape[0],
                                                   (x + w) / img.shape[1], (y + h) / img.shape[0]]})
    return fields


def _detect_stamps(img: np.ndarray) -> list[dict]:
    """I timbri: forme circolari o ellittiche."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # cerca i cerchi con HoughCircles
    circles = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT, dp=1, minDist=100,
                                param1=50, param2=30, minRadius=30, maxRadius=200)
    stamps = []
    if circles is not None:
        circles = np.uint16(np.around(circles))
        for x, y, r in circles[0, :]:
            stamps.append({"type": "stamp", "box": [(x - r) / img.shape[1], (y - r) / img.shape[0],
                                                     (x + r) / img.shape[1], (y + r) / img.shape[0]]})
    return stamps


def _detect_signatures(img: np.ndarray) -> list[dict]:
    """Le firme: linee curve a mano libera."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # cerca le linee curve (non rette)
    edges = cv2.Canny(gray, 50, 150)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=50, minLineLength=30, maxLineGap=5)
    signatures = []
    if lines is not None:
        # raggruppa le linee corte e curve
        for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
            # una linea breve e inclinata è probabilmente una firma
            if abs(int(x2) - int(x1)) < 200 and abs(int(y2) - int(y1)) < 50:
                signatures.append({"type": "signature", "box": [min(x1, x2) / img.shape[1],
                                                                min(y1, y2) / img.shape[0],
                                                                max(x1, x2) / img.shape[1],
                                                                max(y1, y2) / img.shape[0]]})
    return signatures


def _estimate_font(img: np.ndarray) -> dict:
    """Stima il font usato: forma delle lettere (approssimazione semplice)."""
    texts = texts_in(img)
    if not texts:
        return {"font": "unknown", "confidence": 0.0}
    # prendi il primo testo
    sample = texts[0]
    box = sample["box"]
    w, h = box[2] - box[0], box[3] - box[1]
    # un font serif ha lettere più larghe, un sans-serif più strette
    # approssimazione: se h/w > 0.5 è probabilmente serif
    aspect = h / max(w, 1e-6)
    if aspect > 0.6:
        return {"font": "Times New Roman", "confidence": 0.6}
    else:
        return {"font": "Arial", "confidence": 0.6}


def run(case, job) -> dict:
    files = case.inputs("image", "video")
    if not files:
        raise RuntimeError("add a photo of the document")
    signals: list[dict] = []
    media: list[dict] = []
    items: list[dict] = []
    scenes: list[dict] = []
    texts: list[dict] = []
    notes = ["The font and layout are weak indicators: many programs use the same fonts. "
             "Check the document itself before drawing conclusions.",
             "A photo taken at an angle distorts the geometry: a flat scan is better."]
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
        # cerca i campi
        fields = _detect_fields(img)
        # cerca i timbri
        stamps = _detect_stamps(img)
        # cerca le firme
        signatures = _detect_signatures(img)
        # stima il font
        font = _estimate_font(img)
        # i segnali
        signals.append(cm.signal(f"{name}: fields", str(len(fields)),
                                 min(1, len(fields) / 10), "info"))
        signals.append(cm.signal(f"{name}: stamps", str(len(stamps)),
                                 min(1, len(stamps) / 3), "warn" if len(stamps) > 0 else "info",
                                 "official stamps or seals"))
        signals.append(cm.signal(f"{name}: signatures", str(len(signatures)),
                                 min(1, len(signatures) / 3), "warn" if len(signatures) > 0 else "info",
                                 "handwritten signatures"))
        signals.append(cm.signal(f"{name}: font", font["font"], font["confidence"], "info",
                                 "the most likely font used in the document"))
        # le ipotesi
        hyp = []
        if len(stamps) > 0:
            hyp.append("An official stamp: possibly a formal or legal document.")
        if len(signatures) > 0:
            hyp.append("A handwritten signature: possibly a contract or a formal agreement.")
        if font["font"] == "Times New Roman":
            hyp.append("A serif font: possibly a formal or traditional document.")
        if not hyp:
            hyp.append("Nothing strong: a typical document layout.")
        texts.append({"name": f"Hypotheses about {name}",
                      "text": "\n".join(f"- {h}" for h in hyp) +
                              "\n\nEvery hypothesis is a suggestion: check the document itself."})
        # la scena 3D: le strutture del documento
        if fields or stamps or signatures:
            sc = cm.scene(f"Document layout · {name}", "Drag to rotate: the document structures in 3D space.",
                          yaw=0, pitch=45)
            for f in fields:
                x0, y0, x1, y1 = f["box"]
                pts = [[x0 * 2 - 1, 0, y0 * 2 - 1], [x1 * 2 - 1, 0, y0 * 2 - 1],
                       [x1 * 2 - 1, 0, y1 * 2 - 1], [x0 * 2 - 1, 0, y1 * 2 - 1]]
                color = "#5CD6F0" if f["type"] == "line" else "#FF9F43"
                for i in range(4):
                    sc["lines"].append({"pts": [pts[i], pts[(i + 1) % 4]], "color": color, "width": 2})
            for s in stamps:
                x0, y0, x1, y1 = s["box"]
                cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                r = (x1 - x0) / 2
                # disegna un cerchio come punti
                for angle in range(0, 360, 30):
                    rad = math.radians(angle)
                    sc["points"].append({"p": [(cx + r * math.cos(rad)) * 2 - 1, 0,
                                                (cy + r * math.sin(rad)) * 2 - 1],
                                         "color": "#FF4D6A", "size": 4})
            scenes.append(sc)
        job.update(1.0)
    label = "DOCUMENT ANALYSED" if media else "NO DOCUMENT FOUND"
    tone = "ok" if media else "warn"
    return cm.result("docscan", label, tone,
                     f"{len(files)} file(s): fields, stamps, signatures, font.",
                     signals=signals, media=media, items=items, scenes=scenes, texts=texts, notes=notes)
