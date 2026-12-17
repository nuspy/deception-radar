"""Volti: punti, espressioni, posa, sguardo, persone, mani, colore della pelle.

MediaPipe Face Landmarker (478 punti, 52 coefficienti di espressione, matrice di posa) in
modalità VIDEO. Sopra ci sono:
- l'inseguimento dei volti da un fotogramma all'altro (sovrapposizione dei riquadri);
- le «persone»: una firma geometrica del volto (rapporti tra distanze di punti stabili,
  misurata solo a volto quasi frontale) riconosce la stessa persona dopo uno stacco di
  inquadratura, così il soggetto resta lo stesso anche nelle interviste montate;
- le mani (MediaPipe Hand Landmarker, un fotogramma ogni tre) per «mano sul volto»;
- il colore medio della pelle di fronte e guance, che serve al battito (rPPG).
"""
from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field

import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python import vision

from ..config import MODELS_DIR

BLENDSHAPES = [
    "_neutral", "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight",
    "cheekPuff", "cheekSquintLeft", "cheekSquintRight", "eyeBlinkLeft", "eyeBlinkRight",
    "eyeLookDownLeft", "eyeLookDownRight", "eyeLookInLeft", "eyeLookInRight", "eyeLookOutLeft",
    "eyeLookOutRight", "eyeLookUpLeft", "eyeLookUpRight", "eyeSquintLeft", "eyeSquintRight",
    "eyeWideLeft", "eyeWideRight", "jawForward", "jawLeft", "jawOpen", "jawRight", "mouthClose",
    "mouthDimpleLeft", "mouthDimpleRight", "mouthFrownLeft", "mouthFrownRight", "mouthFunnel",
    "mouthLeft", "mouthLowerDownLeft", "mouthLowerDownRight", "mouthPressLeft", "mouthPressRight",
    "mouthPucker", "mouthRight", "mouthRollLower", "mouthRollUpper", "mouthShrugLower",
    "mouthShrugUpper", "mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft", "mouthStretchRight",
    "mouthUpperUpLeft", "mouthUpperUpRight", "noseSneerLeft", "noseSneerRight",
]
BS = {n: i for i, n in enumerate(BLENDSHAPES)}

# punti per la firma della persona: angoli degli occhi, naso, bocca, mento, ovale
_SIG = [33, 133, 362, 263, 1, 4, 61, 291, 152, 10, 234, 454, 168, 2, 0, 17]
_SIG_PAIRS = [(a, b) for i, a in enumerate(_SIG) for b in _SIG[i + 1:]]

# regioni della pelle per il battito: fronte e due guance (poligoni di punti)
_FOREHEAD = [109, 10, 338, 337, 9, 108]
_CHEEK_R = [116, 117, 118, 101, 205, 187, 123]
_CHEEK_L = [345, 346, 347, 330, 425, 411, 352]


@dataclass
class FaceObs:
    lm: np.ndarray          # (478, 3) coordinate normalizzate dell'immagine
    bs: np.ndarray          # (52,)
    pose: np.ndarray        # (3,) yaw, pitch, roll in gradi
    bbox: np.ndarray        # (4,) x0, y0, x1, y1 normalizzati
    gaze: np.ndarray        # (2,) orizzontale, verticale dell'iride nell'occhio (-1..1)
    track: int = -1
    person: int = -1
    rgb: np.ndarray | None = None
    hand: bool = False


@dataclass
class _Track:
    id: int
    bbox: np.ndarray
    last_t: float
    person: int = -1
    sig_sum: np.ndarray | None = None
    sig_n: int = 0
    emb_sum: np.ndarray | None = None
    emb_n: int = 0
    frames: int = 0


@dataclass
class Person:
    id: int
    sig: np.ndarray
    n: int
    seconds: float = 0.0
    speaking_seconds: float = 0.0
    emb: np.ndarray | None = None


SFACE = "face_recognition_sface_2021dec.onnx"
SAME_PERSON = 0.363  # somiglianza del coseno SFace oltre la quale è la stessa persona (soglia di OpenCV)
# un volto della traccia così diverso dalla traccia stessa è un'altra persona (stacco non visto)
TRACK_BREAK = 0.2
# distanza di Bhattacharyya tra gli istogrammi di due fotogrammi oltre la quale c'è uno stacco
CUT = 0.3


def _hist(rgb: np.ndarray) -> np.ndarray:
    small = cv2.resize(rgb, (96, 54), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)
    h = cv2.calcHist([hsv], [0, 1, 2], None, [8, 4, 4], [0, 180, 0, 256, 0, 256])
    return cv2.normalize(h, h).flatten()


def _pose(matrix: np.ndarray) -> np.ndarray:
    r = matrix[:3, :3]
    sy = math.sqrt(r[0, 0] ** 2 + r[1, 0] ** 2)
    pitch = math.degrees(math.atan2(r[2, 1], r[2, 2]))
    yaw = math.degrees(math.atan2(-r[2, 0], sy))
    roll = math.degrees(math.atan2(r[1, 0], r[0, 0]))
    return np.array([yaw, pitch, roll], np.float32)


def _gaze(lm: np.ndarray, w: int, h: int) -> np.ndarray:
    """Posizione dell'iride dentro l'occhio, media dei due occhi: x a destra dell'immagine, y in basso."""
    p = lm[:, :2] * np.array([w, h], np.float32)
    out = []
    for outer, inner, up, down, iris in ((33, 133, 159, 145, 468), (263, 362, 386, 374, 473)):
        a, b = p[outer], p[inner]
        axis = b - a
        width = float(np.linalg.norm(axis)) + 1e-6
        u = axis / width
        mid = (a + b) / 2
        d = p[iris] - mid
        gx = float(np.dot(d, u)) / (width / 2)
        lid_mid = (p[up] + p[down]) / 2
        gy = float(np.dot(p[iris] - lid_mid, np.array([-u[1], u[0]]))) / (width / 2)
        # nell'occhio sinistro l'asse esterno→interno va verso sinistra dell'immagine:
        # si gira il segno di entrambe le componenti per avere x a destra e y in basso
        if outer == 263:
            gx, gy = -gx, -gy
        out.append((gx, gy))
    g = np.mean(np.array(out, np.float32), axis=0)
    return np.clip(g, -1.5, 1.5)


def _signature(lm: np.ndarray, w: int, h: int) -> np.ndarray:
    p = lm[:, :2] * np.array([w, h], np.float32)
    iod = float(np.linalg.norm(p[33] - p[263])) + 1e-6
    v = np.array([np.linalg.norm(p[a] - p[b]) / iod for a, b in _SIG_PAIRS], np.float32)
    return v


def _iou(a: np.ndarray, b: np.ndarray) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def _skin_rgb(rgb: np.ndarray, lm: np.ndarray) -> np.ndarray | None:
    h, w = rgb.shape[:2]
    p = (lm[:, :2] * np.array([w, h])).astype(np.int32)
    x0, y0 = np.maximum(p.min(axis=0) - 2, 0)
    x1, y1 = np.minimum(p.max(axis=0) + 2, [w - 1, h - 1])
    if x1 - x0 < 20 or y1 - y0 < 20:
        return None
    crop = rgb[y0:y1, x0:x1]
    mask = np.zeros(crop.shape[:2], np.uint8)
    off = np.array([x0, y0])
    for poly in (_FOREHEAD, _CHEEK_R, _CHEEK_L):
        cv2.fillConvexPoly(mask, p[poly] - off, 255)
    if mask.sum() < 255 * 50:
        return None
    return np.array(cv2.mean(crop, mask=mask)[:3], np.float32)


class FaceAnalyzer:
    """Un'istanza per sorgente: MediaPipe in modalità VIDEO vuole tempi crescenti."""

    def __init__(self, max_faces: int = 4, hands: bool = True, rppg: bool = True) -> None:
        opts = vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(MODELS_DIR / "face_landmarker.task")),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=max_faces,
            min_face_detection_confidence=0.5,
            min_face_presence_confidence=0.5,
            min_tracking_confidence=0.5,
            output_face_blendshapes=True,
            output_facial_transformation_matrixes=True,
        )
        self._face = vision.FaceLandmarker.create_from_options(opts)
        self._hands = None
        if hands and (MODELS_DIR / "hand_landmarker.task").is_file():
            hopts = vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(MODELS_DIR / "hand_landmarker.task")),
                running_mode=vision.RunningMode.VIDEO, num_hands=2,
                min_hand_detection_confidence=0.5)
            self._hands = vision.HandLandmarker.create_from_options(hopts)
        self.rppg = rppg
        # identità: SFace (OpenCV, Apache 2.0) se il modello c'è, altrimenti la firma geometrica
        self._sf = None
        if (MODELS_DIR / SFACE).is_file():
            try:
                self._sf = cv2.FaceRecognizerSF.create(str(MODELS_DIR / SFACE), "")
            except cv2.error:
                self._sf = None
        self._rgb: np.ndarray | None = None
        self._last_ms = -1
        self._frame_i = 0
        self._hand_pts: list[np.ndarray] = []
        self._tracks: list[_Track] = []
        self._next_track = 0
        self.persons: list[Person] = []
        # coppie di persone viste nello stesso fotogramma: non sono la stessa persona
        self._together: set[tuple[int, int]] = set()
        self._merges: list[tuple[int, int]] = []
        self.alias: dict[int, int] = {}
        self._lock = threading.Lock()
        self._hist: np.ndarray | None = None
        # istanti degli stacchi d'inquadratura
        self.cuts: list[float] = []

    def close(self) -> None:
        self._face.close()
        if self._hands is not None:
            self._hands.close()

    # --- persone -----------------------------------------------------------

    def _embed(self, obs: FaceObs, w: int, h: int) -> np.ndarray | None:
        """Impronta del volto (SFace, 128 valori) allineata sui cinque punti di MediaPipe."""
        if self._sf is None or self._rgb is None:
            return None
        p = obs.lm[:, :2] * np.array([w, h], np.float32)
        x0, y0 = p.min(axis=0)
        x1, y1 = p.max(axis=0)
        if x1 - x0 < 48:
            return None
        # ordine di YuNet: occhio a sinistra nell'immagine, occhio a destra, naso, bocca sinistra, bocca destra
        row = np.array([[x0, y0, x1 - x0, y1 - y0, *p[468], *p[473], *p[1], *p[61], *p[291], 0.99]], np.float32)
        try:
            bgr = cv2.cvtColor(self._rgb, cv2.COLOR_RGB2BGR)
            crop = self._sf.alignCrop(bgr, row)
            e = self._sf.feature(crop).reshape(-1).astype(np.float32)
        except cv2.error:
            return None
        return e / (np.linalg.norm(e) + 1e-9)

    def _assign_person_emb(self, tr: _Track, obs: FaceObs, w: int, h: int, dt: float) -> None:
        tr.frames += 1
        frontal = abs(obs.pose[0]) < 30 and abs(obs.pose[1]) < 25
        if frontal and (tr.emb_n < 5 or tr.frames % 15 == 0):
            e = self._embed(obs, w, h)
            if e is not None:
                if tr.emb_n >= 3:
                    mean = tr.emb_sum / (np.linalg.norm(tr.emb_sum) + 1e-9)
                    if float(np.dot(mean, e)) < TRACK_BREAK:
                        # la traccia è passata a un altro volto: da qui comincia una traccia nuova
                        tr.id = self._next_track
                        self._next_track += 1
                        tr.person, tr.emb_sum, tr.emb_n, tr.frames = -1, None, 0, 1
                if tr.emb_n < 5 or tr.frames % 15 == 0:
                    tr.emb_sum = e if tr.emb_sum is None else tr.emb_sum + e
                    tr.emb_n += 1
        if tr.person < 0 and tr.emb_n >= 3:
            emb = tr.emb_sum / (np.linalg.norm(tr.emb_sum) + 1e-9)
            best, best_s = None, -1.0
            for pr in self.persons:
                if pr.emb is None or pr.id in self.alias:
                    continue
                s = float(np.dot(pr.emb, emb))
                if s > best_s:
                    best, best_s = pr, s
            if best is not None and best_s >= SAME_PERSON:
                tr.person = best.id
            else:
                pid = len(self.persons)
                self.persons.append(Person(pid, np.zeros(1, np.float32), 1, emb=emb))
                tr.person = pid
        if tr.person >= 0:
            pr = self.persons[tr.person]
            pr.seconds += dt
            if tr.emb_sum is not None and tr.frames % 30 == 0:
                c = pr.emb * pr.n + tr.emb_sum / (np.linalg.norm(tr.emb_sum) + 1e-9)
                pr.emb = c / (np.linalg.norm(c) + 1e-9)
                pr.n = min(pr.n + 1, 50)
        obs.person = tr.person

    def _assign_person(self, tr: _Track, obs: FaceObs, w: int, h: int, dt: float) -> None:
        if self._sf is not None:
            return self._assign_person_emb(tr, obs, w, h, dt)
        frontal = abs(obs.pose[0]) < 18 and abs(obs.pose[1]) < 18
        if frontal:
            s = _signature(obs.lm, w, h)
            tr.sig_sum = s if tr.sig_sum is None else tr.sig_sum + s
            tr.sig_n += 1
        if tr.person < 0 and tr.sig_n >= 5:
            sig = tr.sig_sum / tr.sig_n
            best, best_d = None, 1e9
            for pr in self.persons:
                d = float(np.mean(np.abs(pr.sig - sig) / (np.abs(pr.sig) + 1e-3)))
                if d < best_d:
                    best, best_d = pr, d
            if best is not None and best_d < 0.045:
                tr.person = best.id
            else:
                pid = len(self.persons)
                self.persons.append(Person(pid, sig, tr.sig_n))
                tr.person = pid
        if tr.person >= 0:
            pr = self.persons[tr.person]
            pr.seconds += dt
            if frontal and tr.sig_n % 10 == 0 and tr.sig_n > 0:
                pr.sig = (pr.sig * pr.n + tr.sig_sum / tr.sig_n) / (pr.n + 1)
                pr.n += 1
        obs.person = tr.person

    # --- un fotogramma -----------------------------------------------------

    def process(self, rgb: np.ndarray, t: float, dt: float = 1 / 30) -> list[FaceObs]:
        """`rgb`: immagine HxWx3 uint8 RGB. `t`: secondi dall'inizio della sorgente."""
        ms = int(round(t * 1000))
        if ms <= self._last_ms:
            ms = self._last_ms + 1
        self._last_ms = ms
        h, w = rgb.shape[:2]
        self._rgb = rgb
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
        res = self._face.detect_for_video(image, ms)
        self._frame_i += 1
        if self._hands is not None and self._frame_i % 3 == 0:
            hr = self._hands.detect_for_video(image, ms)
            self._hand_pts = [np.array([(p.x, p.y) for p in hl], np.float32) for hl in hr.hand_landmarks]

        faces: list[FaceObs] = []
        for i, lms in enumerate(res.face_landmarks):
            lm = np.array([(p.x, p.y, p.z) for p in lms], np.float32)
            bs = np.zeros(len(BLENDSHAPES), np.float32)
            if res.face_blendshapes and i < len(res.face_blendshapes):
                for c in res.face_blendshapes[i]:
                    j = BS.get(c.category_name)
                    if j is not None:
                        bs[j] = c.score
            mat = np.array(res.facial_transformation_matrixes[i], np.float32) \
                if res.facial_transformation_matrixes else np.eye(4, dtype=np.float32)
            xy = lm[:, :2]
            bbox = np.array([*xy.min(axis=0), *xy.max(axis=0)], np.float32)
            obs = FaceObs(lm=lm, bs=bs, pose=_pose(mat), bbox=bbox, gaze=_gaze(lm, w, h))
            if self._hand_pts:
                pad = 0.08 * (bbox[2] - bbox[0])
                for hp in self._hand_pts:
                    inside = ((hp[:, 0] > bbox[0] - pad) & (hp[:, 0] < bbox[2] + pad)
                              & (hp[:, 1] > bbox[1] - pad) & (hp[:, 1] < bbox[3] + pad))
                    if inside.sum() >= 4:
                        obs.hand = True
                        break
            faces.append(obs)

        # stacco d'inquadratura: le tracce aperte non continuano sull'immagine nuova, anche se
        # il volto nuovo cade nello stesso punto (oratore → chi ascolta → oratore)
        hist = _hist(rgb)
        if self._hist is not None and cv2.compareHist(self._hist, hist, cv2.HISTCMP_BHATTACHARYYA) > CUT:
            self._tracks = []
            self.cuts.append(t)
        self._hist = hist

        # inseguimento
        used = set()
        for obs in faces:
            best, best_iou = None, 0.3
            for tr in self._tracks:
                if tr.id in used or t - tr.last_t > 0.6:
                    continue
                v = _iou(tr.bbox, obs.bbox)
                if v > best_iou:
                    best, best_iou = tr, v
            if best is None:
                best = _Track(self._next_track, obs.bbox, t)
                self._next_track += 1
                self._tracks.append(best)
            used.add(best.id)
            best.bbox, best.last_t = obs.bbox, t
            self._assign_person(best, obs, w, h, dt)
            obs.track = best.id
        ids = sorted({f.person for f in faces if f.person >= 0})
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                self._together.add((a, b))
        if self._frame_i % 30 == 0:
            self._merge_similar()
        self._tracks = [tr for tr in self._tracks if t - tr.last_t < 2.0]
        return faces

    def _merge_similar(self) -> None:
        """La stessa persona divisa in due (inquadratura larga e stretta): si uniscono le identità
        simili che non sono mai comparse insieme nello stesso fotogramma."""
        live = [p for p in self.persons if p.emb is not None and p.id not in self.alias]
        for i, a in enumerate(live):
            for b in live[i + 1:]:
                if b.id in self.alias or a.id in self.alias:
                    continue
                key = (min(a.id, b.id), max(a.id, b.id))
                if key in self._together:
                    continue
                if float(np.dot(a.emb, b.emb)) >= SAME_PERSON:
                    keep, drop = (a, b) if a.seconds >= b.seconds else (b, a)
                    c = keep.emb * keep.n + drop.emb * drop.n
                    keep.emb = c / (np.linalg.norm(c) + 1e-9)
                    keep.n = min(50, keep.n + drop.n)
                    keep.seconds += drop.seconds
                    drop.seconds = 0.0
                    self.alias[drop.id] = keep.id
                    for tr in self._tracks:
                        if tr.person == drop.id:
                            tr.person = keep.id
                    self._merges.append((drop.id, keep.id))

    def take_merges(self) -> list[tuple[int, int]]:
        m, self._merges = self._merges, []
        return m

    def skin(self, rgb: np.ndarray, obs: FaceObs) -> None:
        if self.rppg:
            obs.rgb = _skin_rgb(rgb, obs.lm)

    def person_at(self, x: float, y: float, faces: list[FaceObs]) -> int:
        for f in faces:
            if f.bbox[0] <= x <= f.bbox[2] and f.bbox[1] <= y <= f.bbox[3]:
                return f.person
        return -1
