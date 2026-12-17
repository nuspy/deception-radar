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


SYS_SECOND = (
    "You are the second opinion of an automated deception radar. You see three frames of a person while they say "
    "one claim (start, middle, end), the transcript and the radar's measurements against the person's baseline. Say "
    "whether what is visible supports the radar's reading of the face (tension, gaze, expressions) or suggests a "
    "harmless explanation (lighting, camera angle, reading a script, emotion unrelated to lying). Do not judge if the "
    "content is true. Reply with JSON only: {\"agree\": 0..1, \"notes\": \"two sentences in English\"}"
)


def _frames_b64(video, times: list[float], width: int = 512) -> list[str]:
    import base64
    import av
    import cv2
    out = []
    with av.open(str(video)) as c:
        if not c.streams.video:
            return out
        s = c.streams.video[0]
        for t in times:
            c.seek(int(max(0.0, t) / s.time_base), stream=s, backward=True)
            for fr in c.decode(s):
                if fr.time is not None and fr.time >= t - 0.05:
                    img = fr.to_ndarray(format="bgr24")
                    h, w = img.shape[:2]
                    sc = width / max(w, 1)
                    img = cv2.resize(img, (width, int(h * sc)))
                    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
                    if ok:
                        out.append(base64.b64encode(buf.tobytes()).decode("ascii"))
                    break
    return out


def _second_opinions(s: Session, job) -> None:
    """Livello 3: un modello che vede le immagini guarda le frasi segnalate (una volta per frase)."""
    from ..llm import router
    if not router.configured("secondo_parere"):
        return
    video = s.path("original.mp4")
    if not video.is_file():
        return
    ev = s.read_json("evidence.json", {}) or {}
    todo = [c for c in ev.get("claims", []) if (c.get("verdict") or {}).get("label") in ("LIE", "FABRICATED")
            and not (c.get("llm") or {}).get("second_opinion")]
    for k, c in enumerate(todo):
        if job.cancel.is_set():
            break
        job.update(0.01, f"second opinion {k + 1}/{len(todo)}")
        frames = _frames_b64(video, [c["start"], (c["start"] + c["end"]) / 2, c["end"]])
        top = sorted(c.get("contribs") or [], key=lambda x: -x.get("w", 0))[:6]
        prompt = (f"Claim: \"{c['text']}\"\nRadar: {c['verdict']['label']} {c['verdict']['p'] * 100:.1f}%\n"
                  "Measurements:\n" + "\n".join(f"- {x['text']}" for x in top))
        try:
            text, route = router.complete_vision("secondo_parere", SYS_SECOND, prompt, frames, max_tokens=300,
                                                 context=f"deception-radar-{s.id}")
            d = router.parse_json(text)
            c.setdefault("llm", {})["second_opinion"] = {"agree": float(d.get("agree", 0)), "notes": str(d.get("notes", ""))[:500],
                                                         "route": route}
        except Exception as e:  # noqa: BLE001 - senza secondo parere le uscite si fanno lo stesso
            log.warning("secondo parere: %s", e)
            break
    s.write_json("evidence.json", ev)


def run_export(s: Session, kind: str, job, params: dict) -> dict:
    _detailed_explanations(s, job)
    _second_opinions(s, job)
    data = tl.from_session(s)
    if kind == "html":
        from .report import export_html
        return export_html(s, data, job, params)
    from .video import export_video
    return export_video(s, data, job, params, clips=(kind == "clips"))
