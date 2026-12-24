"""Rumori da tastiera: i battiti dei tasti sentiti in una registrazione, contati e messi in
ordine, senza alcun addestramento.

I click netti e a banda larga si cercano con il flusso spettrale (differenze positive dello
spettro in log, 1-8 kHz); le pause li raggruppano in parole; il ritmo dà velocità e esitazioni.
Le lettere non si possono ricostruire dal solo suono: quello che esce è la struttura (quanti
battiti, quando, quanto in fretta, dove si spezzano le parole) e, al massimo, i grumi di click
più forti. Tutto da verificare con l'ascolto.
"""
from __future__ import annotations

import numpy as np

from . import common as cm

SR = 16000
MAX_SECONDS = 600.0


def clicks(audio: np.ndarray, sr: int = SR, lo: float = 1000.0, hi: float = 8000.0,
           win: int = 512, hop: int = 128, gap: float = 0.04, limit: int = 4000) -> list[dict]:
    """I click della registrazione: [{t, amp, flux}] in ordine di tempo."""
    if len(audio) < win * 4:
        return []
    audio = np.asarray(audio[:int(sr * MAX_SECONDS)], np.float32)
    w = np.hanning(win)
    frames = np.stack([np.abs(np.fft.rfft(audio[i:i + win] * w))
                       for i in range(0, len(audio) - win + 1, hop)])
    hz = sr / win
    a, b = max(1, int(lo / hz)), min(frames.shape[1], int(hi / hz))
    S = np.log(frames[:, a:b] + 1e-9)
    flux = np.maximum(0.0, np.diff(S, axis=0)).sum(axis=1)
    if not len(flux):
        return []
    times = (np.arange(len(flux)) * hop + win / 2) / sr
    med = float(np.median(flux))
    mad = float(np.median(np.abs(flux - med))) + 1e-9
    thr = med + 8 * 1.4826 * mad
    out: list[dict] = []
    last = -1.0
    for i in np.argsort(flux)[::-1]:
        if flux[i] < thr or len(out) >= limit:
            break
        t = float(times[i])
        if abs(t - last) < gap:
            continue
        out.append({"t": t, "amp": float(flux[i] / (med + 1e-9)), "flux": float(flux[i])})
        last = t
    out.sort(key=lambda e: e["t"])
    return out


def group(events: list[dict], gap: float = 0.35, maxlen: int = 24) -> list[list[dict]]:
    """Le parole: battiti separati da una pausa più lunga di `gap`."""
    words: list[list[dict]] = []
    cur: list[dict] = []
    for e in events:
        if cur and e["t"] - cur[-1]["t"] > gap:
            words.append(cur)
            cur = []
        cur.append(e)
        if len(cur) >= maxlen:
            words.append(cur)
            cur = []
    if cur:
        words.append(cur)
    return words


def profile(events: list[dict], words: list[list[dict]]) -> dict:
    """Il profilo di battitura: velocità, ritmo, esitazioni, lunghezza delle parole."""
    n = len(events)
    dur = events[-1]["t"] - events[0]["t"] if n > 1 else 0.0
    isi = np.diff([e["t"] for e in events]) if n > 1 else np.zeros(0)
    return {"keystrokes": n, "words": len(words),
            "chars_per_min": round(n / dur * 60, 1) if dur > 0 else 0.0,
            "mean_isi": round(float(np.mean(isi)), 3) if len(isi) else 0.0,
            "hesitations": int((isi > 0.5).sum()) if len(isi) else 0,
            "rhythm_var": round(float(np.std(isi) / (np.mean(isi) + 1e-9)), 2) if len(isi) else 0.0,
            "word_lengths": [len(w) for w in words][:80]}


def _timeline(events: list[dict], words: list[list[dict]], case, name: str) -> str | None:
    """La sagoma dei battiti nel tempo: un picco per click, una riga ogni pausa di parola."""
    import cv2
    w, h = 1200, 300
    img = np.full((h, w, 3), 12, np.uint8)
    if not events:
        return cm.save(case, name, img, 1400)
    t0, t1 = events[0]["t"], events[-1]["t"] + 0.001
    amax = max(e["amp"] for e in events) or 1.0
    for wrd in words[1:]:
        x = int((wrd[0]["t"] - t0) / (t1 - t0) * (w - 20)) + 10
        cv2.line(img, (x, 12), (x, h - 12), (43, 31, 22), 1)
    for e in events:
        x = int((e["t"] - t0) / (t1 - t0) * (w - 20)) + 10
        ah = int(e["amp"] / amax * (h - 40))
        tone = (240, 214, 92) if e["amp"] < amax * 0.66 else ((67, 159, 255) if e["amp"] < amax * 0.9 else (106, 77, 255))
        cv2.line(img, (x, h - 12), (x, h - 12 - ah), tone, 2)
    return cm.save(case, name, img, 1400)


def run(case, job) -> dict:
    opts = case.meta.get("options") or {}
    gap = float(opts.get("gap") or 0.35)
    files = case.inputs("audio", "video")
    if not files:
        raise RuntimeError("add an audio or a video with the keyboard sounds")
    from ..ingest.file import read_audio
    signals: list[dict] = []
    media: list[dict] = []
    images: list[dict] = []
    items: list[dict] = []
    scenes: list[dict] = []
    texts: list[dict] = []
    notes = ["The letters themselves are not recoverable from the sound: phone keyboard keys click "
             "alike. What comes out is the structure of the typing, to check by ear.",
             "Speech, music or a mouse can be counted as clicks: listen to the recording before "
             "believing the count."]
    all_events: list[dict] = []
    all_words: list[list[dict]] = []
    iid = 0
    for k, (name, p) in enumerate(files):
        job.update(0.0, f"reading {name}")
        audio = read_audio(p)
        media.append(case.media(f"m{k}", name, p))
        if not len(audio):
            signals.append(cm.signal(name, "no audio track", 0, "warn",
                                     "the file has no sound to listen to"))
            continue
        job.update(0.3, f"listening to {name}")
        events = clicks(audio)
        words = group(events, gap=gap)
        prof = profile(events, words)
        if not events:
            signals.append(cm.signal(name, "no clicks heard", 0, "warn",
                                     "no keyboard-like sound found: try a recording closer to the keyboard"))
            continue
        all_events.extend(events)
        all_words.extend(words)
        img = _timeline(events, words, case, f"clicks_{k}.png")
        if img:
            images.append({"file": img, "caption": f"{name}: the clicks in time (a line per word break)"})
        # scena 3D: tempo in larghezza, forza del click in altezza, parola in profondità
        t0, t1 = events[0]["t"], events[-1]["t"] + 0.001
        amax = max(e["amp"] for e in events) or 1.0
        sc = cm.scene(f"Typing timeline · {name}", "Drag to rotate: time across, click strength up, "
                      "one layer per word.", yaw=0, pitch=30)
        for wi, wrd in enumerate(words[:40]):
            z = wi / max(1, min(len(words), 40) - 1) * 1.6 - 0.8
            pts = [[(e["t"] - t0) / (t1 - t0) * 2 - 1, e["amp"] / amax, z] for e in wrd]
            for i in range(1, len(pts)):
                sc["lines"].append({"pts": [pts[i - 1], pts[i]], "color": "#5CD6F0", "width": 2})
            for pt in pts:
                sc["points"].append({"p": pt, "color": "#FF9F43", "size": 3})
        scenes.append(sc)
        # i segnali
        signals.append(cm.signal(f"{name}: keystrokes", str(prof["keystrokes"]),
                                 min(1, prof["keystrokes"] / 200), "info"))
        signals.append(cm.signal(f"{name}: speed", f"{prof['chars_per_min']} chars/min",
                                 min(1, prof["chars_per_min"] / 120), "info",
                                 "normal typing is 40-80; above 100 is hunting and pecking"))
        signals.append(cm.signal(f"{name}: rhythm", f"var {prof['rhythm_var']}",
                                 min(1, prof["rhythm_var"]), "warn" if prof["rhythm_var"] > 0.8 else "info",
                                 "an even rhythm is a trained typist; a broken one is deliberate or slow"))
        signals.append(cm.signal(f"{name}: hesitations", str(prof["hesitations"]),
                                 min(1, prof["hesitations"] / 20), "warn" if prof["hesitations"] > 8 else "info",
                                 "pauses over half a second inside the typing"))
        signals.append(cm.signal(f"{name}: words", f"{prof['words']} · longest {max(prof['word_lengths']) if prof['word_lengths'] else 0}",
                                 min(1, prof["words"] / 30), "info"))
        # le parole come punti: la struttura, non le lettere
        structure = " / ".join("·" * min(len(w), 24) for w in words[:40])
        texts.append({"name": f"Structure heard in {name} (not letters)",
                      "text": f"{prof['keystrokes']} keystrokes, {prof['words']} groups.\n{structure}\n\n"
                              "Each dot is a keystroke, each « / » a pause: the shape of what was typed."})
        for wi, wrd in enumerate(words[:20]):
            iid += 1
            items.append({"id": iid, "media": f"m{k}", "t": wrd[0]["t"],
                          "t1": wrd[-1]["t"] + 0.2,
                          "title": f"Word group {wi + 1} · {len(wrd)} keystrokes",
                          "text": f"from {wrd[0]['t']:.1f}s to {wrd[-1]['t']:.1f}s · "
                                  f"mean gap {np.mean(np.diff([e['t'] for e in wrd])) * 1000:.0f} ms"
                                  if len(wrd) > 1 else f"at {wrd[0]['t']:.1f}s",
                          "tone": "ok" if len(wrd) >= 3 else "info"})
        job.update(1.0)
    if not all_events:
        return cm.result("keysound", "NO CLICKS HEARD", "warn", "No keyboard-like sound found.",
                         signals=signals, media=media, images=images, items=items,
                         scenes=scenes, texts=texts, notes=notes)
    prof = profile(all_events, all_words)
    label = "TYPING RECONSTRUCTED"
    tone = "ok" if prof["keystrokes"] >= 5 else "warn"
    return cm.result("keysound", label, tone,
                     f"{prof['keystrokes']} keystrokes in {prof['words']} groups, "
                     f"{prof['chars_per_min']} chars/min.",
                     signals=signals, media=media, images=images, items=items,
                     scenes=scenes, texts=texts, notes=notes)
