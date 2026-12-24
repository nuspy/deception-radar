"""Microespressioni: coefficienti di espressione del volto (MediaPipe Face Landmarker, 52 blendshape),
picchi sotto i 500 ms che ilocchio nudo non vede. Timeline degli eventi, scena 3D del volto, note.
Le microespressioni di Ekman: felicità, tristezza, rabbia, sorpresa, disgusto, paura.
"""
from __future__ import annotations

import threading

import cv2
import numpy as np

from ..config import MODELS_DIR
from . import common as cm

_lock = threading.Lock()
_face = None

# le 52 coefficienti di MediaPipe: indici dei principali
EYEBROW_IN = [52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67]
EYEBROW_OUT = [68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83]
JAW_OPEN = [27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51]
LIP_CORNER = [61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91]

# mapping dei blendshape in emozioni (semplificato da Ekman)
EMOTIONS = {
    "felicità": [61, 62, 63, 64, 65, 66, 67],  # sorriso
    "tristezza": [1, 2, 3, 4],  # sopracciglia interne giù
    "rabbia": [5, 6, 7, 8],  # sopracciglia giù, labbra serrate
    "sorpresa": [27, 28, 29, 30],  # mascella aperta, sopracciglia su
    "disgusto": [31, 32, 33, 34],  # naso arricciato, labbro superiore su
    "paura": [35, 36, 37, 38],  # occhi spalancati, bocca aperta
}


def _load():
    global _face
    if _face is not None:
        return _face
    with _lock:
        if _face is None:
            from mediapipe.tasks.python import BaseOptions, vision
            path = MODELS_DIR / "face_landmarker.task"
            if not path.is_file():
                raise RuntimeError("face_landmarker.task missing: run python tools/download_models.py")
            opts = vision.FaceLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(path)),
                running_mode=vision.RunningMode.VIDEO, num_faces=1,
                output_face_blendshapes=True, output_facial_transformation_matrixes=True,
                min_face_detection_confidence=0.5)
            _face = vision.FaceLandmarker.create_from_options(opts)
        return _face


def _peaks(series: np.ndarray, threshold: float = 0.3, min_dur: float = 0.08, max_dur: float = 0.5) -> list[dict]:
    """I picchi sopra la soglia: [(start, end, peak_value, peak_idx)]."""
    if len(series) < 5:
        return []
    med = float(np.median(series))
    mad = float(np.median(np.abs(series - med))) + 1e-9
    thr = med + threshold * 1.4826 * mad
    out = []
    in_peak = False
    start = 0
    for i, v in enumerate(series):
        if v >= thr and not in_peak:
            start = i
            in_peak = True
        elif v < thr and in_peak:
            if i - start >= min_dur * 10 and i - start <= max_dur * 10:
                peak_idx = start + int(np.argmax(series[start:i]))
                out.append({"start": start / 10.0, "end": i / 10.0, "peak": float(series[peak_idx]), "peak_idx": peak_idx})
            in_peak = False
    return out


def run(case, job) -> dict:
    files = case.inputs("video")
    if not files:
        raise RuntimeError("add a video of the face")
    signals: list[dict] = []
    media: list[dict] = []
    items: list[dict] = []
    scenes: list[dict] = []
    texts: list[dict] = []
    notes = ["Microespressions are brief (<500 ms) and often involuntary: check them against the video "
             "before using them. A single microexpression does not prove an emotion.",
             "Lighting and camera angle affect blendshape coefficients: a dark video may miss them."]
    iid = 0
    for k, (name, p) in enumerate(files):
        job.update(0.0, f"reading {name}")
        from ..ingest.file import iter_video, probe
        import mediapipe as mp
        dur = probe(p).get("duration") or 0
        face = _load()
        # raccoglie i coefficienti per ogni fotogramma
        blendshape_series: dict[str, list[float]] = {e: [] for e in EMOTIONS}
        ts: list[float] = []
        frames_with = frames_tot = 0
        peak_blendshape = None
        peak_intensity = -1.0
        for t, rgb in iter_video(p, max_side=640):
            if job.cancel.is_set():
                break
            frames_tot += 1
            if frames_tot % 2:  # un frame su due basta
                continue
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
            try:
                res = face.detect_for_video(mp_img, int(t * 1000))
            except Exception:
                continue
            if res.face_blendshapes:
                frames_with += 1
                bs = res.face_blendshapes[0]
                ts.append(t)
                # calcola l'intensità di ogni emozione
                for emo, indices in EMOTIONS.items():
                    vals = [bs[i].score for i in indices if i < len(bs)]
                    intensity = float(np.mean(vals)) if vals else 0.0
                    blendshape_series[emo].append(intensity)
                    if intensity > peak_intensity:
                        peak_intensity = intensity
                        peak_blendshape = (t, emo, intensity, res.face_landmarks[0] if res.face_landmarks else None)
            if dur and frames_tot % 20 == 0:
                job.update(0.05 + 0.75 * min(1.0, t / dur), f"following the face in {name}")
        cov = frames_with / max(1, frames_tot // 2)
        if len(ts) < 10:
            signals.append(cm.signal(name, "face not followed", 0, "warn",
                                     "the face was not visible or the video was too dark"))
            media.append(case.media(f"v{k}", name, p))
            continue
        media.append(case.media(f"v{k}", name, p))
        job.update(0.85, f"looking for microexpressions in {name}")
        # cerca i picchi per ogni emozione
        events: list[dict] = []
        for emo, series in blendshape_series.items():
            peaks = _peaks(np.array(series), threshold=0.4, min_dur=0.08, max_dur=0.5)
            for pk in peaks:
                events.append({"t": pk["start"], "t1": pk["end"], "emo": emo, "intensity": pk["peak"]})
                iid += 1
                items.append({"id": iid, "media": f"v{k}", "t": pk["start"], "t1": pk["end"],
                              "title": f"Microexpression · {emo} ({pk['start']:.2f}–{pk['end']:.2f}s)",
                              "text": f"intensity {pk['peak']:.2f}, duration {(pk['end'] - pk['start'])*1000:.0f} ms",
                              "tone": "warn" if pk["peak"] > 0.6 else "info"})
        # i segnali
        signals.append(cm.signal(f"{name}: face followed", f"{round(100 * cov)}% of frames", cov,
                                 "ok" if cov > 0.6 else "warn"))
        signals.append(cm.signal(f"{name}: microexpressions", str(len(events)),
                                 min(1, len(events) / 10), "warn" if len(events) > 5 else "info",
                                 "brief (<500 ms) involuntary expressions"))
        # la scena 3D del volto al momento di intensità massima
        if peak_blendshape and peak_blendshape[3]:
            landmarks = peak_blendshape[3]
            sc = cm.scene(f"Face at peak {peak_blendshape[1]} · {name}",
                          "The face when the emotion was strongest: check the expression.",
                          yaw=0, pitch=0)
            # usa i primi 200 landmark per il profilo del volto
            pts = [[float(landmarks[i].x), float(-landmarks[i].y), float(landmarks[i].z)]
                   for i in range(min(200, len(landmarks)))]
            # semplice nuvola di punti
            for i, pt in enumerate(pts):
                color = "#FF9F43" if peak_blendshape[1] == "felicità" else "#5CD6F0"
                sc["points"].append({"p": pt, "color": color, "size": 2})
            scenes.append(sc)
        # le timeline delle emozioni
        timeline_sc = cm.scene(f"Emotion timeline · {name}",
                               "Drag to rotate: time across, intensity up, one lane per emotion.",
                               yaw=0, pitch=30)
        for i, emo in enumerate(EMOTIONS):
            z = (i - len(EMOTIONS) / 2) * 0.4
            series = np.array(blendshape_series[emo])
            pts = [[(ts[j] - ts[0]) / max(ts[-1] - ts[0], 1e-6) * 2 - 1,
                    float(np.clip(series[j], 0, 1)), z] for j in range(len(ts))]
            for j in range(1, len(pts)):
                timeline_sc["lines"].append({"pts": [pts[j - 1], pts[j]], "color": "#86A0B6", "width": 1})
        scenes.append(timeline_sc)
        job.update(1.0)
    label = "MICROEXPRESSIONS FOUND" if items else "NO MICROEXPRESSIONS"
    tone = "warn" if items else "info"
    return cm.result("micro", label, tone,
                     f"{len(files)} video(s): {len(items)} microexpressions detected.",
                     signals=signals, media=media, items=items, scenes=scenes, texts=texts, notes=notes)
