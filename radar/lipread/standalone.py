"""Lettura labiale da sola, senza il rilevatore di menzogne (richiesta dell'utente).

Un video o un link: si tracciano solo i volti (MediaPipe + identità SFace, come nel radar), si
riconosce la lingua dall'audio (Whisper small, solo per scegliere il modello) e si leggono le labbra
della persona più presente. Niente analisi della voce, niente frasi giudicate, niente indice. Le altre
persone si leggono poi dalla pagina «Lip reading».
"""
from __future__ import annotations

import time
from pathlib import Path

from ..config import settings
from ..session import Session
from . import MODELS, installed


def start(kind: str, value: str, name: str | None = None) -> Session:
    label = name or (Path(value).stem if kind == "file" else value.split("?")[0].rstrip("/").split("/")[-1] or "video")
    return Session.create(f"Lips · {label}"[:80], f"lips-{kind}", value, {"file": value} if kind == "file" else None)


def detect_language(media: Path) -> str | None:
    """La lingua dei primi 30 secondi di parlato, con Whisper small (si usa solo per scegliere il modello)."""
    try:
        import torch
        import whisper
        model = whisper.load_model("small", device="cuda" if torch.cuda.is_available() else "cpu")
        audio = whisper.pad_or_trim(whisper.load_audio(str(media)))
        mel = whisper.log_mel_spectrogram(audio, n_mels=model.dims.n_mels).to(model.device)
        _, probs = model.detect_language(mel)
        lang = max(probs, key=probs.get)
        del model
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        return lang
    except Exception:  # noqa: BLE001 - senza audio o senza Whisper si sceglie a mano
        return None


def run(s: Session, job, lang: str | None = None) -> dict:
    from ..ingest import file as fsrc
    from ..store import FaceLog
    from ..video.face import FaceAnalyzer
    from .session import run_person

    if not installed():
        raise RuntimeError("no lip reading model installed: download them from the Lip reading page")
    src = s.meta["source"]
    s.set(status="running")
    try:
        if s.meta["source"]["kind"] == "lips-url":
            job.update(0.01, "downloading the video")
            path = fsrc.download(src["value"], s.dir / "download", "source",
                                 cookies_browser=settings().cookies_browser)
        else:
            path = Path(src["value"])
        job.update(0.04, "preparing the video")
        media = fsrc.ensure_browser_playable(path, s.path("original.mp4"))
        info = fsrc.probe(media)
        v = info.get("video")
        if not v:
            raise RuntimeError("this file has no video: there are no lips to read")
        s.set(video={"width": v["width"], "height": v["height"], "fps": v["fps"], "codec": v.get("codec")},
              duration=info["duration"])
        # volti, fotogramma per fotogramma
        face = FaceAnalyzer(max_faces=settings().max_faces, hands=False, rppg=False)
        log = FaceLog()
        dur = max(1.0, info["duration"])
        last = None
        t_report = time.monotonic()
        # i punti del volto sono normalizzati: si cercano su fotogrammi ridotti, la bocca si ritaglia
        # poi dal video a piena risoluzione
        for t, rgb in fsrc.iter_video(media):
            if job.cancel.is_set():
                break
            faces = face.process(rgb, t, (t - last) if last is not None else 1 / 25)
            last = t
            for drop, keep in face.take_merges():
                log.merge_person(drop, keep)
            log.add(t, faces)
            if time.monotonic() - t_report > 1.0:
                t_report = time.monotonic()
                job.update(0.05 + 0.5 * min(1.0, t / dur), f"faces {t:.0f}/{dur:.0f} s")
        face.close()
        log.save(s.path("frames.npz"))
        secs = log.persons_seconds()
        if not secs:
            raise RuntimeError("no face found in this video")
        subject = max(secs, key=secs.get)
        if not lang:
            job.update(0.56, "recognising the language")
            lang = detect_language(media)
        if lang and lang[:2] not in installed():
            lang = None
        lang = (lang or ("en" if "en" in installed() else next(iter(installed()))))[:2]
        s.write_json("transcript.json", {"language": lang, "segments": [], "words": []})
        s.set(persons={str(k): round(v_, 1) for k, v_ in secs.items()}, subject=subject, language=lang,
              lipreading={"lang": lang, "model": MODELS[lang]["label"]})
        res = run_person(s, job, subject, lang=lang)
        s.set(status="done")
        return {"person": subject, "lang": lang, **res}
    except Exception as e:
        s.set(status="error", error=str(e)[:300])
        raise
