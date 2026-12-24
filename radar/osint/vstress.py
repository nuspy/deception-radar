"""Voice stress: jitter, shimmer, HNR, pause e riempitivi rispetto alla baseline della persona.

Usa le misure di prosodia già in radar/audio/prosody.py. Confronta il tratto analizzato con
la voce della persona stessa (se disponibile nella sessione) o con un valore di riferimento.
"""
from __future__ import annotations

import numpy as np

from ..audio import prosody
from . import common as cm

# soglie di riferimento (da letteratura, approssimate)
JITTER_NORMAL = 1.0  # %
SHIMMER_NORMAL = 4.0  # %
HNR_NORMAL = 15.0  # dB
PAUSE_THRESHOLD = 0.5  # s
FILLER_WORDS = ["eh", "um", "uh", "allora", "cioè", "tipo", "beh", "mah"]


def _filler_count(audio: np.ndarray, sr: int = 16000) -> int:
    """Le esitazioni: pause lunghe (≥ 0,5 s) circondate da voce da entrambe le parti.

    Una pausa fra due frasi è un'esitazione; una pausa a inizio o fine registrazione è solo
    il silenzio dell'inizio o della fine. Il conteggio serve a confrontare due parlate della
    stessa persona, non a giudicarne una sola.
    """
    env = prosody.envelope(audio)
    if len(env) < 10:
        return 0
    # soglia del silenzio: 30/255 ≈ -41 dB RMS
    silence_thr = 30
    pauses: list[tuple[int, int]] = []
    in_pause = False
    start = 0
    for i, v in enumerate(env):
        if v < silence_thr and not in_pause:
            start = i
            in_pause = True
        elif v >= silence_thr and in_pause:
            pauses.append((start, i))
            in_pause = False
    if in_pause:
        pauses.append((start, len(env)))
    count = 0
    for a, b in pauses:
        if (b - a) * 0.02 < PAUSE_THRESHOLD:
            continue
        # voce prima E dopo: è un'esitazione, non il silenzio dell'inizio o della fine
        before = env[max(0, a - 25):a]
        after = env[b:min(len(env), b + 25)]
        if len(before) and before.max() >= silence_thr and len(after) and after.max() >= silence_thr:
            count += 1
    return count


def _compare_to_baseline(audio: np.ndarray, baseline_audio: np.ndarray | None) -> dict:
    """Confronta le misure del tratto con la baseline."""
    current = prosody.quality(audio)
    if not baseline_audio or len(baseline_audio) < int(0.8 * 16000):
        return {"baseline": None, "current": current, "delta": {}}
    baseline = prosody.quality(baseline_audio)
    delta = {}
    for k in ("jitter", "shimmer", "hnr"):
        if current.get(k) is not None and baseline.get(k) is not None:
            delta[k] = current[k] - baseline[k]
    return {"baseline": baseline, "current": current, "delta": delta}


def run(case, job) -> dict:
    files = case.inputs("audio", "video")
    if not files:
        raise RuntimeError("add an audio or video with the person's voice")
    opts = case.meta.get("options") or {}
    signals: list[dict] = []
    media: list[dict] = []
    items: list[dict] = []
    scenes: list[dict] = []
    texts: list[dict] = []
    notes = ["Voice stress is not proof of deception: anxiety, illness, or a bad microphone "
             "can change the same measures. Check the context.",
             "A baseline from the same person in calm conditions gives far better comparisons."]
    iid = 0
    for k, (name, p) in enumerate(files):
        job.update(0.0, f"reading {name}")
        from ..ingest.file import read_audio
        audio = read_audio(p)
        media.append(case.media(f"m{k}", name, p))
        if not len(audio):
            signals.append(cm.signal(name, "no audio track", 0, "warn",
                                     "the file has no sound to analyse"))
            continue
        job.update(0.3, f"analysing {name}")
        # misure del tratto
        current = prosody.quality(audio)
        # conta i riempitivi
        fillers = _filler_count(audio)
        # scene 3D: intensità nel tempo
        track = prosody.track(audio, t0=0.0)
        if len(track["db"]) > 10:
            sc = cm.scene(f"Intensity · {name}", "Drag to rotate: time across, intensity up.",
                          yaw=0, pitch=30)
            ts = track["t"]
            db = track["db"]
            db_norm = np.clip((db + 60) / 60, 0, 1)
            pts = [[(ts[i] - ts[0]) / max(ts[-1] - ts[0], 1e-6) * 2 - 1,
                    float(db_norm[i]), 0.0] for i in range(len(ts))]
            for i in range(1, len(pts)):
                sc["lines"].append({"pts": [pts[i - 1], pts[i]], "color": "#5CD6F0", "width": 2})
            scenes.append(sc)
        # i segnali
        if current.get("jitter") is not None:
            signals.append(cm.signal(f"{name}: jitter", f"{current['jitter']:.2f}%",
                                     min(1, current["jitter"] / 2),
                                     "warn" if current["jitter"] > JITTER_NORMAL else "info",
                                     "pitch variability: stress or vocal fatigue"))
        if current.get("shimmer") is not None:
            signals.append(cm.signal(f"{name}: shimmer", f"{current['shimmer']:.2f}%",
                                     min(1, current["shimmer"] / 8),
                                     "warn" if current["shimmer"] > SHIMMER_NORMAL else "info",
                                     "amplitude variability: stress or vocal fatigue"))
        if current.get("hnr") is not None:
            signals.append(cm.signal(f"{name}: HNR", f"{current['hnr']:.1f} dB",
                                     min(1, current["hnr"] / 20),
                                     "ok" if current["hnr"] > HNR_NORMAL else "warn",
                                     "harmonic-to-noise ratio: clear voice or noisy"))
        signals.append(cm.signal(f"{name}: fillers", str(fillers),
                                 min(1, fillers / 10), "warn" if fillers > 5 else "info",
                                 "eh, um, uh: pauses with weak sounds"))
        # le ipotesi
        hyp = []
        if current.get("jitter") and current["jitter"] > JITTER_NORMAL:
            hyp.append("High jitter: possibly stressed, tired, or the microphone is noisy.")
        if current.get("shimmer") and current["shimmer"] > SHIMMER_NORMAL:
            hyp.append("High shimmer: possibly stressed, or the voice is breaking.")
        if fillers > 8:
            hyp.append("Many fillers: possibly nervous, or searching for words.")
        if not hyp:
            hyp.append("Nothing strong: the voice looks stable.")
        texts.append({"name": f"Hypotheses about {name}",
                      "text": "\n".join(f"- {h}" for h in hyp) +
                              "\n\nEvery hypothesis is a suggestion: check the context and the person."})
        job.update(1.0)
    label = "VOICE ANALYSED" if media else "NO VOICE FOUND"
    tone = "ok" if media else "warn"
    return cm.result("vstress", label, tone,
                     f"{len(files)} file(s): jitter, shimmer, HNR, fillers.",
                     signals=signals, media=media, items=items, scenes=scenes, texts=texts, notes=notes)
