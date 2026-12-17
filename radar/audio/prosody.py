"""Voce: altezza, intensità, jitter, shimmer, armonicità (Praat, tramite parselmouth).

- `track(audio, t0)`: altezza (Hz, 0 dove non c'è voce) e intensità (dB) ogni 10 ms, per un
  tratto di parlato che comincia al secondo `t0` della sessione.
- `quality(audio)`: jitter, shimmer e rapporto armoniche/rumore di un tratto.
- `envelope(audio)`: l'onda per la GUI, un valore (0..255) ogni 20 ms.
"""
from __future__ import annotations

import numpy as np
import parselmouth
from parselmouth.praat import call

SR = 16000
STEP = 0.01
WAVE_STEP = 0.02


def track(audio: np.ndarray, t0: float, floor: float = 70.0, ceiling: float = 500.0) -> dict:
    if len(audio) < int(0.1 * SR):
        return {"t": np.zeros(0), "f0": np.zeros(0), "db": np.zeros(0)}
    snd = parselmouth.Sound(audio.astype(np.float64), sampling_frequency=SR)
    pitch = snd.to_pitch_ac(time_step=STEP, pitch_floor=floor, pitch_ceiling=ceiling,
                            very_accurate=False, silence_threshold=0.03, voicing_threshold=0.45)
    f0 = pitch.selected_array["frequency"].astype(np.float32)
    tt = pitch.xs().astype(np.float64)
    inten = snd.to_intensity(minimum_pitch=floor, time_step=STEP)
    db = np.interp(tt, inten.xs(), inten.values[0]).astype(np.float32)
    return {"t": tt + t0, "f0": f0, "db": db}


def quality(audio: np.ndarray, floor: float = 70.0, ceiling: float = 500.0) -> dict:
    """Jitter e shimmer locali (%) e HNR (dB). None se il tratto è troppo corto o senza voce."""
    out = {"jitter": None, "shimmer": None, "hnr": None}
    # sotto gli 0,8 s jitter e shimmer sono soprattutto rumore
    if len(audio) < int(0.8 * SR):
        return out
    try:
        snd = parselmouth.Sound(audio.astype(np.float64), sampling_frequency=SR)
        pp = call(snd, "To PointProcess (periodic, cc)", floor, ceiling)
        if call(pp, "Get number of points") < 10:
            return out
        jit = call(pp, "Get jitter (local)", 0, 0, 0.0001, 0.02, 1.3)
        shim = call([snd, pp], "Get shimmer (local)", 0, 0, 0.0001, 0.02, 1.3, 1.6)
        harm = call(snd, "To Harmonicity (cc)", 0.01, floor, 0.1, 1.0)
        hnr = call(harm, "Get mean", 0, 0)
        out["jitter"] = float(jit * 100) if np.isfinite(jit) else None
        out["shimmer"] = float(shim * 100) if np.isfinite(shim) else None
        out["hnr"] = float(hnr) if np.isfinite(hnr) else None
    except Exception:  # noqa: BLE001 - Praat rifiuta tratti senza periodicità: nessun valore
        pass
    return out


def envelope(audio: np.ndarray) -> np.ndarray:
    """Valore efficace ogni 20 ms, in scala logaritmica 0..255 (per le barre dell'onda)."""
    n = int(WAVE_STEP * SR)
    m = len(audio) // n
    if m == 0:
        return np.zeros(0, np.uint8)
    rms = np.sqrt(np.mean(audio[:m * n].reshape(m, n) ** 2, axis=1) + 1e-10)
    db = 20 * np.log10(rms)
    v = np.clip((db + 60.0) / 60.0, 0, 1)
    return (v * 255).astype(np.uint8)


def semitones(f0: np.ndarray, ref: float) -> np.ndarray:
    return 12.0 * np.log2(np.maximum(f0, 1e-3) / max(ref, 1e-3))
