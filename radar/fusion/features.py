"""Valori grezzi dei segnali in una finestra di tempo.

Tre gruppi, ognuno con i suoi dettagli per le spiegazioni:
- volto (dalla serie della persona): sguardo, ammiccamenti, micro-espressioni, espressioni,
  testa, mani, battito;
- voce (altezza e intensità del tratto, qualità della voce, ritmo dalle parole);
- parole (conteggi senza LLM).
Un valore manca (None) quando non lo si può misurare: volto fuori campo, voce troppo breve…
"""
from __future__ import annotations

import numpy as np

from ..text import language as lang
from ..video import events as ev
from ..video.face import BS
from ..video.rppg import heart_rate

MIN_PRESENCE = 0.4
# sotto questa durata frequenze e variabilità (ammiccamenti al minuto, sguardo fisso, testa ferma)
# non si misurano: sono rumore
MIN_RATE_SECONDS = 2.0


def _mean(bs: np.ndarray, names: list[str]) -> float:
    return float(bs[:, [BS[n] for n in names]].mean())


def video_features(S: dict, a: float, b: float, tail: float, frames_total: int,
                   speaking: np.ndarray | None, mscale: dict, gbase: dict,
                   words: list[dict], language: str | None, hr_series: dict | None = None) -> tuple[dict, dict, list]:
    """`S`: serie della persona su [a - 1.5, b + tail + 0.6]. Ritorna (valori, dettagli, eventi micro)."""
    feat: dict = {}
    det: dict = {}
    t = S["t"]
    bt = b + tail
    core = (t >= a) & (t <= b)
    n_core = int(core.sum())
    presence = n_core / max(1, frames_total)
    det["presence"] = round(presence, 2)
    if n_core < 5 or presence < MIN_PRESENCE:
        return feat, det, []
    tc = t[core]
    dur = max(0.3, b - a)
    det["dur"] = dur
    bs_c = S["bs"][core]
    pose_c = S["pose"][core]
    gaze_c = S["gaze"][core]
    dt = np.diff(tc, prepend=tc[0])
    dt = np.clip(dt, 0, 0.2)

    # sguardo
    av = ev.aversion(gaze_c, pose_c, gbase)
    feat["avert_frac"] = float(av.mean())
    runs = ev._runs(av)
    det["avert_s"] = float(sum(dt[i0:i1].sum() for i0, i1 in runs))
    det["avert_long"] = float(max((dt[i0:i1].sum() for i0, i1 in runs), default=0.0))
    if b - a >= MIN_RATE_SECONDS:
        feat["gaze_std"] = float(np.sqrt(np.var(gaze_c[:, 0]) + np.var(gaze_c[:, 1])))

    # ammiccamenti (si cercano sull'intera serie, si contano nella finestra)
    blinks = ev.detect_blinks(t, S["bs"])
    in_core = [x for x in blinks if a <= x["start"] <= b]
    in_tail = [x for x in blinks if b < x["start"] <= bt]
    # una frequenza al minuto su meno di 2 s non dice nulla («Ciao!»: 0 ammiccamenti in mezzo secondo)
    if b - a >= MIN_RATE_SECONDS:
        feat["blink_rate"] = len(in_core) / dur * 60.0
    det["blinks"] = len(in_core)
    feat["tail_blinks"] = float(len(in_tail))
    det["tail_blinks_n"] = len(in_tail)

    # micro-espressioni: apice nella finestra o nella coda
    mic = ev.detect_micro(t, S["bs"], speaking, mscale)
    mic = [m for m in mic if a <= m["apex"] <= bt]
    feat["micro_count"] = float(len(mic))
    det["micro_list"] = ", ".join(f"{m['kind']} {m['dur']:.2f} s" for m in mic[:3]) or "none"
    det["micro_zones"] = sorted({m["zone"] for m in mic})

    # espressioni
    feat["lip_press"] = _mean(bs_c, ["mouthPressLeft", "mouthPressRight"])
    feat["brow_down"] = _mean(bs_c, ["browDownLeft", "browDownRight"])
    feat["brow_inner"] = _mean(bs_c, ["browInnerUp"])
    feat["nose"] = _mean(bs_c, ["noseSneerLeft", "noseSneerRight"])
    asym = (np.abs(bs_c[:, BS["mouthSmileLeft"]] - bs_c[:, BS["mouthSmileRight"]])
            + np.abs(bs_c[:, BS["browOuterUpLeft"]] - bs_c[:, BS["browOuterUpRight"]])
            + np.abs(bs_c[:, BS["eyeSquintLeft"]] - bs_c[:, BS["eyeSquintRight"]])) / 3
    feat["asym"] = float(asym.mean())
    smile = (bs_c[:, BS["mouthSmileLeft"]] + bs_c[:, BS["mouthSmileRight"]]) / 2
    cheek = (bs_c[:, BS["cheekSquintLeft"]] + bs_c[:, BS["cheekSquintRight"]]) / 2
    fake = (smile > 0.35) & (cheek < 0.15)
    feat["fake_smile"] = float(fake.mean())
    det["fake_smile_s"] = float(dt[fake].sum())

    # testa
    if len(tc) > 3:
        vel = np.abs(np.diff(pose_c[:, :2], axis=0)).sum(axis=1) / np.maximum(np.diff(tc), 1e-3)
        if b - a >= MIN_RATE_SECONDS:
            feat["head_motion"] = float(np.median(np.clip(vel, 0, 200)))
    heads = ev.detect_head(t, S["pose"])
    incong = []
    for h in heads:
        if not (a - 0.3 <= h["start"] <= bt):
            continue
        near = [w for w in words if w["s"] - 0.6 <= h["end"] and w["e"] + 0.6 >= h["start"]]
        if h["kind"] == "nod" and any(lang.is_negation(w["w"], language) for w in near):
            incong.append(f"nods while saying \"{next(w['w'] for w in near if lang.is_negation(w['w'], language))}\"")
        if h["kind"] == "shake" and any(lang.is_affirmation(w["w"], language) for w in near):
            incong.append(f"shakes head while saying \"{next(w['w'] for w in near if lang.is_affirmation(w['w'], language))}\"")
    feat["head_incongruent"] = float(len(incong))
    det["incongruent_list"] = "; ".join(incong) or "none"
    det["head_events"] = [h for h in heads if a - 0.3 <= h["start"] <= bt]

    # mani
    hand = S["hand"][core]
    feat["hand_face"] = float(hand.mean())
    det["hand_s"] = float(dt[hand].sum())

    # battito: serve una finestra lunga, centrata sulla frase
    if hr_series is not None and len(hr_series["t"]):
        hr = heart_rate(hr_series["t"], hr_series["rgb"])
        det["hr_snr"] = round(hr["snr"], 2)
        if hr["bpm"] is not None:
            feat["hr"] = hr["bpm"]
    return feat, det, mic


def audio_features(f0: np.ndarray, db: np.ndarray, f0_ref: float, quality: dict,
                   words: list[dict], a: float, b: float, latency: float | None) -> tuple[dict, dict]:
    feat: dict = {}
    det: dict = {}
    voiced = f0[f0 > 0]
    if len(voiced) >= 15 and f0_ref > 0:
        st = 12 * np.log2(voiced / f0_ref)
        feat["pitch_st"] = float(np.median(st))
        feat["pitch_var"] = float(np.std(st))
        det["pitch_hz"] = float(np.median(voiced))
        det["pct"] = (2 ** (feat["pitch_st"] / 12) - 1) * 100
    for k in ("jitter", "shimmer", "hnr"):
        if quality.get(k) is not None:
            feat[k] = float(quality[k])
    if len(words) >= 3:
        span = max(0.3, words[-1]["e"] - words[0]["s"])
        gaps = [max(0.0, w2["s"] - w1["e"]) for w1, w2 in zip(words, words[1:])]
        pause = sum(g for g in gaps if g > 0.25)
        speak = max(0.3, span - pause)
        feat["speech_rate"] = len(words) / speak
        feat["pause_ratio"] = pause / span
    if latency is not None:
        feat["latency"] = float(latency)
    return feat, det


def text_features(text: str, language: str | None) -> tuple[dict, dict]:
    f = lang.features(text, language)
    feat, det = {}, {}
    if f["n_words"] < 3:
        return feat, det
    for k in ("fillers", "hedges", "boosters", "vague", "corrections"):
        feat[k] = f[k]
        det[k + "_n"] = f[k + "_n"]
        det[k + "_list"] = ", ".join(f'"{x}"' for x in lang.found(text, k, language)) or "none"
    if f["n_words"] >= 8:
        feat["first_person"] = f["first_person"]
    return feat, det
