"""Separazione dei parlanti con le impronte vocali (WavLM x-vector, già nella cache di Hugging Face).

Raggruppamento in linea: ogni tratto di parlato prende il parlante più simile se la somiglianza
supera la soglia, altrimenti ne apre uno nuovo. Chi tra i parlanti è il soggetto lo decide il
motore incrociando le voci con il movimento delle labbra del volto inquadrato.
"""
from __future__ import annotations

import logging
import threading

import numpy as np

log = logging.getLogger("radar.speakers")

MODEL_ID = "microsoft/wavlm-base-plus-sv"
SR = 16000
_model = None
_fe = None
_lock = threading.Lock()
_failed = False


def _load():
    global _model, _fe, _failed
    if _model is not None or _failed:
        return _model
    try:
        import torch
        from transformers import AutoFeatureExtractor, WavLMForXVector
        _fe = AutoFeatureExtractor.from_pretrained(MODEL_ID, local_files_only=True)
        _model = WavLMForXVector.from_pretrained(MODEL_ID, local_files_only=True)
        _model.eval().to("cuda" if torch.cuda.is_available() else "cpu")
    except Exception as e:  # noqa: BLE001 - senza modello si lavora con un solo parlante
        log.warning("impronte vocali non disponibili: %s", e)
        _failed = True
        _model = None
    return _model


def embed(audio: np.ndarray) -> np.ndarray | None:
    if len(audio) < int(0.8 * SR):
        return None
    with _lock:
        m = _load()
        if m is None:
            return None
        import torch
        x = audio[: 8 * SR].astype(np.float32)
        inp = _fe(x, sampling_rate=SR, return_tensors="pt", padding=True)
        inp = {k: v.to(m.device) for k, v in inp.items()}
        with torch.no_grad():
            e = m(**inp).embeddings[0].float().cpu().numpy()
    return e / (np.linalg.norm(e) + 1e-9)


class SpeakerClusters:
    def __init__(self, threshold: float = 0.82) -> None:
        self.threshold = threshold
        self.centroids: list[np.ndarray] = []
        self.counts: list[int] = []

    def assign(self, emb: np.ndarray | None, fallback: int = 0) -> int:
        if emb is None:
            return fallback if self.centroids else self._new(None)
        if self.centroids:
            sims = [float(np.dot(c, emb)) for c in self.centroids]
            k = int(np.argmax(sims))
            if sims[k] >= self.threshold:
                n = self.counts[k]
                c = (self.centroids[k] * n + emb) / (n + 1)
                self.centroids[k] = c / (np.linalg.norm(c) + 1e-9)
                self.counts[k] += 1
                return k
        return self._new(emb)

    def _new(self, emb: np.ndarray | None) -> int:
        self.centroids.append(emb if emb is not None else np.zeros(512, np.float32))
        self.counts.append(1)
        return len(self.centroids) - 1
