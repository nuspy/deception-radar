"""Chi parla e quando: Silero VAD (modello ONNX che il pacchetto silero-vad porta con sé).

Lavora a pezzi di 32 ms (512 campioni a 16 kHz) e chiude un tratto di parlato dopo una pausa
di almeno `min_silence` secondi, o quando il tratto supera `max_segment` secondi (così la
trascrizione dal vivo non aspetta troppo).
"""
from __future__ import annotations

import os

import numpy as np
import onnxruntime as ort

SR = 16000
CHUNK = 512
_CONTEXT = 64


def _model_path() -> str:
    import silero_vad
    d = os.path.join(os.path.dirname(silero_vad.__file__), "data")
    return os.path.join(d, "silero_vad.onnx")


class StreamingVAD:
    def __init__(self, threshold: float = 0.5, min_silence: float = 0.45,
                 min_speech: float = 0.25, max_segment: float = 12.0, pad: float = 0.12) -> None:
        so = ort.SessionOptions()
        so.inter_op_num_threads = 1
        so.intra_op_num_threads = 1
        self.sess = ort.InferenceSession(_model_path(), sess_options=so,
                                         providers=["CPUExecutionProvider"])
        self.threshold = threshold
        self.neg_threshold = max(0.15, threshold - 0.15)
        self.min_silence = min_silence
        self.min_speech = min_speech
        self.max_segment = max_segment
        self.pad = pad
        self.reset()

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), np.float32)
        self._context = np.zeros((1, _CONTEXT), np.float32)
        self._buf = np.zeros(0, np.float32)
        self._pos = 0              # campioni già valutati
        self._start: int | None = None
        self._last_speech = 0
        self.probs: list[float] = []

    def _prob(self, chunk: np.ndarray) -> float:
        x = np.concatenate([self._context, chunk.reshape(1, -1)], axis=1)
        out, self._state = self.sess.run(None, {"input": x, "state": self._state,
                                                "sr": np.array(SR, np.int64)})
        self._context = x[:, -_CONTEXT:]
        return float(out[0][0])

    @property
    def speaking(self) -> bool:
        return self._start is not None

    @property
    def open_start(self) -> float | None:
        return None if self._start is None else self._start / SR

    def feed(self, audio: np.ndarray) -> list[tuple[float, float]]:
        """Aggiunge audio (float32 16 kHz). Ritorna i tratti di parlato chiusi: (inizio, fine) in secondi."""
        self._buf = np.concatenate([self._buf, audio.astype(np.float32)])
        closed = []
        while len(self._buf) >= CHUNK:
            chunk, self._buf = self._buf[:CHUNK], self._buf[CHUNK:]
            p = self._prob(chunk)
            self.probs.append(p)
            here = self._pos
            self._pos += CHUNK
            if p >= self.threshold:
                if self._start is None:
                    self._start = here
                self._last_speech = self._pos
            elif self._start is not None and p < self.neg_threshold:
                if (self._pos - self._last_speech) / SR >= self.min_silence:
                    seg = self._close(self._last_speech)
                    if seg:
                        closed.append(seg)
            if self._start is not None and (self._pos - self._start) / SR >= self.max_segment:
                seg = self._close(self._pos)
                if seg:
                    closed.append(seg)
                # il parlato continua: si riapre subito
                self._start = self._pos
        return closed

    def _close(self, end: int) -> tuple[float, float] | None:
        start = self._start
        self._start = None
        if start is None or (end - start) / SR < self.min_speech:
            return None
        return max(0.0, start / SR - self.pad), end / SR + self.pad

    def flush(self) -> list[tuple[float, float]]:
        if self._start is not None:
            seg = self._close(self._pos)
            return [seg] if seg else []
        return []
