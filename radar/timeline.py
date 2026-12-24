"""Il «timeline» di una sessione: tutto ciò che serve per disegnare l'analisi in ogni istante.

Un solo formato per la GUI (dal vivo e in revisione), la pagina HTML e i video esportati:

    meta      nome, durata, video, motore, avviso, soglie, soggetto, lingua
    frames    tempi dei fotogrammi con il soggetto, punti della rete ridotta (int16 ×10000,
              base64) e riquadro del volto
    wave      l'onda, un byte ogni 20 ms (base64)
    words     parole con tempi e parlante
    segments  tratti di parlato con il parlante; speakers: chi è il soggetto
    claims    affermazioni con esito, righe dei segnali, zone, spiegazioni, contributi
    others    altre persone inquadrate: riquadro ed emozione visibile ogni mezzo secondo (fuori indice)
    micro, blinks, pcurve (indice nel tempo)
"""
from __future__ import annotations

import base64
from pathlib import Path

import numpy as np

from . import DISCLAIMER, ENGINE_NAME, ENGINE_VERSION
from .config import asset, settings
from .session import Session
from .store import FaceLog
from .video import gaze as gazemod
from .video import emotions
from .video.mesh import encode_many

FIELDS_CLAIM = ("id", "seg", "spk", "start", "end", "text", "status", "role", "verdict", "rows", "zones",
                "explanation", "explanation_llm", "explanation_detail", "progress", "latency", "in_baseline", "llm", "micro",
                "external_check", "note", "judgement", "human", "contribs", "features", "details", "context",
                "context_set", "peak", "lipread", "lip_match", "lip_speaker", "lipread_only")


def _frames(log: FaceLog, subject: int) -> dict:
    """Fotogrammi con il soggetto; `total` sono tutti quelli ricevuti, anche senza volto."""
    S = log.series(subject) if subject is not None and subject >= 0 else None
    if S is None or len(S["t"]) == 0:
        return {"t": [], "pts": "", "bbox": "", "n": 0, "total": len(log)}
    bbox = np.clip(S["bbox"] * 10000, -32000, 32000).astype("<i2")
    return {"t": [round(float(x), 3) for x in S["t"]], "pts": encode_many(S["lm"]),
            "bbox": base64.b64encode(bbox.tobytes()).decode("ascii"), "n": int(len(S["t"])), "total": len(log)}


def _claim(c: dict) -> dict:
    return {k: c.get(k) for k in FIELDS_CLAIM if k in c}


def _meta(meta: dict, duration: float, subject, language, thresholds: dict) -> dict:
    st = settings()
    return {
        "id": meta.get("id"), "name": meta.get("name"), "duration": duration,
        "video": meta.get("video"), "source": meta.get("source"), "status": meta.get("status"),
        "engine": {"name": ENGINE_NAME, "version": ENGINE_VERSION}, "disclaimer": DISCLAIMER,
        "subject": subject, "language": language, "thresholds": thresholds,
        "rewind": st.rewind_seconds, "tail": st.tail_seconds, "created": meta.get("created"),
        "contexts": {k: v["label"] for k, v in asset("signals.json").get("contexts", {}).items() if not k.startswith("_")},
        "has_video": (meta.get("video") is not None) or meta.get("source", {}).get("kind") in ("webcam", "phone", "window", "extension", "zoom"),
    }


def _gaze_view(log) -> list[dict]:
    with log.lock:
        persons = sorted(p for p in log.by_person if p >= 0)
    return gazemod.looking(log, persons)


def _gaze_people(log) -> list[dict]:
    view = _gaze_view(log)
    return [s for p in sorted({g["person"] for g in view}) if (s := gazemod.summary(view, p))]


def from_analyzer(an) -> dict:
    subj = an.subject()
    with an.lock:
        claims = [_claim(an.claim_full(c)) for c in an.claims]
        words = list(an.words)
        segs = [{"start": s["start"], "end": s["end"], "spk": s["spk"]} for s in an.segments]
        pcurve = list(an.pcurve)
    return {
        "v": 1,
        "meta": _meta(an.session.meta, an.duration(), subj, an.language,
                      {"attention": an.st.attention_threshold, "lie": an.st.lie_threshold}),
        "frames": _frames(an.log, subj),
        "others": an.others_view(), "offmic": list(an.offmic),
        "gaze": an.gaze_view(), "gaze_people": an.gaze_people(),
        "wave": base64.b64encode(bytes(an.wave)).decode("ascii"), "wave_step": 0.02,
        "words": words, "segments": segs,
        "speakers": {str(k): an.is_subject_speaker(k) for k in range(len(an.clusters.centroids))},
        "claims": claims, "micro": list(an.micro), "blinks": list(an.blinks), "pcurve": pcurve,
        "live": an.live, "done": an.done.is_set(),
    }


def from_session(s: Session) -> dict:
    ev = s.read_json("evidence.json", {}) or {}
    tr = s.read_json("transcript.json", {}) or {}
    subj = ev.get("subject", s.meta.get("subject"))
    log = FaceLog.load(s.path("frames.npz")) if s.path("frames.npz").is_file() else FaceLog()
    wave = np.load(s.path("wave.npy")) if s.path("wave.npy").is_file() else np.zeros(0, np.uint8)
    th = ev.get("thresholds") or {"attention": settings().attention_threshold, "lie": settings().lie_threshold}
    return {
        "v": 1,
        "meta": _meta(s.meta, s.meta.get("duration") or 0.0, subj, tr.get("language"), th),
        "frames": _frames(log, subj if subj is not None else -1),
        "others": emotions.others(log, subj if subj is not None else -1), "offmic": ev.get("offmic", []),
        "gaze": _gaze_view(log), "gaze_people": _gaze_people(log),
        "wave": base64.b64encode(wave.tobytes()).decode("ascii"), "wave_step": 0.02,
        "words": tr.get("words", []),
        "segments": [{"start": x["start"], "end": x["end"], "spk": x["spk"]} for x in tr.get("segments", [])],
        "speakers": {k: v.get("subject") for k, v in (tr.get("speakers") or {}).items()},
        "claims": [_claim(c) for c in ev.get("claims", [])],
        "micro": ev.get("micro", []), "blinks": ev.get("blinks", []), "pcurve": ev.get("pcurve", []),
        "live": False, "done": s.meta.get("status") == "done",
    }


def save_claim_fields(s: Session, cid: int, fields: dict) -> dict | None:
    """Aggiorna nota, giudizio o riscontro di un'affermazione nella sessione salvata."""
    ev = s.read_json("evidence.json", {}) or {}
    for c in ev.get("claims", []):
        if c.get("id") == cid:
            c.update(fields)
            s.write_json("evidence.json", ev)
            return c
    return None


def media_path(s: Session) -> Path | None:
    p = s.path("original.mp4")
    return p if p.is_file() else None
