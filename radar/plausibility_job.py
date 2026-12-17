"""Plausibilità del contenuto a posteriori, su una sessione già analizzata.

Per ogni affermazione del soggetto chiede alla funzione «plausibilita» un giudizio fatto solo di
ragionamento tecnico, storico e di contesto (niente notizie, niente ricerche). Il risultato è una
nota accanto all'affermazione: non entra nell'indice, che viene solo da voce ed espressioni.
"""
from __future__ import annotations

from .llm import router
from .llm.tasks import plausibility_of
from .reanalyze import load_analyzer
from .session import Session


def run_plausibility(s: Session, job, scope: str = "all") -> dict:
    if not router.configured("plausibilita"):
        raise RuntimeError("the “Content plausibility” route is not configured (Settings → Routing)")
    an = load_analyzer(s)
    claims = [c for c in an.claims if c.get("role") == "subject" and c.get("verdict")]
    if scope == "flagged":
        claims = [c for c in claims if c["verdict"]["label"] in ("LIE", "FABRICATED")]
    done = 0
    for k, c in enumerate(claims):
        if job.cancel.is_set():
            break
        job.update(k / max(1, len(claims)), f"claim {k + 1}/{len(claims)}")
        before = [x for x in an.claims if x["id"] < c["id"]]
        try:
            d = plausibility_of(c, before, s.meta.get("name") or "", f"deception-radar-{s.id}")
        except Exception as e:  # noqa: BLE001 - una risposta mancata non ferma le altre
            c.setdefault("llm", {})["plausibility_error"] = str(e)[:200]
            continue
        if d:
            c["llm"] = {**(c.get("llm") or {}), **d}
            done += 1
    # la nota entra nelle righe della frase; l'indice non cambia (la riga è fuori indice)
    an.rescore_all()
    an.save(frames=False)
    return {"claims": done}
