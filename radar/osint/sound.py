"""Cosa dice l'audio sul luogo: suoni riconoscibili, ronzio di rete e l'effetto Doppler degli aerei."""
from __future__ import annotations

import threading

import numpy as np
from scipy.optimize import least_squares

SR = 16000
AST = "MIT/ast-finetuned-audioset-10-10-0.4593"  # BSD-3, classi di AudioSet
C = 340.0  # velocità del suono, m/s
_clf = None
_lock = threading.Lock()

# classi di AudioSet che aiutano a collocare una registrazione
PLACE = ("aircraft", "airplane", "jet engine", "helicopter", "propeller", "train", "rail", "subway", "tram",
         "bell", "church", "siren", "police", "ambulance", "fire engine", "boat", "ship", "ocean", "waves", "stream",
         "water", "bird", "rooster", "frog", "cricket", "insect", "dog", "horse", "cattle", "sheep", "traffic",
         "motorcycle", "car", "bus", "truck", "horn", "market", "crowd", "call to prayer", "chant", "music",
         "speech", "wind", "rain", "thunder", "construction", "jackhammer", "fireworks", "gunshot", "clock", "telephone")
AIR = ("aircraft", "airplane", "jet engine", "propeller", "helicopter", "fixed-wing")


def classify(audio: np.ndarray, job=None) -> list[dict]:
    """Eventi per finestre di 10 s: [{t, t1, labels: [(nome, probabilità)]}]."""
    global _clf
    with _lock:
        if _clf is None:
            import torch
            from transformers import AutoFeatureExtractor, AutoModelForAudioClassification
            dev = "cuda" if torch.cuda.is_available() else "cpu"
            _clf = (AutoFeatureExtractor.from_pretrained(AST),
                    AutoModelForAudioClassification.from_pretrained(AST).to(dev).eval(), dev)
    import torch
    fe, model, dev = _clf
    out = []
    hop = SR * 5
    n = max(1, int(np.ceil(max(0, len(audio) - SR * 5) / hop)))
    for k in range(min(n, 240)):
        if job is not None and job.cancel.is_set():
            break
        seg = audio[k * hop:k * hop + SR * 10]
        if len(seg) < SR:
            continue
        x = fe(seg, sampling_rate=SR, return_tensors="pt").to(dev)
        with torch.no_grad():
            p = torch.sigmoid(model(**x).logits)[0].cpu().numpy()
        top = [(model.config.id2label[int(i)], float(p[i])) for i in np.argsort(p)[::-1][:8] if p[i] > 0.05]
        out.append({"t": k * 5.0, "t1": min(len(audio) / SR, k * 5.0 + 10), "labels": top})
    return out


def is_place(label: str) -> bool:
    return any(w in label.lower() for w in PLACE)


def mains_hum(audio: np.ndarray) -> tuple[int | None, float]:
    """50 o 60 Hz: il ronzio della rete elettrica, se si sente. (frequenza, forza 0..1)."""
    n = SR * 8
    if len(audio) < n:
        return None, 0.0
    spec = np.zeros(n // 2 + 1)
    for i in range(0, len(audio) - n + 1, n // 2):
        spec += np.abs(np.fft.rfft(audio[i:i + n] * np.hanning(n)))
    hz = SR / n

    def prom(f):
        i = int(round(f / hz))
        peak = spec[i - 2:i + 3].max()
        floor = np.median(spec[int((f - 6) / hz):int((f + 6) / hz)]) + 1e-12
        return peak / floor

    s50 = sum(max(0.0, prom(f) - 4) for f in (50, 100, 150))
    s60 = sum(max(0.0, prom(f) - 4) for f in (60, 120, 180))
    best = max(s50, s60)
    if best < 8 or best < 2 * min(s50, s60):
        return None, 0.0
    return (50 if s50 > s60 else 60), float(min(1.0, best / 60))


def _spectrum(audio: np.ndarray, lo: float, hi: float):
    n, hop = 8192, 2048
    if len(audio) < n * 4:
        return None
    win = np.hanning(n)
    frames = np.stack([np.abs(np.fft.rfft(audio[i:i + n] * win)) for i in range(0, len(audio) - n + 1, hop)])
    hz = SR / n
    a, b = int(lo / hz), int(hi / hz)
    S = np.log(frames[:, a:b] + 1e-9)
    S -= np.median(S, axis=1, keepdims=True)
    return np.clip(S - 1.0, 0, None), a, hz, (np.arange(len(frames)) * hop + n / 2) / SR


def _path(S: np.ndarray) -> np.ndarray:
    """La riga continua più forte (programmazione dinamica)."""
    T, F = S.shape
    cost = S[0].copy()
    back = np.zeros((T, F), np.int32)
    J = 4  # salto massimo tra una finestra e la successiva
    idx = np.arange(F)
    for t in range(1, T):
        stack = np.full((2 * J + 1, F), -1e9)
        for k, j in enumerate(range(-J, J + 1)):
            # il valore in posizione i viene dalla riga i - j della finestra precedente
            src = idx - j
            ok = (src >= 0) & (src < F)
            stack[k, ok] = cost[src[ok]] - 0.15 * abs(j)
        best = np.argmax(stack, axis=0)
        back[t] = idx - (best - J)
        cost = stack[best, idx] + S[t]
    path = np.zeros(T, np.int32)
    path[-1] = int(np.argmax(cost))
    for t in range(T - 1, 0, -1):
        path[t - 1] = back[t, path[t]]
    return path


def _read_path(S: np.ndarray, path: np.ndarray, a: int, hz: float):
    T, F = S.shape
    f = np.zeros(T)
    for t, i in enumerate(path):
        d = 0.0
        if 0 < i < F - 1:  # interpolazione parabolica
            y0, y1, y2 = S[t, i - 1], S[t, i], S[t, i + 1]
            d = float(np.clip(0.5 * (y0 - y2) / (y0 - 2 * y1 + y2 - 1e-9), -0.5, 0.5))
        f[t] = (a + i + d) * hz
    return f, S[np.arange(T), path]


def track_tone(audio: np.ndarray, lo: float = 60, hi: float = 2000):
    """La riga spettrale più forte e continua (il tono di un motore che passa): tempi, frequenze, forza."""
    sp = _spectrum(audio, lo, hi)
    if sp is None:
        return np.zeros(0), np.zeros(0), np.zeros(0)
    S, a, hz, times = sp
    f, strength = _read_path(S, _path(S), a, hz)
    return times, f, strength


def _curve(fit: dict, t: np.ndarray) -> np.ndarray:
    return doppler_model([fit["f0"], fit["speed_ms"], fit["distance_m"], fit["t_cpa"]], t)


def _same_aircraft(a: dict, b: dict) -> bool:
    """Due righe dello stesso aereo: stesso passaggio, e toni uguali o in rapporto di armoniche."""
    if abs(a["t_heard"] - b["t_heard"]) > 5 or abs(a["speed_ms"] - b["speed_ms"]) > 0.2 * a["speed_ms"] \
            or abs(a["distance_m"] - b["distance_m"]) > 0.4 * max(a["distance_m"], b["distance_m"]):
        return False
    r = max(a["f0"], b["f0"]) / min(a["f0"], b["f0"])
    return any(abs(r - q) < 0.04 * q for q in (1, 2, 3, 4, 5, 6, 1.5))


def flybys(audio: np.ndarray, lo: float = 45, hi: float = 2500, limit: int = 8) -> list[dict]:
    """Tutti gli aerei dell'audio, anche quando si sentono insieme, in ordine di tempo.

    Si estrae la riga più forte, la si adatta a un sorvolo, si cancellano la sua curva e le sue armoniche e
    si cerca ancora. Le righe che risultano armoniche dello stesso aereo si riuniscono.
    """
    sp = _spectrum(audio[:SR * 1200], lo, hi)
    if sp is None:
        return []
    S, a, hz, times = sp
    S = S.copy()
    bins = np.arange(S.shape[1])
    found: list[dict] = []
    for _ in range(14):
        path = _path(S)
        f, strength = _read_path(S, path, a, hz)
        on = np.flatnonzero(strength > 1.5)
        if len(on) < 20:
            break
        cut = np.flatnonzero((np.diff(times[on]) > 3) | (np.abs(np.diff(f[on])) > 0.06 * f[on][:-1])) + 1
        for run in np.split(on, cut):
            if len(run) < 20:
                continue
            sel = slice(run[0], run[-1] + 1)
            fit = fit_doppler(times[sel], f[sel], strength[sel])
            # il passaggio deve stare dentro il tratto ascoltato, non essere estrapolato
            if not fit or not fit["t"][0] < fit["t_heard"] < fit["t"][-1]:
                continue
            twin = next((o for o in found if _same_aircraft(o, fit)), None)
            if twin is None:
                found.append({**fit, "harmonics": 1})
            else:
                twin["harmonics"] += 1
            # cancellata la curva prevista e le sue armoniche, attorno al passaggio
            near = np.flatnonzero(np.abs(times - fit["t_heard"]) < 30)
            curve = _curve(fit, times[near])
            for mult in (0.5, 1, 2, 3, 4, 5, 6):
                for t, fc in zip(near, curve * mult):
                    width = max(3 * hz, 0.015 * fc)
                    S[t, np.abs((a + bins) * hz - fc) < width] = 0
        for t, i in enumerate(path):  # e comunque la riga appena seguita, per non ritrovarla
            if strength[t] > 1.5:
                S[t, max(0, i - 5):i + 6] = 0
    return sorted(sorted(found, key=lambda x: -x["r2"])[:limit], key=lambda x: x["t_heard"])


def separate(audio: np.ndarray, fit: dict) -> np.ndarray:
    """L'audio di un solo aereo: restano la sua curva Doppler e le armoniche, attorno al suo passaggio."""
    from scipy.signal import istft, stft
    f, t, Z = stft(audio, SR, nperseg=4096, noverlap=3072)
    curve = _curve(fit, t)
    mask = np.zeros(Z.shape, np.float32)
    for mult in (1, 2, 3, 4, 5, 6):
        fc = curve * mult
        width = np.maximum(10.0, 0.015 * fc)
        mask = np.maximum(mask, np.exp(-((f[:, None] - fc[None, :]) / width[None, :]) ** 2))
    mask *= (np.abs(t - fit["t_heard"]) < 30)[None, :]
    _, out = istft(Z * mask, SR, nperseg=4096, noverlap=3072)
    peak = float(np.abs(out).max()) or 1.0
    return (out[:len(audio)] / peak * 0.8).astype(np.float32)


def doppler_model(p, t):
    """Frequenza sentita da chi sta a distanza d da una sorgente che passa dritta a velocità v.

    t0 è l'istante in cui la sorgente è più vicina (ora di emissione); il suono arriva d/C dopo.
    """
    f0, v, d, t0 = p
    u = t - t0
    k = (v / C) ** 2
    # u = te + r(te)/C  →  (1 - k) te² - 2 u te + u² - (d/C)² = 0
    te = (u - np.sqrt(np.maximum(u ** 2 * k + (d / C) ** 2 * (1 - k), 0))) / (1 - k)
    r = np.sqrt((v * te) ** 2 + d ** 2)
    return f0 / (1 + v * v * te / (r * C))


def fit_doppler(times: np.ndarray, freq: np.ndarray, strength: np.ndarray) -> dict | None:
    """Stima di velocità, distanza minima e istante del passaggio. None se il tono non scende come un Doppler."""
    if len(times) < 20:
        return None
    ok = strength > max(0.8, float(np.median(strength)) * 0.5)
    if ok.sum() < 20:
        return None
    t, f, w = times[ok], freq[ok], np.sqrt(strength[ok])
    q = max(3, len(f) // 8)
    fa, fb = float(np.median(f[:q])), float(np.median(f[-q:]))
    if fa - fb < 0.03 * fa:
        return None
    best = None
    for t0 in np.linspace(t[0], t[-1], 7):
        for d in (150, 600, 2000):
            p0 = [(fa + fb) / 2, min(300, max(12, C * (fa - fb) / (fa + fb))), d, t0]
            r = least_squares(lambda p: (doppler_model(p, t) - f) * w, p0, loss="soft_l1", f_scale=4,
                              x_scale=[50, 20, 200, 2],
                              bounds=([20, 10, 20, t[0] - 30], [4000, 320, 15000, t[-1] + 30]))
            if best is None or r.cost < best.cost:
                best = r
    pred = doppler_model(best.x, t)
    r2 = 1 - float(np.sum((f - pred) ** 2) / (np.sum((f - f.mean()) ** 2) + 1e-9))
    if r2 < 0.85:
        return None
    f0, v, d, t0 = (float(x) for x in best.x)
    return {"f0": f0, "speed_ms": v, "speed_kmh": v * 3.6, "distance_m": d, "t_cpa": t0, "t_heard": t0 + d / C, "r2": r2,
            "t": t.tolist(), "f": f.tolist(), "fit": pred.tolist()}
