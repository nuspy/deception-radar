"""Trascrizione con Whisper già presente sul PC (`~/.cache/whisper/*.pt`): niente download.

Due modelli al massimo in memoria: quello scelto per la trascrizione definitiva (di base
large-v3) e uno leggero (small) per il testo parziale dal vivo, che deve arrivare entro un
secondo. Le parole tornano con il loro tempo; un suggerimento iniziale con esitazioni scritte
aiuta Whisper a non cancellare «uhm» e «ehm», che servono al ritmo.
"""
from __future__ import annotations

import logging
import threading

import numpy as np

from ..config import WHISPER_ROOT, settings

log = logging.getLogger("radar.stt")

PARTIAL_MODEL = "small"
DISFLUENT_PROMPT = {
    None: "Umm, let me think like, hmm... Okay, here's what I'm, like, thinking.",
    "en": "Umm, let me think like, hmm... Okay, here's what I'm, like, thinking.",
    "it": "Ehm, allora, cioè... mmh, diciamo che, ecco, penso che.",
}

_models: dict[str, object] = {}
_load_lock = threading.Lock()
_run_lock = threading.Lock()


def available(name: str | None = None) -> bool:
    return (WHISPER_ROOT / f"{name or settings().whisper_model}.pt").is_file()


def installed() -> list[str]:
    return sorted(p.stem for p in WHISPER_ROOT.glob("*.pt")) if WHISPER_ROOT.is_dir() else []


def model(name: str | None = None):
    name = name or settings().whisper_model
    with _load_lock:
        if name not in _models:
            import torch
            import whisper
            path = WHISPER_ROOT / f"{name}.pt"
            if not path.is_file():
                raise RuntimeError(f"Whisper «{name}» non trovato in {WHISPER_ROOT}: non lo scarico")
            device = "cuda" if torch.cuda.is_available() else "cpu"
            log.info("carico Whisper %s su %s", name, device)
            _models[name] = whisper.load_model(str(path), device=device)
        return _models[name]


def transcribe(audio: np.ndarray, t0: float, language: str | None = None,
               words: bool = True, partial: bool = False) -> dict:
    """Trascrive un tratto (16 kHz) che comincia al secondo `t0`. Tempi assoluti nella sessione."""
    if len(audio) < 1600:
        return {"text": "", "words": [], "language": language}
    name = PARTIAL_MODEL if partial and available(PARTIAL_MODEL) else None
    m = model(name)
    import torch
    lang = language or settings().language
    with _run_lock:
        res = m.transcribe(
            audio.astype(np.float32), language=lang, word_timestamps=words and not partial,
            initial_prompt=DISFLUENT_PROMPT.get(lang, DISFLUENT_PROMPT[None]),
            condition_on_previous_text=False, fp16=torch.cuda.is_available(),
            temperature=0.0 if partial else (0.0, 0.2, 0.4), no_speech_threshold=0.6, verbose=None,
        )
    out_words = []
    texts = []
    for seg in res.get("segments", []):
        if seg.get("no_speech_prob", 0) > 0.6 and seg.get("avg_logprob", 0) < -1.0:
            continue
        texts.append(seg.get("text", "").strip())
        for w in seg.get("words", []) or []:
            tok = w.get("word", "")
            if not tok.strip():
                continue
            out_words.append({"w": tok.strip(), "s": round(t0 + float(w["start"]), 3),
                              "e": round(t0 + float(w["end"]), 3),
                              "p": round(float(w.get("probability", 1.0)), 3)})
    return {"text": " ".join(t for t in texts if t), "words": out_words,
            "language": res.get("language") or lang}
