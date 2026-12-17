"""Le tre uscite: video affiancato, pagina HTML, video degli spezzoni.

Prima di produrle, se la funzione «spiegazione_dettagliata» ha una strada, si scrivono le
spiegazioni lunghe delle frasi segnalate (una volta: restano nella sessione).
"""
from __future__ import annotations

import logging

from ..session import Session
from .. import timeline as tl

log = logging.getLogger("radar.export")


def _detailed_explanations(s: Session, job) -> None:
    from ..llm import router
    from ..llm.tasks import detailed_explanation
    if not router.configured("spiegazione_dettagliata"):
        return
    ev = s.read_json("evidence.json", {}) or {}
    todo = [c for c in ev.get("claims", []) if (c.get("verdict") or {}).get("label") in ("LIE", "FABRICATED")
            and not c.get("explanation_detail")]
    for k, c in enumerate(todo):
        if job.cancel.is_set():
            return
        job.update(0.01, f"writing detailed explanation {k + 1}/{len(todo)}")
        try:
            text = detailed_explanation(c, f"deception-radar-{s.id}")
        except Exception as e:  # noqa: BLE001 - senza LLM resta la spiegazione a modello fisso
            log.warning("spiegazione dettagliata: %s", e)
            return
        if text:
            c["explanation_detail"] = text
    s.write_json("evidence.json", ev)


def run_export(s: Session, kind: str, job, params: dict) -> dict:
    _detailed_explanations(s, job)
    data = tl.from_session(s)
    if kind == "html":
        from .report import export_html
        return export_html(s, data, job, params)
    from .video import export_video
    return export_video(s, data, job, params, clips=(kind == "clips"))
