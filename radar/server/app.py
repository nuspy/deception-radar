"""Il server del radar: API, WebSocket degli eventi, GUI, llmswitch sotto `/llm`."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import socket
import time
from collections import deque
from dataclasses import asdict
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.cors import CORSMiddleware

from .. import DISCLAIMER, ENGINE_NAME, ENGINE_VERSION, __version__, jobs
from ..audio import stt
from ..config import DATA_DIR, MODELS_DIR, ROOT, UI_DIST, asset, ensure_dirs, settings
from ..llm import harness, routing
from ..session import Session, delete_session, list_sessions, rebuild_index
from .. import timeline as tl
from .manager import manager, uploads_dir

log = logging.getLogger("radar.server")

app = FastAPI(title="Deception Radar", version=__version__)
CALLS: deque = deque(maxlen=500)


class CallLog(BaseHTTPMiddleware):
    """Registro delle chiamate alle API: le prove dalla GUI controllano che i parametri arrivati qui
    siano quelli impostati nella GUI."""

    async def dispatch(self, request: Request, call_next):
        body = None
        path = request.url.path
        if path.startswith("/api/") and not path.startswith("/api/_calls") and request.method in ("POST", "PUT", "PATCH", "DELETE"):
            ct = request.headers.get("content-type", "")
            if "json" in ct and int(request.headers.get("content-length") or 0) < 200_000:
                raw = await request.body()
                try:
                    body = json.loads(raw or b"null")
                except ValueError:
                    body = raw[:200].decode("utf-8", "replace")
        t0 = time.time()
        resp = await call_next(request)
        if path == "/api/osint/keys" and body:
            body = {**body, "value": "***" if body.get("value") else ""}
        if path.startswith("/api/") and not path.startswith("/api/_calls"):
            CALLS.append({"t": t0, "method": request.method, "path": path,
                          "query": dict(request.query_params), "body": body, "status": resp.status_code})
        # accesso dalla rete privata (estensione, telefono): il browser lo chiede con un preflight
        resp.headers["Access-Control-Allow-Private-Network"] = "true"
        return resp


app.add_middleware(CallLog)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
async def _startup():
    ensure_dirs()
    manager.loop = asyncio.get_running_loop()
    rebuild_index()


def _mount_llmswitch() -> None:
    """Il blueprint Flask di llmswitch così com'è, sotto /llm (adattatore WSGI)."""
    try:
        from a2wsgi import WSGIMiddleware
        from flask import Flask
        from llmswitch.flask import make_blueprint
        from ..llm.router import registry
        fl = Flask("llmswitch-in-radar")
        fl.register_blueprint(make_blueprint(registry(), url_prefix=""))
        app.mount("/llm", WSGIMiddleware(fl))
    except Exception as e:  # noqa: BLE001
        log.warning("llmswitch non montato: %s", e)


def _session(sid: str) -> Session:
    s = Session(sid)
    if not s.exists():
        raise HTTPException(404, "session not found")
    return s


def _lan_ips() -> list[str]:
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    return sorted(ip for ip in ips if not ip.startswith("127."))


# --- sistema -----------------------------------------------------------------

@app.get("/api/health")
def health():
    import torch
    return {
        "ok": True, "app": __version__, "engine": {"name": ENGINE_NAME, "version": ENGINE_VERSION},
        "no_llm": bool(os.environ.get("RADAR_NO_LLM")),
        "disclaimer": DISCLAIMER, "whisper": {"model": settings().whisper_model, "available": stt.available(),
                                              "installed": stt.installed()},
        "models": {"face": (MODELS_DIR / "face_landmarker.task").is_file(),
                   "hands": (MODELS_DIR / "hand_landmarker.task").is_file()},
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
        "running": list(manager.running), "lan": _lan_ips(), "port": app.state.port if hasattr(app.state, "port") else None,
    }


@app.get("/api/_calls")
def calls(since: float = 0.0):
    return [c for c in CALLS if c["t"] > since]


@app.get("/api/settings")
def get_settings():
    return asdict(settings())


@app.put("/api/settings")
async def put_settings(request: Request):
    return asdict(settings().update(await request.json()))


# --- sessioni ----------------------------------------------------------------

@app.get("/api/sessions")
def sessions():
    out = list_sessions()
    for s in out:
        r = manager.get(s["id"])
        s["running"] = r is not None
        if r is not None:
            s["phase"], s["progress"] = r.phase, r.progress
    return out


@app.put("/api/upload")
async def upload(request: Request, name: str):
    """Il file arriva come corpo della richiesta (niente multipart): si salva a pezzi."""
    safe = "".join(ch for ch in Path(name).name if ch.isalnum() or ch in "._- ") or "video"
    dest = uploads_dir() / f"{int(time.time())}_{safe}"
    with dest.open("wb") as f:
        async for chunk in request.stream():
            f.write(chunk)
    return {"path": str(dest), "name": Path(name).stem, "size": dest.stat().st_size}


@app.post("/api/sessions")
async def create_session(request: Request):
    d = await request.json()
    kind = d.get("kind")
    pace = 1.0 if (d.get("mode") or settings().file_mode) == "paced" else 0.0
    if kind == "file":
        p = Path(d.get("path") or "")
        if not p.is_file():
            raise HTTPException(400, "file not found")
        r = manager.start_file(p, d.get("name") or p.stem, pace=pace, profile=d.get("profile") or None)
    elif kind == "url":
        url = (d.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            raise HTTPException(400, "invalid link")
        r = manager.start_url(url, d.get("name") or None, pace=pace, profile=d.get("profile") or None)
    elif kind == "window":
        from ..ingest.window import start_window
        r = start_window(manager, d)
    else:
        raise HTTPException(400, "unknown source kind")
    return {"id": r.session.id, "name": r.session.meta.get("name")}


@app.get("/api/sessions/{sid}")
def get_session(sid: str):
    s = _session(sid)
    r = manager.get(sid)
    meta = dict(s.meta)
    meta["running"] = r is not None
    if r is not None:
        meta["phase"], meta["progress"] = r.phase, r.progress
    if r is not None and r.analyzer is not None:
        meta["persons"] = {str(k): round(v, 1) for k, v in r.analyzer.log.persons_seconds().items()}
    else:
        meta["persons"] = (s.read_json("evidence.json", {}) or {}).get("persons") or {}
    meta["jobs"] = jobs.for_session(sid)
    meta["exports"] = _exports(s)
    return meta


@app.delete("/api/sessions/{sid}")
def remove_session(sid: str):
    if manager.get(sid):
        manager.stop(sid)
        raise HTTPException(409, "session is running: stopped, delete again when it has finished")
    delete_session(sid)
    return {"ok": True}


@app.patch("/api/sessions/{sid}")
async def rename_session(sid: str, request: Request):
    s = _session(sid)
    d = await request.json()
    if d.get("name"):
        s.set(name=str(d["name"])[:120])
    return s.meta


@app.get("/api/sessions/{sid}/timeline")
def timeline(sid: str):
    r = manager.get(sid)
    if r is not None and r.analyzer is not None:
        return JSONResponse(tl.from_analyzer(r.analyzer))
    return JSONResponse(tl.from_session(_session(sid)))


@app.get("/api/sessions/{sid}/media")
def media(sid: str):
    s = _session(sid)
    p = tl.media_path(s)
    if p is None:
        raise HTTPException(404, "no media")
    return FileResponse(p, media_type="video/mp4")


@app.post("/api/sessions/{sid}/stop")
def stop(sid: str):
    return {"ok": manager.stop(sid)}


@app.post("/api/sessions/{sid}/subject")
async def set_subject(sid: str, request: Request):
    d = await request.json()
    pid = d.get("person")
    pid = None if pid is None or pid == "auto" else int(pid)
    r = manager.get(sid)
    if r is not None and r.analyzer is not None:
        r.analyzer.set_subject(pid)
        return {"ok": True, "live": True}
    from ..reanalyze import reanalyze
    s = _session(sid)
    job = jobs.start("reanalyze", sid, {"subject": pid}, lambda j: reanalyze(s, j, subject=pid),
                     on_change=lambda j: manager.broadcast(sid, {"type": "job", "job": j.json()}))
    return {"ok": True, "job": job.id}


# contesti delle frasi che si possono scegliere a mano (radar/assets/signals.json)
CONTEXTS = [k for k in asset("signals.json").get("contexts", {}) if not k.startswith("_")]


def _on_job(sid: str):
    """Avvisa la GUI dell'avanzamento; a ricalcolo finito le manda la sessione aggiornata."""
    sent = []

    def fn(j) -> None:
        manager.broadcast(sid, {"type": "job", "job": j.json()})
        if j.kind in ("reanalyze", "plausibility", "lipreading", "lipread-person") and j.state == "done" \
                and j.finished and not sent:
            sent.append(True)
            snap = tl.from_session(_session(sid))
            manager.broadcast(sid, {"type": "snapshot", "timeline": snap, "running": False, "phase": "done"})
    return fn


@app.post("/api/sessions/{sid}/reanalyze")
async def reanalyze_route(sid: str, request: Request):
    d = await request.json()
    s = _session(sid)
    if manager.get(sid):
        raise HTTPException(409, "session is still running")
    from ..reanalyze import reanalyze
    job = jobs.start("reanalyze", sid, d, lambda j: reanalyze(s, j, **{k: d[k] for k in (
        "baseline_mode", "baseline_seconds", "attention_threshold", "lie_threshold", "subject") if k in d}),
        on_change=_on_job(sid))
    return {"job": job.id}


@app.patch("/api/sessions/{sid}/claims/{cid}")
async def patch_claim(sid: str, cid: int, request: Request):
    d = await request.json()
    fields = {k: d[k] for k in ("note", "judgement", "human", "context_set") if k in d}
    if "context_set" in fields and fields["context_set"] not in (None, *CONTEXTS):
        raise HTTPException(400, "unknown context")
    if isinstance(fields.get("human"), dict):
        # la percezione di chi rivede: cinque valori 0-100 (o null) e quando è stata data
        keep = ("truthful", "lie", "invented", "unconvinced", "uninformed")
        fields["human"] = {k: (None if fields["human"].get(k) is None else max(0, min(100, int(fields["human"][k]))))
                           for k in keep} | {"at": time.time()}
    r = manager.get(sid)
    if r is not None and r.analyzer is not None and cid < len(r.analyzer.claims):
        r.analyzer.claims[cid].update(fields)
    s = _session(sid)
    c = tl.save_claim_fields(s, cid, fields)
    manager.broadcast(sid, {"type": "claim_fields", "id": cid, **fields})
    pid = s.meta.get("profile")
    if "context_set" in fields and r is None:
        # contesto scelto a mano: la sessione si ricalcola (la base dipende dal contesto delle frasi)
        from ..reanalyze import reanalyze
        jobs.start("reanalyze", sid, {"context": fields["context_set"], "claim": cid}, lambda j: reanalyze(s, j),
                   on_change=_on_job(sid))
    if pid and ("human" in fields or "judgement" in fields):
        # le etichette della persona sono cambiate: si ricalcola il suo profilo in background
        from .. import profiles
        asyncio.get_running_loop().run_in_executor(None, profiles.recompute, pid)
    return c or {"ok": True}


# --- riscontro in rete e uscite ----------------------------------------------

@app.post("/api/sessions/{sid}/factcheck")
async def factcheck(sid: str, request: Request):
    d = await request.json() if int(request.headers.get("content-length") or 0) else {}
    s = _session(sid)
    if manager.get(sid):
        raise HTTPException(409, "session is still running")
    from ..factcheck.checker import run_factcheck
    job = jobs.start("factcheck", sid, d, lambda j: run_factcheck(s, j, scope=d.get("scope"),
                                                                   claim_ids=d.get("claims"),
                                                                   mode=d.get("mode"), harness_id=d.get("harness")),
                     on_change=lambda j: manager.broadcast(sid, {"type": "job", "job": j.json()}))
    return {"job": job.id}


@app.get("/api/lipreading")
def lipreading_models():
    """I modelli di lettura labiale installati (radar/lipread), per lingua."""
    from ..lipread import MODELS, installed
    from ..lipread.install import SIZE_MB, SOURCES, TERMS
    have = installed()
    busy = next((j.json() for j in jobs.all_jobs() if j.kind == "lipreading-install"
                 and j.state in ("queued", "running")), None)
    return {"installed": {k: {"label": v["label"], "wer": v["wer"]} for k, v in have.items()},
            "available": {k: {"label": v["label"], "wer": v["wer"], "mb": SIZE_MB.get(k)} for k, v in MODELS.items()},
            "terms": TERMS, "sources": SOURCES, "installing": busy}


@app.post("/api/lipreading/install")
async def lipreading_install(request: Request):
    """Scarica i modelli scelti direttamente dalle fonti dei loro autori, dopo che l'utente ne accetta i termini."""
    d = await request.json()
    if d.get("accept") is not True:
        raise HTTPException(400, "the authors' terms must be accepted first")
    from ..lipread.install import install
    langs = [str(x) for x in d.get("langs") or []]
    job = jobs.start("lipreading-install", None, {"langs": langs}, lambda j: install(langs, j))
    return {"job": job.id}


@app.post("/api/sessions/{sid}/lipreading")
async def lipreading(sid: str, request: Request):
    """Lettura labiale sulla sessione: testo dalle labbra, coincidenza con la voce, chi parla, fuori microfono,
    tratti senza audio. Tutto fuori indice."""
    d = await request.json() if int(request.headers.get("content-length") or 0) else {}
    s = _session(sid)
    if manager.get(sid):
        raise HTTPException(409, "session is still running")
    from ..lipread import installed
    if not installed():
        raise HTTPException(400, "no lip reading model installed: download them from the Lip reading page")
    from ..lipread.session import run_lipreading
    job = jobs.start("lipreading", sid, d, lambda j: run_lipreading(s, j, uses=d.get("uses"), lang=d.get("lang")),
                     on_change=_on_job(sid))
    return {"job": job.id}


@app.post("/api/lips")
async def lips_only(request: Request):
    """Lettura labiale da sola, senza il rilevatore di menzogne: un file caricato o un link."""
    d = await request.json()
    from ..lipread import installed
    if not installed():
        raise HTTPException(400, "no lip reading model installed: download them from the Lip reading page")
    from ..lipread import standalone
    kind = d.get("kind")
    if kind == "file":
        p = Path(d.get("path") or "")
        if not p.is_file():
            raise HTTPException(400, "file not found")
        s = standalone.start("file", str(p), d.get("name"))
    elif kind == "url":
        u = (d.get("url") or "").strip()
        if not u.startswith(("http://", "https://")):
            raise HTTPException(400, "invalid link")
        s = standalone.start("url", u, d.get("name"))
    else:
        raise HTTPException(400, "kind must be file or url")
    job = jobs.start("lips", s.id, d, lambda j: standalone.run(s, j, lang=d.get("lang")), on_change=_on_job(s.id))
    return {"id": s.id, "job": job.id}


@app.post("/api/sessions/{sid}/lipread-person")
async def lipread_person(sid: str, request: Request):
    """Pagina «Lip reading»: le labbra di una persona, tratto per tratto."""
    d = await request.json()
    s = _session(sid)
    if manager.get(sid):
        raise HTTPException(409, "session is still running")
    from ..lipread.session import run_person
    pid = int(d["person"])
    job = jobs.start("lipread-person", sid, d, lambda j: run_person(
        s, j, pid, d.get("start"), d.get("end"), d.get("lang")), on_change=_on_job(sid))
    return {"job": job.id}


@app.get("/api/sessions/{sid}/lipread/{pid}")
def lipread_result(sid: str, pid: int):
    s = _session(sid)
    d = s.read_json(f"lipread_p{pid}.json", None)
    if d is None:
        raise HTTPException(404, "no lip reading for this person yet")
    return d


@app.get("/api/sessions/{sid}/persons/{pid}/face.jpg")
def person_face(sid: str, pid: int):
    """Il volto di una persona: il fotogramma in cui è più grande, ritagliato con un po' di margine."""
    s = _session(sid)
    cache = s.path(f"face_p{pid}.jpg")
    if cache.is_file():
        return FileResponse(cache, media_type="image/jpeg")
    from ..store import FaceLog
    log_ = FaceLog.load(s.path("frames.npz")) if s.path("frames.npz").is_file() else None
    media = tl.media_path(s)
    if log_ is None or media is None:
        raise HTTPException(404, "no video")
    S = log_.series(pid)
    if not len(S["t"]):
        raise HTTPException(404, "no such person")
    size = (S["bbox"][:, 2] - S["bbox"][:, 0]) * (S["bbox"][:, 3] - S["bbox"][:, 1])
    i = int(np.argmax(size))
    t, bb = float(S["t"][i]), S["bbox"][i]
    import av
    import cv2
    with av.open(str(media)) as c:
        st = c.streams.video[0]
        c.seek(int(max(0.0, t - 0.5) / st.time_base), stream=st, backward=True)
        img = None
        for fr in c.decode(st):
            img = fr.to_ndarray(format="bgr24")
            if fr.pts is not None and float(fr.pts * st.time_base) >= t:
                break
    if img is None:
        raise HTTPException(404, "frame not found")
    h, w = img.shape[:2]
    x0, y0, x1, y1 = bb[0] * w, bb[1] * h, bb[2] * w, bb[3] * h
    m = 0.25 * max(x1 - x0, y1 - y0)
    crop = img[max(0, int(y0 - m)):min(h, int(y1 + m)), max(0, int(x0 - m)):min(w, int(x1 + m))]
    crop = cv2.resize(crop, (160, int(160 * crop.shape[0] / max(1, crop.shape[1]))))
    cv2.imwrite(str(cache), crop, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return FileResponse(cache, media_type="image/jpeg")


@app.post("/api/sessions/{sid}/plausibility")
async def plausibility(sid: str, request: Request):
    """Plausibilità del contenuto (LLM, niente notizie): una nota per frase, fuori dall'indice."""
    d = await request.json() if int(request.headers.get("content-length") or 0) else {}
    s = _session(sid)
    if manager.get(sid):
        raise HTTPException(409, "session is still running")
    from ..plausibility_job import run_plausibility
    job = jobs.start("plausibility", sid, d, lambda j: run_plausibility(s, j, scope=d.get("scope") or "all"),
                     on_change=_on_job(sid))
    return {"job": job.id}


@app.post("/api/sessions/{sid}/exports")
async def export(sid: str, request: Request):
    d = await request.json()
    kind = d.get("kind")
    s = _session(sid)
    if manager.get(sid):
        raise HTTPException(409, "session is still running")
    if kind not in ("video", "html", "clips"):
        raise HTTPException(400, "unknown export")
    from ..export import run_export
    job = jobs.start(f"export-{kind}", sid, d, lambda j: run_export(s, kind, j, d),
                     on_change=lambda j: manager.broadcast(sid, {"type": "job", "job": j.json()}))
    return {"job": job.id}


def _exports(s: Session) -> list[dict]:
    d = s.path("exports")
    if not d.is_dir():
        return []
    out = []
    for p in sorted(d.iterdir()):
        if p.is_file() and p.suffix.lower() in (".mp4", ".zip"):
            out.append({"name": p.name, "size": p.stat().st_size, "mtime": p.stat().st_mtime})
        elif p.is_dir() and (p / "report.html").is_file():
            out.append({"name": p.name + "/report.html", "size": sum(f.stat().st_size for f in p.rglob("*") if f.is_file()),
                        "mtime": (p / "report.html").stat().st_mtime, "folder": str(p)})
    return out


@app.get("/api/sessions/{sid}/exports")
def list_exports(sid: str):
    return _exports(_session(sid))


@app.get("/api/sessions/{sid}/exports/{name:path}")
def get_export(sid: str, name: str):
    s = _session(sid)
    p = (s.path("exports") / name).resolve()
    if not str(p).startswith(str(s.path("exports").resolve())) or not p.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(p)


@app.post("/api/sessions/{sid}/exports/{name:path}/open")
def open_export(sid: str, name: str):
    """Apre l'uscita sul PC (Esplora risorse / programma predefinito)."""
    import os
    s = _session(sid)
    p = (s.path("exports") / name).resolve()
    if not p.exists():
        raise HTTPException(404, "not found")
    os.startfile(str(p))  # noqa: S606 - file della sessione, aperto sul PC dell'utente
    return {"ok": True}


@app.get("/api/sessions/{sid}/jobs")
def session_jobs(sid: str):
    return jobs.for_session(sid)


@app.get("/api/jobs/{jid}")
def job(jid: str):
    j = jobs.get(jid)
    if j is None:
        raise HTTPException(404, "job not found")
    return j.json()


@app.post("/api/jobs/{jid}/cancel")
def job_cancel(jid: str):
    return {"ok": jobs.cancel(jid)}


# --- dal vivo ------------------------------------------------------------------

@app.post("/api/live/offer")
async def live_offer(request: Request):
    """Offerta WebRTC dal browser, dal telefono o dall'estensione. Nuova sessione o una esistente."""
    d = await request.json()
    sid = d.get("session")
    kinds = set(d.get("kinds") or ["video", "audio"])
    if sid:
        r = manager.get(sid)
        if r is None:
            raise HTTPException(404, "live session not found")
    else:
        r = manager.start_live(d.get("name") or "Live", d.get("source") or "webcam",
                               {k: d[k] for k in ("device", "platform", "page", "participant") if k in d},
                               profile=d.get("profile") or None)
        sid = r.session.id
    from ..ingest.live import LiveFeed
    if not isinstance(r.source, LiveFeed):
        raise HTTPException(400, "not a live session")
    ans = await manager.webrtc.offer(sid, r.source, d["sdp"], d["type"], kinds)
    return {**ans, "session": sid}


@app.get("/api/windows")
def windows():
    from ..ingest.window import list_windows
    return list_windows()


@app.get("/api/pairing")
def pairing(request: Request):
    """Indirizzi con cui il telefono raggiunge il PC (rete di casa o Tailscale)."""
    port = request.url.port or 80
    return {"urls": [f"http://{ip}:{port}" for ip in _lan_ips()], "port": port}


# --- strade, harness, Firecrawl ----------------------------------------------

@app.get("/api/routing")
def get_routing():
    from ..llm.router import describe
    data = routing.public()
    data["describe"] = {f: describe(f) for f in routing.FUNCTIONS}
    return data


@app.put("/api/routing")
async def put_routing(request: Request):
    d = await request.json()
    d.pop("function_info", None)
    d.pop("describe", None)
    for h in d.get("harnesses") or []:
        h.pop("has_key", None)
    routing.update(d)
    return get_routing()


@app.put("/api/harnesses/{hid}/key")
async def put_harness_key(hid: str, request: Request):
    d = await request.json()
    routing.set_secret(f"harness:{hid}", (d.get("key") or "").strip())
    return {"ok": True, "has_key": bool(routing.secret(f"harness:{hid}"))}


@app.post("/api/harnesses/{hid}/test")
def test_harness(hid: str):
    return harness.test(hid)


@app.get("/api/firecrawl")
def firecrawl_status():
    from ..factcheck.firecrawl_ctl import status
    return status()


@app.post("/api/firecrawl/{action}")
def firecrawl_action(action: str):
    from ..factcheck import firecrawl_ctl as fc
    if action == "start":
        return fc.ensure_running(reason="manual")
    if action == "stop":
        return fc.stop(force=True)
    raise HTTPException(400, "unknown action")


# --- profili delle persone -------------------------------------------------------

@app.get("/api/profiles")
def profiles_list():
    from .. import profiles
    return profiles.list_profiles()


@app.post("/api/profiles")
async def profiles_create(request: Request):
    from .. import profiles
    d = await request.json()
    p = profiles.create(d.get("name") or "Person")
    sid = d.get("session")
    if sid:
        _session(sid)
        return _link_profile(sid, p["id"])
    return profiles.summary(p)


@app.get("/api/profiles/{pid}")
def profiles_get(pid: str):
    from .. import profiles
    p = profiles.load(pid)
    if p is None:
        raise HTTPException(404, "profile not found")
    out = profiles.summary(p)
    out["weights"] = p.get("weights") or {}
    out["labels_count"] = p.get("labels_count") or {}
    out["baseline_features"] = {k: {"n": len(v), "median": float(np.median(v)) if v else None}
                                for k, v in (p.get("baseline") or {}).items()}
    out["session_rows"] = []
    for sid in p.get("sessions", []):
        s = Session(sid)
        if s.exists():
            out["session_rows"].append({"id": sid, "name": s.meta.get("name"), "created": s.meta.get("created"),
                                        "duration": s.meta.get("duration")})
    return out


@app.patch("/api/profiles/{pid}")
async def profiles_patch(pid: str, request: Request):
    from .. import profiles
    p = profiles.load(pid)
    if p is None:
        raise HTTPException(404, "profile not found")
    d = await request.json()
    if d.get("name"):
        p["name"] = str(d["name"])[:80]
        profiles.save(p)
    return profiles.summary(p)


@app.delete("/api/profiles/{pid}")
def profiles_delete(pid: str):
    from .. import profiles
    profiles.delete(pid)
    return {"ok": True}


@app.post("/api/profiles/{pid}/recompute")
def profiles_recompute(pid: str):
    from .. import profiles
    try:
        return profiles.summary(profiles.recompute(pid))
    except KeyError:
        raise HTTPException(404, "profile not found")


def _link_profile(sid: str, pid: str | None) -> dict:
    """Collega (o scollega) una sessione a un profilo e la rianalizza con la sua linea di base."""
    from .. import profiles
    from ..reanalyze import reanalyze
    s = _session(sid)
    old = s.meta.get("profile")
    if old and old != pid:
        try:
            profiles.unlink(old, sid)
        except KeyError:
            pass
    if manager.get(sid):
        raise HTTPException(409, "session is still running")
    job = jobs.start("reanalyze", sid, {"profile": pid}, lambda j: reanalyze(s, j, profile=pid),
                     on_change=lambda j: manager.broadcast(sid, {"type": "job", "job": j.json()}))
    if pid:
        s.set(profile_suggestion=None)
    return {"ok": True, "job": job.id, "profile": pid}


@app.post("/api/sessions/{sid}/profile")
async def session_profile(sid: str, request: Request):
    d = await request.json()
    return _link_profile(sid, d.get("profile") or None)


# --- connettori ----------------------------------------------------------------

@app.get("/api/connectors")
def connectors_get():
    from .. import connectors
    return connectors.public()


@app.put("/api/connectors")
async def connectors_put(request: Request):
    from .. import connectors
    return connectors.save(await request.json())


@app.post("/api/connectors/zoom/webhook")
async def zoom_webhook(request: Request):
    from ..connectors import zoom_rtms
    raw = await request.body()
    evt = json.loads(raw or b"{}")
    if evt.get("event") != "endpoint.url_validation" and not zoom_rtms.verify_signature(
            {k.lower(): v for k, v in request.headers.items()}, raw):
        raise HTTPException(401, "invalid signature")
    return zoom_rtms.on_webhook(manager, evt)


@app.post("/api/connectors/bots/join")
async def bots_join(request: Request):
    from ..connectors import bots
    d = await request.json()
    try:
        return bots.join(manager, d.get("meeting_url", ""), d.get("name"))
    except RuntimeError as e:
        raise HTTPException(400, str(e))


@app.websocket("/ws/attendee/{token}")
async def ws_attendee(ws: WebSocket, token: str):
    from ..connectors import bots
    await ws.accept()
    try:
        while True:
            msg = await ws.receive_json()
            await asyncio.get_running_loop().run_in_executor(None, bots.on_audio_message, token, msg)
    except WebSocketDisconnect:
        pass


# --- WebSocket ----------------------------------------------------------------

@app.websocket("/ws/sessions/{sid}")
async def ws_session(ws: WebSocket, sid: str):
    await ws.accept()
    q = manager.subscribe(sid)
    try:
        r = manager.get(sid)
        if r is not None and r.analyzer is not None:
            snap = await asyncio.get_running_loop().run_in_executor(None, tl.from_analyzer, r.analyzer)
        else:
            s = Session(sid)
            if not s.exists():
                await ws.send_json({"type": "error", "message": "session not found"})
                return
            snap = await asyncio.get_running_loop().run_in_executor(None, tl.from_session, s)
        await ws.send_json({"type": "snapshot", "timeline": snap,
                            "running": r is not None, "phase": r.phase if r else "done"})
        while True:
            evt = await q.get()
            if evt.get("type") == "attached":
                rr = manager.get(sid)
                if rr is not None and rr.analyzer is not None:
                    snap = await asyncio.get_running_loop().run_in_executor(None, tl.from_analyzer, rr.analyzer)
                    await ws.send_json({"type": "snapshot", "timeline": snap, "running": True, "phase": rr.phase})
                continue
            await ws.send_json(evt)
    except WebSocketDisconnect:
        pass
    except Exception:  # noqa: BLE001
        log.debug("websocket %s chiuso", sid, exc_info=True)
    finally:
        manager.unsubscribe(sid, q)


# --- GUI -------------------------------------------------------------------------

@app.get("/fakecall/")
def fakecall():
    """Pagina di prova dell'estensione: una «chiamata» con due miniature video."""
    return FileResponse(ROOT / "e2e" / "fakecall.html")


@app.get("/fakecall/clip.mp4")
def fakecall_clip():
    return FileResponse(ROOT / "testdata" / "clip60.mp4", media_type="video/mp4")


@app.get("/review/{run}")
def review_page(run: str):
    p = ROOT / "e2e" / "results" / run / "review.html"
    if not p.is_file():
        raise HTTPException(404, "review not found")
    return FileResponse(p)


@app.get("/review/{run}/{name:path}")
def review_file(run: str, name: str):
    base = (ROOT / "e2e" / "results" / run).resolve()
    p = (base / name).resolve()
    if not str(p).startswith(str(base)) or not p.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(p)


@app.post("/api/review/{run}/publish")
async def review_publish(run: str, request: Request):
    """Il bottone «Pubblica» della pagina di revisione: un .md con le sole prove segnalate."""
    d = await request.json()
    base = ROOT / "e2e" / "results" / run
    if not base.is_dir():
        raise HTTPException(404, "review not found")
    flagged = [x for x in d.get("items", []) if (x.get("note") or "").strip()]
    lines = [f"# Revisione {run}", "", f"Prove segnalate: {len(flagged)} su {len(d.get('items', []))}.", ""]
    for x in flagged:
        lines += [f"## {x.get('id')} — {x.get('title')}", "", x["note"].strip(), ""]
    (base / "review.md").write_text("\n".join(lines), encoding="utf-8")
    return {"ok": True, "path": str(base / "review.md"), "flagged": len(flagged)}


from ..osint.api import router as osint_router  # noqa: E402
app.include_router(osint_router)

# l'ordine conta: /llm va montato prima della GUI, che prende tutto il resto
_mount_llmswitch()

# la pagina del telefono (anche Argus Lite nel browser): /m/mobile.html
if (ROOT / "ui" / "dist-mobile").is_dir():
    app.mount("/m", StaticFiles(directory=ROOT / "ui" / "dist-mobile", html=True), name="mobile")


@app.get("/zoomapp")
def zoom_app():
    """Il pannello dentro Zoom (Zoom App): la vista compatta, con le intestazioni che Zoom richiede."""
    resp = RedirectResponse("/#/view/latest")
    resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Content-Security-Policy"] = "default-src 'self' 'unsafe-inline' data: blob: ws: wss:"
    resp.headers["Referrer-Policy"] = "same-origin"
    return resp

if UI_DIST.is_dir():
    app.mount("/", StaticFiles(directory=UI_DIST, html=True), name="ui")
else:
    @app.get("/")
    def no_ui():
        return HTMLResponse("<h1>Deception Radar</h1><p>The GUI is not built yet: run <code>npm run build</code> in <code>ui/</code>.</p>")
