"""Body language: postura, gesti, autocontatti e immobilità dallo scheletro del video, e le ipotesi
sul pensiero che se ne possono trarre — con la cautela del caso.

MediaPipe Pose Landmarker segue 33 punti del corpo (il modello `pose_landmarker.task`, scaricato
da Google, Apache 2.0). Da lì: il ritmo delle mani, i gesti verso l'alto, le mani sul volto o sul
petto (autocontatti, «adattatori»), l'inclinazione del busto, quanto la persona sta ferma.
Le ipotesi sul pensiero (calma, tensione, interesse) sono suggestioni marcate come tali: il
linguaggio del corpo non dice cosa pensa una persona, e le stesse gestualità significato diverso
in culture e persone diverse. Da verificare a occhio, sempre.
"""
from __future__ import annotations

import math
import threading

import cv2
import numpy as np

from ..config import MODELS_DIR
from . import common as cm

# spigoli dello scheletro (indici MediaPipe Pose, 33 punti)
POSE_EDGES = [(11, 12), (11, 13), (13, 15), (12, 14), (14, 16), (11, 23), (12, 24), (23, 24),
              (23, 25), (25, 27), (24, 26), (26, 28), (0, 11), (0, 12)]
NOSE, L_SHO, R_SHO, L_WRI, R_WRI, L_HIP, R_HIP = 0, 11, 12, 15, 16, 23, 24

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
    """Le misure di un fotogramma: punti normalizzati e grandezzerelative alle spalle."""
    if not lms or len(lms[0]) < 33:
        return None
    p = np.array([(m.x, m.y) for m in lms[0]], float)
    vis = np.array([m.visibility for m in lms[0]], float)
    sho_w = float(np.hypot(*(p[L_SHO] - p[R_SHO])))
    if sho_w < 1e-4:
        return None
    torso = float(np.hypot(*(np.mean(p[[L_HIP, R_HIP]], axis=0) - np.mean(p[[L_SHO, R_SHO]], axis=0))))
    if torso < 1e-4:
        return None
    up = np.array([p[L_SHO], p[R_SHO]]).min(axis=0)
    return {"p": p, "vis": vis, "w": sho_w, "torso": torso,
            "wrist_l": p[L_WRI], "wrist_r": p[R_WRI], "nose": p[NOSE],
            "up": up, "raised_l": float(up[1] - p[L_WRI][1]), "raised_r": float(up[1] - p[R_WRI][1]),
            "self_l": float(np.hypot(*(p[L_WRI] - p[NOSE]))), "self_r": float(np.hypot(*(p[R_WRI] - p[NOSE]))),
            "lean": float((p[NOSE][0] - np.mean(p[[L_HIP, R_HIP]], axis=0)[0]) / torso),
            "tilt": math.degrees(math.atan2(float(p[R_SHO][1] - p[L_SHO][1]), float(p[R_SHO][0] - p[L_SHO][0])))}


def _peaks(values: np.ndarray, prominence: float = 0.5) -> list[int]:
    """Massimi locali con una prominenza minima (le onde della mano)."""
    out = []
    for i in range(2, len(values) - 2):
        if values[i] >= values[i - 1] and values[i] >= values[i + 1] \
                and values[i] >= values[i - 2] and values[i] >= values[i + 2]:
            left = values[max(0, i - 10):i].min() if i > 0 else values[i]
            right = values[i + 1:min(len(values), i + 11)].min()
            if values[i] - max(left, right) >= prominence:
                out.append(i)
    return out


def _skeleton_scene(obs: dict, title: str, hint: str) -> dict:
    """Lo scheletro in 3D: rispetto ai fianchi, largo una larghezza di spalle."""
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
    for i in (L_SHO, R_SHO, L_HIP, R_HIP, L_WRI, R_WRI, NOSE):
        sc["points"].append({"p": pt(i), "color": "#FF9F43" if i in (L_WRI, R_WRI) else "#5CD6F0",
                             "size": 4 if i in (L_WRI, R_WRI) else 2.5})
    return sc


def run(case, job) -> dict:
    files = case.inputs("video")
    if not files:
        raise RuntimeError("add a video of the person")
    signals: list[dict] = []
    media: list[dict] = []
    items: list[dict] = []
    scenes: list[dict] = []
    texts: list[dict] = []
    notes = ["Thoughts are not read from the body: these are hypotheses to check against the video "
             "and the context. The same gesture means different things in different people and cultures.",
             "A framing that shows the whole upper body gives far more than a close-up of the face."]
    iid = 0
    for k, (name, p) in enumerate(files):
        job.update(0.0, f"reading {name}")
        from ..ingest.file import iter_video, probe
        import mediapipe as mp
        dur = probe(p).get("duration") or 0
        pose = _load()
        obs_list: list[dict] = []
        ts: list[float] = []
        frames_with = frames_tot = 0
        peak_obs = None
        peak_raised = -1.0
        for t, rgb in iter_video(p, max_side=640):
            if job.cancel.is_set():
                break
            frames_tot += 1
            if frames_tot % 2:
                continue
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
            try:
                res = pose.detect_for_video(mp_img, int(t * 1000))
            except Exception:
                continue
            if res.pose_landmarks:
                o = _observe(res.pose_landmarks)
                if o:
                    frames_with += 1
                    obs_list.append(o)
                    ts.append(t)
                    if max(o["raised_l"], o["raised_r"]) > peak_raised:
                        peak_raised = max(o["raised_l"], o["raised_r"])
                        peak_obs = o
            if dur and frames_tot % 20 == 0:
                job.update(0.05 + 0.75 * min(1.0, t / dur), f"following the body in {name}")
        cov = frames_with / max(1, frames_tot // 2)
        if len(obs_list) < 10:
            signals.append(cm.signal(name, "body not followed", 0, "warn",
                                     "the person was not visible enough: film the upper body"))
            media.append(case.media(f"v{k}", name, p))
            continue
        media.append(case.media(f"v{k}", name, p))
        job.update(0.85, f"measuring {name}")
        # le misure lungo il tempo
        dur_t = max(ts[-1] - ts[0], 1e-6)
        n = len(obs_list)
        wrist = np.array([o["wrist_l"] for o in obs_list] + [o["wrist_r"] for o in obs_list])
        wscale = np.array([o["w"] for o in obs_list] * 2)
        speeds = np.linalg.norm(np.diff(wrist.reshape(2, n, 2), axis=1), axis=2) / (wscale.reshape(2, n - 1) + 1e-9) \
            / np.maximum(np.diff(ts), 1e-3)
        mean_speed = float(np.mean(speeds)) if speeds.size else 0.0
        raised = np.array([max(o["raised_l"], o["raised_r"]) for o in obs_list]) / \
            np.array([o["w"] for o in obs_list] or [1.0])
        gestures = _peaks(np.nan_to_num(raised), prominence=0.6)
        selftouch = np.array([min(o["self_l"], o["self_r"]) for o in obs_list]) / \
            np.array([o["w"] for o in obs_list] or [1.0])
        self_frames = int((selftouch < 0.9).sum())
        self_rate = self_frames / n
        # immobilità: mano lenta per più di un mezzo secondo
        still = float(np.mean(speeds < 0.35)) if speeds.size else 0.0
        tilt = np.array([o["tilt"] for o in obs_list])
        lean = np.array([o["lean"] for o in obs_list])
        tilt_std = float(np.std(tilt))
        # gli eventi: gesti e autocontatti come punti da riascoltare
        for gi in gestures[:20]:
            iid += 1
            items.append({"id": iid, "media": f"v{k}", "t": ts[gi],
                          "title": f"Gesture · hand up at {ts[gi]:.1f}s",
                          "text": "the hand went up and came down: check what it pointed at or underlined",
                          "tone": "ok" if raised[gi] > 1.5 else "info"})
        si = 0
        while si < n:
            if selftouch[si] < 0.9:
                j = si
                while j < n and selftouch[j] < 0.9:
                    j += 1
                if ts[j - 1] - ts[si] > 0.4:
                    iid += 1
                    items.append({"id": iid, "media": f"v{k}", "t": ts[si], "t1": ts[j - 1],
                                  "title": f"Hand to the face · {ts[si]:.1f}–{ts[j - 1]:.1f}s",
                                  "text": "a self-contact: it can soothe, it can hide, it can be a habit",
                                  "tone": "warn"})
                si = j
            else:
                si += 1
        # lescene 3D: le traiettorie delle mani nel tempo e lo scheletro al gesto più alto
        hand_sc = cm.scene(f"Hands in time · {name}", "Drag to rotate: time across, hand height up, "
                           "one lane per hand. A peak is a gesture.", yaw=0, pitch=35)
        for side in range(2):
            z = -0.6 if side == 0 else 0.6
            pts = [[(ts[i] - ts[0]) / dur_t * 2 - 1,
                    float(np.clip(raised[i], -0.5, 3.0) / 3.0), z] for i in range(n)]
            for i in range(1, n):
                hand_sc["lines"].append({"pts": [pts[i - 1], pts[i]], "color": "#5CD6F0" if side == 0 else "#FF9F43",
                                         "width": 2})
            for gi in gestures:
                hand_sc["points"].append({"p": pts[gi], "color": "#FF4D6A", "size": 5, "label": "gesture"})
        scenes.append(hand_sc)
        if peak_obs is not None and peak_raised > 0.8:
            scenes.append(_skeleton_scene(peak_obs, f"Body at the highest gesture · {name}",
                                          "The skeleton when the hand was highest: check the posture."))
        # i segnali
        rate = len(gestures) / dur_t
        signals.append(cm.signal(f"{name}: gestures", f"{len(gestures)} · {rate:.2f}/s",
                                 min(1, rate / 2), "warn" if rate > 1 else "info",
                                 "how often the hands go up: energy, emphasis, or nervousness"))
        signals.append(cm.signal(f"{name}: hand speed", f"{mean_speed:.2f} w/s",
                                 min(1, mean_speed / 2), "info"))
        signals.append(cm.signal(f"{name}: self-touch", f"{round(100 * self_rate)}% of frames",
                                 min(1, self_rate * 2), "warn" if self_rate > 0.25 else "info",
                                 "hands to the face or head: it can soothe or hide"))
        signals.append(cm.signal(f"{name}: stillness", f"{round(100 * still)}%", still,
                                 "ok" if still > 0.5 else "info",
                                 "a still body is at ease or controlled; a fidgeting one is not"))
        signals.append(cm.signal(f"{name}: posture", f"tilt {round(tilt_std * 10)}° var",
                                 min(1, tilt_std / 10), "info",
                                 "how much the torso moves: rigidity or liveliness"))
        signals.append(cm.signal(f"{name}: body followed", f"{round(100 * cov)}% of frames", cov,
                                 "ok" if cov > 0.6 else "warn"))
        # le ipotesi sul pensiero, marcate come tali
        hyp: list[str] = []
        if rate > 0.8:
            hyp.append("Busy hands: possibly engaged, excited or under tension (gestures/s).")
        if self_rate > 0.25:
            hyp.append("Frequent self-touch: possibly soothing itself, or hiding the mouth (rate of frames).")
        if still > 0.6 and tilt_std < 1.5:
            hyp.append("Very still and stable: possibly calm, or holding itself back.")
        if float(np.median(lean)) > 0.15:
            hyp.append("Leaning forward: possibly interest or confrontation (nose vs hips).")
        if not hyp:
            hyp.append("Nothing strong: the body looks at ease, or the video does not show enough.")
        texts.append({"name": f"Hypotheses about the person in {name} (not conclusions)",
                      "text": "\n".join(f"- {h}" for h in hyp) +
                              "\n\nEvery hypothesis is a suggestion: check it against the video, "
                              "the context and what the person says."})
        job.update(1.0)
    label = "BODY READ" if items or texts else "NO BODY FOUND"
    tone = "ok" if items or texts else "warn"
    return cm.result("body", label, tone,
                     f"{len(files)} video(s): posture, gestures and hypotheses.",
                     signals=signals, media=media, items=items, scenes=scenes, texts=texts, notes=notes)
