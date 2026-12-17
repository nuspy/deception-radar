"""Rianalisi di una sessione salvata, senza ripassare i modelli.

Si ricaricano volti, audio, voce e trascrizione dai file della sessione e si rifà solo la parte
che dipende dalle scelte: chi è il soggetto, la linea di base (primi secondi o tutta la sessione),
le soglie. Note, giudizi, riscontri in rete e risposte degli LLM delle affermazioni restano.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np
import soundfile as sf

from .engine import Analyzer
from .fusion.scorer import Scorer
from .session import Session
from .store import FaceLog


def load_analyzer(s: Session, **overrides) -> Analyzer:
    an = Analyzer(s, live=False)
    if overrides:
        an.st = replace(an.st, **overrides)
        an.scorer = Scorer(thresholds=(an.st.attention_threshold, an.st.lie_threshold))
    if s.path("frames.npz").is_file():
        an.log = FaceLog.load(s.path("frames.npz"))
    an.has_video = len(an.log) > 0
    if s.path("audio.wav").is_file():
        audio, _ = sf.read(s.path("audio.wav"), dtype="float32")
        an._audio = [audio]
        an._audio_n = len(audio)
    an.has_audio = an._audio_n > 0
    if s.path("prosody.npz").is_file():
        z = np.load(s.path("prosody.npz"))
        an.pro_t, an.pro_f0, an.pro_db = [z["t"]], [z["f0"]], [z["db"]]
    if s.path("wave.npy").is_file():
        an.wave = bytearray(np.load(s.path("wave.npy")).tobytes())
    tr = s.read_json("transcript.json", {}) or {}
    an.segments = [{**x, "voted": False} for x in tr.get("segments", [])]
    an.words = tr.get("words", [])
    an.language = tr.get("language")
    n_spk = int(tr.get("n_speakers") or (max((x["spk"] for x in an.segments), default=0) + 1))
    an.clusters.centroids = [np.zeros(1)] * n_spk
    an.clusters.counts = [1] * n_spk
    ev = s.read_json("evidence.json", {}) or {}
    an.claims = ev.get("claims", [])
    for c in an.claims:
        c.setdefault("words", [])
    an.micro = ev.get("micro", [])
    an.blinks = ev.get("blinks", [])
    an.heads = ev.get("heads", [])
    an.offmic = ev.get("offmic", [])
    subj = ev.get("subject")
    if subj is not None and subj >= 0:
        an.subject_override = subj
    an._identity_saved = ev.get("identity")
    an.profile_id = s.meta.get("profile")
    an._final_pass = True
    an._stt_done = True
    return an


def reanalyze(s: Session, job=None, subject="keep", profile="keep", **overrides) -> dict:
    over = {k: v for k, v in overrides.items() if v is not None}
    an = load_analyzer(s, **over)
    if subject != "keep":
        an.set_subject(subject)
    if profile != "keep":
        an.profile_id = profile or None
    if job is not None:
        job.update(0.1, "rescoring claims")
    an.rescore_all()
    an.save(frames=False)
    if an.profile_id:
        from . import profiles
        p = profiles.load(an.profile_id)
        if p is not None:
            if s.id not in p["sessions"]:
                p["sessions"].append(s.id)
                profiles.save(p)
            profiles.recompute(an.profile_id)
    s.set(profile=an.profile_id)
    flagged = sum(1 for c in an.claims if (c.get("verdict") or {}).get("label") in ("LIE", "FABRICATED"))
    s.set(subject=an.subject(), reanalysis={**over, "subject": an.subject()})
    if job is not None:
        job.update(1.0, f"{flagged} flagged claims")
    return {"claims": len(an.claims), "flagged": flagged, "subject": an.subject()}
