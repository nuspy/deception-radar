"""Rifà da zero l'analisi di una sessione da file, nella stessa cartella (sovrascrive).

    python tools/redo_session.py <sessione>

Tiene il video originale e la sorgente scaricata; cancella e ricalcola volti, voce, trascrizione,
indici, esiti e uscite. I rimandi alle altre notizie già trovati (`external_check`), le note, i
giudizi e le valutazioni umane si riportano sulle frasi nuove con lo stesso testo.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from radar.config import ensure_dirs  # noqa: E402
from radar.engine import Analyzer  # noqa: E402
from radar.ingest.runner import FileSource  # noqa: E402
from radar.llm.tasks import ClaimLLM  # noqa: E402
from radar.session import Session  # noqa: E402

KEEP_FIELDS = ("external_check", "note", "judgement", "human")


def main(sid: str) -> int:
    ensure_dirs()
    s = Session(sid)
    if not s.exists():
        print("sessione non trovata")
        return 1
    src = s.meta.get("source", {}).get("file") or s.meta.get("source", {}).get("value")
    if not src or not Path(src).is_file():
        print("sorgente non trovata:", src)
        return 1
    old = s.read_json("evidence.json", {}) or {}
    keep = {c["text"].strip(): {k: c[k] for k in KEEP_FIELDS if c.get(k)} for c in old.get("claims", [])}
    for name in ("frames.npz", "audio.wav", "prosody.npz", "wave.npy", "transcript.json", "evidence.json", "jobs.json"):
        s.path(name).unlink(missing_ok=True)
    exp = s.path("exports")
    if exp.is_dir():
        shutil.rmtree(exp)
    exp.mkdir()
    s.set(status="created", profile_suggestion=None, reanalysis=None)
    llm = ClaimLLM() if ClaimLLM.any_configured() else None
    an = Analyzer(s, live=False, llm=llm)
    if s.meta.get("profile"):
        an.use_profile(s.meta["profile"])
    fsrc = FileSource(an, Path(src))
    fsrc.start()
    an.wait()
    ev = s.read_json("evidence.json", {}) or {}
    restored = 0
    for c in ev.get("claims", []):
        k = keep.get(c["text"].strip())
        if k:
            c.update(k)
            restored += 1
    s.write_json("evidence.json", ev)
    flagged = sum(1 for c in ev.get("claims", []) if (c.get("verdict") or {}).get("label") in ("LIE", "FABRICATED"))
    plaus = sum(1 for c in ev.get("claims", []) if (c.get("llm") or {}).get("plausibility") is not None)
    print(f"affermazioni {len(ev.get('claims', []))}, segnalate {flagged}, con plausibilita {plaus}, campi riportati {restored}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
