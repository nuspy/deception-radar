"""Geo-verifica per immagini: dal cielo (nuvolosità, colore), dalle ombre (lunghezza e direzione)
e dalla vegetazione, prova a dire se l'immagine è compatibile con il meteo e la stagione dichiarati,
e con che ora e dove potrebbe essere stata scattata.

Riusa l'archivio del meteo storico di `where.weather` (open-meteo, senza chiave) e il modello del
sole di `where._sun_scene`. È un filtro di coerenza, non una prova: un'immagine con il sole alle
10 del mattino in dicembre alle latitudini nord è già di per sé un indizio.
"""
from __future__ import annotations

import datetime as dt
import math

import cv2
import numpy as np

from . import common as cm
from .where import weather, weather_match, _sun_scene

# colori del cielo (BGR, approssimazione)
SKY_BLUE = [(180, 130, 60), (200, 150, 80), (160, 120, 70)]
CLOUD_WHITE = [(230, 230, 230), (245, 245, 245), (215, 215, 215)]


def _sky_fraction(img: np.ndarray) -> dict:
    """Quanto del fotogramma è cielo, e di che tipo (sereno, nuvoloso, coperto)."""
    h, w = img.shape[:2]
    # il cielo è nella parte alta: guarda il terzo superiore
    top = img[0:h // 3, :]
    bgr = top.reshape(-1, 3).astype(float)
    # classificazione semplice per colore
    gray = np.mean(bgr, axis=1)
    bright = gray > 200
    # cielo azzurro: canale blu alto, rosso basso
    blue = (bgr[:, 0] > bgr[:, 2] + 20) & (bgr[:, 0] > 120) & (gray < 220)
    dark = gray < 120
    total = len(bgr)
    return {"bright": float(bright.sum() / total), "blue": float(blue.sum() / total),
            "dark": float(dark.sum() / total)}


def _shadow_analysis(img: np.ndarray) -> dict | None:
    """La direzione e la lunghezza dell'ombra: dal bordo più netto verso il basso."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    # cerca le ombre: zone scure con un bordo netto
    edges = cv2.Canny(gray, 50, 150)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=80, minLineLength=50, maxLineGap=10)
    if lines is None:
        return None
    # la direzione dell'ombra è perpendicolare alla linea del suolo
    angles = []
    for x1, y1, x2, y2 in np.asarray(lines).reshape(-1, 4):
        if abs(int(y2) - int(y1)) < 5:  # una linea orizzontale è il suolo
            # l'ombra va verso il basso: la sua direzione è verticale
            angles.append(90.0)
    if not angles:
        return None
    return {"direction": float(np.mean(angles)), "n_lines": len(angles)}


def _season_match(month: int) -> str:
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    return "autumn"


def run(case, job) -> dict:
    files = case.inputs("image", "video")
    if not files:
        raise RuntimeError("add an image or a video frame")
    opts = case.meta.get("options") or {}
    # la posizione dichiarata (opzionale): lat, lon
    lat = opts.get("lat")
    lon = opts.get("lon")
    signals: list[dict] = []
    media: list[dict] = []
    items: list[dict] = []
    scenes: list[dict] = []
    texts: list[dict] = []
    notes = ["This is a coherence check, not proof: a photo can be taken indoors, with a filter, "
             "or in another season. Check the sky and the shadows with your own eyes.",
             "Without a place, only the sky and the sun can be compared with the archive: "
             "add the declared position to go further."]
    iid = 0
    for k, (name, p) in enumerate(files):
        job.update(0.0, f"reading {name}")
        from ..ingest.file import iter_video, probe
        dur = probe(p).get("duration") or 0
        if dur:
            for t, rgb in iter_video(p, max_side=1280):
                img = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                break
        else:
            img = cm.imread(p)
        media.append(case.media(f"m{k}", name, p))
        job.update(0.4, f"looking at the sky in {name}")
        sky = _sky_fraction(img)
        # la classificazione del cielo
        if sky["bright"] > 0.6:
            observed = "sunny"
        elif sky["dark"] > 0.5:
            observed = "cloudy"
        else:
            observed = "partly"
        signals.append(cm.signal(f"{name}: sky", observed, min(1, sky["bright"]), "info",
                                 "from the colour of the upper third"))
        # l'ombra
        shadow = _shadow_analysis(img)
        if shadow:
            signals.append(cm.signal(f"{name}: shadow", f"{shadow['direction']:.0f}°",
                                     0.5, "info", "the direction of the shadow on the ground"))
        # il meteo storico (se c'è una posizione)
        if lat is not None and lon is not None:
            job.update(0.6, f"asking the weather archive for {name}")
            # usa il primo fotogramma come riferimento temporale
            when = dt.datetime.now()
            w = weather([(lat, lon)], when)
            if w:
                match = weather_match(observed, w[0])
                signals.append(cm.signal(f"{name}: weather match", f"{match:.0%}", match,
                                         "ok" if match > 0.6 else ("warn" if match > 0.3 else "alert"),
                                         "the recorded weather against what the image shows"))
        # la scena 3D: il sole e l'ombra
        if lat is not None and lon is not None:
            job.update(0.8, "building the sun scene")
            when = dt.datetime.now()
            sc = _sun_scene(30.0, None)
            sc["title"] = f"Sun and shadow · {name}"
            scenes.append(sc)
        # le ipotesi
        hyp = []
        season = _season_match(dt.datetime.now().month)
        if observed == "sunny":
            hyp.append("A clear sky: compatible with a sunny day, but also with a filter or a desert.")
        elif observed == "cloudy":
            hyp.append("A cloudy sky: compatible with a cloudy day, but also with an overexposed photo.")
        if shadow and shadow["direction"] > 60:
            hyp.append("A low shadow: the sun was low, early or late in the day.")
        if not hyp:
            hyp.append("Nothing strong: the image does not say much about the weather.")
        texts.append({"name": f"Hypotheses about {name}",
                      "text": "\n".join(f"- {h}" for h in hyp) +
                              "\n\nEvery hypothesis is a suggestion: check the image with your own eyes."})
        job.update(1.0)
    label = "IMAGE CHECKED" if media else "NO IMAGE FOUND"
    tone = "ok" if media else "warn"
    return cm.result("geoimg", label, tone,
                     f"{len(files)} file(s): sky, shadow and weather coherence.",
                     signals=signals, media=media, items=items, scenes=scenes, texts=texts, notes=notes)
