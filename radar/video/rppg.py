"""Battito dal colore della pelle (rPPG), sperimentale.

Algoritmo POS (Wang et al., 2017) sul colore medio di fronte e guance. Funziona solo con
luce buona, volto fermo e video poco compresso: per questo ogni misura porta la sua qualità
(rapporto segnale/rumore del picco nello spettro). Sotto la soglia la riga «Pulse» mostra n/a.
"""
from __future__ import annotations

import numpy as np

MIN_SECONDS = 8.0
MIN_SNR = 3.0


def _resample(t: np.ndarray, x: np.ndarray, fs: float) -> tuple[np.ndarray, np.ndarray]:
    tt = np.arange(t[0], t[-1], 1.0 / fs)
    out = np.stack([np.interp(tt, t, x[:, k]) for k in range(x.shape[1])], axis=1)
    return tt, out


def pos_signal(rgb: np.ndarray, fs: float) -> np.ndarray:
    n = len(rgb)
    win = max(8, int(round(1.6 * fs)))
    h = np.zeros(n)
    proj = np.array([[0, 1, -1], [-2, 1, 1]], np.float64)
    for i in range(0, n - win + 1):
        c = rgb[i:i + win]
        mean = c.mean(axis=0)
        if np.any(mean <= 0):
            continue
        cn = c / mean
        s = cn @ proj.T
        alpha = s[:, 0].std() / (s[:, 1].std() + 1e-9)
        p = s[:, 0] + alpha * s[:, 1]
        h[i:i + win] += p - p.mean()
    return h


def heart_rate(t: np.ndarray, rgb: np.ndarray) -> dict:
    """{"bpm": float | None, "snr": float}. Serve un tratto di almeno 8 secondi."""
    ok = np.isfinite(rgb).all(axis=1)
    t, rgb = t[ok], rgb[ok].astype(np.float64)
    if len(t) < 30 or t[-1] - t[0] < MIN_SECONDS:
        return {"bpm": None, "snr": 0.0}
    fs = 30.0
    _, x = _resample(t, rgb, fs)
    h = pos_signal(x, fs)
    h = h - h.mean()
    if not np.any(h):
        return {"bpm": None, "snr": 0.0}
    spec = np.abs(np.fft.rfft(h * np.hanning(len(h)))) ** 2
    freqs = np.fft.rfftfreq(len(h), 1.0 / fs)
    band = (freqs >= 0.7) & (freqs <= 3.0)
    if not band.any():
        return {"bpm": None, "snr": 0.0}
    fb, sb = freqs[band], spec[band]
    k = int(np.argmax(sb))
    f0 = fb[k]
    peak = sb[(fb > f0 - 0.1) & (fb < f0 + 0.1)].sum() + sb[(fb > 2 * f0 - 0.1) & (fb < 2 * f0 + 0.1)].sum()
    rest = sb.sum() - peak
    snr = float(peak / (rest / max(1, len(sb)) * 8 + 1e-12))
    bpm = float(f0 * 60.0)
    return {"bpm": bpm if snr >= MIN_SNR else None, "snr": snr}
