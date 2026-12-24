"""Analisi dell'andatura: passo, simmetria, ritmo e punto di ingresso/uscita dall'inquadratura,
dallo scheletro del corpo (MediaPipe Pose Landmarker). Utile per «chi è entrato e quando» e per
confrontare due persone dal solo modo di camminare.

Nessun addestramento: le misure sono geometriche (distanze fra le anche, le ginocchia e le caviglie
normalizzate dalla larghezza delle spalle). Le ipotesi sul soggetto sono suggestioni marcate come tali.
"""
from __future__ import annotations

import math
import threading

import cv2
import numpy as np

from ..config import MODELS_DIR
from . import common as cm

POSE_EDGES = [(11, 12), (11, 13), (13, 15), (12, 14), (14, 16), (11, 23), (12, 24), (23, 24),
              (23, 25), (25, 27), (24, 26), (26, 28), (0, 11), (0, 12)]
L_SHO, R_SHO, L_HIP, R_HIP, L_KNE, R_KNE, L_ANK, R_ANK = 11, 12, 23, 24, 25, 26, 27, 28

_lock = threading.Lock()
_pose = None


def _load():
    global _pose
    if _pose is not None:
        return _pose
    with _lock:
        if _pose is None:
            from mediapipe.tasks.python import BaseOptions, vision
            path = MODELS_DIR / "pose_landmarker.task"
            if not path.is_file():
                raise RuntimeError("pose_landmarker.task missing: download it from "
                                   "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
                                   "pose_landmarker_lite/float16/1/pose_landmarker_lite.task")
            opts = vision.PoseLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(path)),
                running_mode=vision.RunningMode.VIDEO, num_poses=1,
                min_pose_detection_confidence=0.4)
            _pose = vision.PoseLandmarker.create_from_options(opts)
        return _pose


def _observe(lms) -> dict | None:
    """Misure normalizzate dalla larghezza delle spalle per un fotogramma."""
    if not lms or len(lms[0]) < 33:
        return None
    p = np.array([(m.x, m.y) for m in lms[0]], float)
    vis = np.array([m.visibility for m in lms[0]], float)
    sho_w = float(np.hypot(*(p[L_SHO] - p[R_SHO])))
    if sho_w < 1e-4:
        return None
    return {"p": p, "vis": vis, "w": sho_w}


def _stride_series(obs: list[dict]) -> dict:
    """Le misure del passo: frequenza, simmetria, lunghezza relativa, irregolarità."""
    n = len(obs)
    if n < 20:
        return {}
    # l'anca destra e la caviglia destra si alzano e si abbassano a ogni passo
    hip_y = np.array([o["p"][L_HIP][1] for o in obs])
    ankle_y = np.array([o["p"][L_ANK][1] for o in obs])
    ankle_x = np.array([o["p"][L_ANK][0] for o in obs])
    w = np.array([o["w"] for o in obs])
    # verticalità del bacino (il corpo sale e scende a ogni passo)
    bob = np.array([o["p"][L_HIP][1] - o["p"][L_SHO][1] for o in obs])
    # passo: la caviglia che si muove in avanti (differenza fra caviglie)
    leg_spread = np.abs(ankle_x - np.array([o["p"][R_ANK][0] for o in obs])) / w
    # conta i massimi locali della caviglia in avanti: un passo completo
    peaks = 0
    for i in range(2, n - 2):
        if leg_spread[i] >= leg_spread[i - 1] and leg_spread[i] >= leg_spread[i + 1] \
                and leg_spread[i] >= leg_spread[i - 2] and leg_spread[i] >= leg_spread[i + 2]:
            if leg_spread[i] > 0.3:
                peaks += 1
    dur = n / 15.0  # un frame su due a ~15 fps: stima della durata
    freq = peaks / max(dur, 1e-6)
    # simmetria: la differenza fra le due caviglie nella verticalità
    asym = float(np.std(ankle_y - np.array([o["p"][R_ANK][1] for o in obs]) - np.median(ankle_y - np.array([o["p"][R_ANK][1] for o in obs]))) / (w.mean() + 1e-9))
    return {"steps": peaks, "freq": round(freq, 2), "spread": round(float(np.mean(leg_spread)), 3),
            "bob": round(float(np.std(bob) / w.mean()), 3), "asym": round(asym, 3),
            "frames": n}


def _skeleton_scene(obs: dict, title: str, hint: str) -> dict:
    sc = cm.scene(title, hint, yaw=0, pitch=0)
    mid = np.mean(obs["p"][[L_HIP, R_HIP]], axis=0)
    w = obs["w"] or 1.0

    def pt(i: int) -> list[float]:
        if obs["vis"][i] < 0.5:
            return [0.0, 0.0, 0.0]
        x, y = obs["p"][i]
        return [float((x - mid[0]) / w * 1.5), float(-(y - mid[1]) / w * 1.5), 0.0]

    for a, b in POSE_EDGES:
        sc["lines"].append({"pts": [pt(a), pt(b)], "color": "#86A0B6", "width": 2})
    for i in (L_KNE, R_KNE, L_ANK, R_ANK, L_HIP, R_HIP):
        sc["points"].append({"p": pt(i), "color": "#FF9F43", "size": 4})
    return sc


def run(case, job) -> dict:
    files = case.inputs("video")
    if not files:
        raise RuntimeError("add a video of the person walking")
    signals: list[dict] = []
    media: list[dict] = []
    items: list[dict] = []
    scenes: list[dict] = []
    texts: list[dict] = []
    notes = ["The gait is a strong indicator of identity only in the hands of an expert: "
             "these are measurements to compare, not a proof.",
             "A side view of the whole body gives far more than a frontal one."]
    iid = 0
    for k, (name, p) in enumerate(files):
        job.update(0.0, f"reading {name}")
        from ..ingest.file import iter_video, probe
        import mediapipe as mp
        dur = probe(p).get("duration") or 0
        pose = _load()
        obs_list: list[dict] = []
        first_seen = last_seen = None
        for t, rgb in iter_video(p, max_side=640):
            if job.cancel.is_set():
                break
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
            try:
                res = pose.detect_for_video(mp_img, int(t * 1000))
            except Exception:
                continue
            if res.pose_landmarks:
                o = _observe(res.pose_landmarks)
                if o:
                    obs_list.append(o)
                    if first_seen is None:
                        first_seen = t
                    last_seen = t
            if dur and (dur and (t / dur) * 100 % 10 < 1):
                job.update(0.05 + 0.75 * min(1.0, t / dur), f"following the body in {name}")
        if len(obs_list) < 20:
            signals.append(cm.signal(name, "body not followed", 0, "warn",
                                     "the whole body was not visible: film from the side, far away"))
            media.append(case.media(f"v{k}", name, p))
            continue
        media.append(case.media(f"v{k}", name, p))
        job.update(0.85, f"measuring the gait in {name}")
        st = _stride_series(obs_list)
        if not st:
            signals.append(cm.signal(name, "no steps found", 0, "warn",
                                     "the person was standing still or the video was too short"))
            continue
        # ingresso e uscita dall'inquadratura
        signals.append(cm.signal(f"{name}: entered", f"{first_seen:.1f}s", min(1, first_seen / max(dur, 1)), "info"))
        signals.append(cm.signal(f"{name}: left", f"{last_seen:.1f}s", min(1, last_seen / max(dur, 1)), "info"))
        signals.append(cm.signal(f"{name}: step frequency", f"{st['freq']} steps/s",
                                 min(1, st["freq"] / 3), "info",
                                 "how often the feet alternate: a normal walk is 1.5-2.5"))
        signals.append(cm.signal(f"{name}: stride", f"{st['spread']}",
                                 min(1, st["spread"] / 1.5), "info",
                                 "how far the feet go apart, relative to the shoulders"))
        signals.append(cm.signal(f"{name}: body bob", f"{st['bob']}",
                                 min(1, st["bob"] / 0.1), "warn" if st["bob"] > 0.05 else "info",
                                 "how much the hips rise and fall: a heavy or tired walk"))
        signals.append(cm.signal(f"{name}: asymmetry", f"{st['asym']}",
                                 min(1, st["asym"] / 0.5), "warn" if st["asym"] > 0.2 else "info",
                                 "the difference between the two legs: an injury or a limp"))
        # la scena 3D: le caviglie nel tempo
        sc = cm.scene(f"Gait · {name}", "Drag to rotate: time across, ankle height up, one lane per foot.",
                      yaw=0, pitch=30)
        for side in range(2):
            z = -0.5 if side == 0 else 0.5
            idx = L_ANK if side == 0 else R_ANK
            pts = [[i / max(len(obs_list) - 1, 1) * 2 - 1,
                    float(-obs_list[i]["p"][idx][1] / obs_list[i]["w"]), z]
                   for i in range(len(obs_list))]
            for i in range(1, len(pts)):
                sc["lines"].append({"pts": [pts[i - 1], pts[i]],
                                     "color": "#5CD6F0" if side == 0 else "#FF9F43", "width": 2})
        scenes.append(sc)
        # lo scheletro al momento del passo più largo
        if obs_list:
            widest = max(range(len(obs_list)), key=lambda i: abs(obs_list[i]["p"][L_ANK][0] - obs_list[i]["p"][R_ANK][0]))
            scenes.append(_skeleton_scene(obs_list[widest], f"Widest stride · {name}",
                                          "The body when the legs were furthest apart: check the posture."))
        # le ipotesi
        hyp = []
        if st["asym"] > 0.2:
            hyp.append("Marked asymmetry: possibly an injury, a limp, or carrying something in one hand.")
        if st["bob"] > 0.05:
            hyp.append("A heavy body bob: possibly tired, in a hurry, or carrying a load.")
        if st["freq"] > 2.5:
            hyp.append("A fast cadence: possibly in a hurry or nervous.")
        if not hyp:
            hyp.append("Nothing strong: a regular, balanced walk.")
        texts.append({"name": f"Hypotheses about the walk in {name}",
                      "text": "\n".join(f"- {h}" for h in hyp) +
                              "\n\nEvery hypothesis is a suggestion: check the video and the context."})
        job.update(1.0)
    label = "GAIT MEASURED" if scenes else "NO GAIT FOUND"
    tone = "ok" if scenes else "warn"
    return cm.result("gait", label, tone,
                     f"{len(files)} video(s): step frequency, stride and asymmetry.",
                     signals=signals, media=media, items=items, scenes=scenes, texts=texts, notes=notes)
