"""API del kit OSINT, sotto `/api/osint`."""
from __future__ import annotations

import importlib
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

from .. import jobs
from ..session import Session
from . import TOOLS, cases, export

router = APIRouter(prefix="/api/osint")


def _case(cid: str) -> cases.Case:
    try:
        c = cases.Case(cid)
    except KeyError:
        raise HTTPException(404, "case not found")
    if not c.exists():
        raise HTTPException(404, "case not found")
    return c


def _busy(cid: str) -> dict | None:
    return next((j.json() for j in jobs.all_jobs() if j.params.get("case") == cid and j.state in ("queued", "running")), None)


def _start(c: cases.Case) -> str:
    if _busy(c.id):
        raise HTTPException(409, "this case is already running")
    module = importlib.import_module(f".{TOOLS[c.meta['tool']][1]}", __package__)

    def fn(job):
        c.set(status="running", error=None)
        try:
            res = module.run(c, job)
        except Exception as e:
            c.set(status="error", error=str(e))
            raise
        if job.cancel.is_set():
            c.set(status="canceled")
            return {}
        c.write("result.json", res)
        c.set(status="done")
        return {"case": c.id}

    return jobs.start(f"osint-{c.meta['tool']}", None, {"case": c.id}, fn).id


KEYS = ("google_streetview", "mapillary", "google_vision")


@router.get("/keys")
def keys():
    """Quali chiavi dei servizi di immagini ci sono (mai il valore)."""
    from ..llm import routing
    return {k: bool(routing.secret(k)) for k in KEYS}


@router.put("/keys")
async def set_key(request: Request):
    from ..llm import routing
    d = await request.json()
    if d.get("name") not in KEYS:
        raise HTTPException(400, "unknown key")
    routing.set_secret(d["name"], str(d.get("value") or "").strip())
    return keys()


@router.get("/cases")
def list_cases(tool: str | None = None):
    return cases.listing(tool)


@router.post("/cases")
async def create_case(request: Request):
    d = await request.json()
    tool = d.get("tool")
    if tool not in TOOLS:
        raise HTTPException(400, "unknown tool")
    inputs = d.get("inputs") or []
    if not inputs:
        raise HTTPException(400, "add at least one file")
    for i in inputs:
        if i.get("session"):
            if not Session(i["session"]).exists():
                raise HTTPException(400, "session not found")
        elif not Path(i.get("path") or "").is_file():
            raise HTTPException(400, "file not found")
    c = cases.create(tool, (d.get("name") or "").strip()[:120], inputs, d.get("options") or {})
    return {"id": c.id, "job": _start(c)}


@router.get("/cases/{cid}")
def get_case(cid: str):
    c = _case(cid)
    busy = _busy(cid)
    meta = c.meta
    if meta.get("status") in ("running", "new") and not busy:
        meta = c.set(status="error", error="interrupted: run it again")
    return {**meta, "job": busy, "result": c.read("result.json"), "exports": export.listing(c)}


@router.delete("/cases/{cid}")
def delete_case(cid: str):
    _case(cid)
    if _busy(cid):
        raise HTTPException(409, "this case is running")
    cases.delete(cid)
    return {"ok": True}


@router.post("/cases/{cid}/run")
async def run_case(cid: str, request: Request):
    d = await request.json()
    c = _case(cid)
    c.set(options={**(c.meta.get("options") or {}), **(d.get("options") or {})})
    return {"job": _start(c)}


@router.post("/cases/{cid}/inputs")
async def add_input(cid: str, request: Request):
    """Un file in più in un caso già fatto (es. una schermata di street view da confrontare); poi si rilancia."""
    d = await request.json()
    c = _case(cid)
    p = Path(d.get("path") or "")
    if not p.is_file():
        raise HTTPException(400, "file not found")
    if _busy(cid):
        raise HTTPException(409, "this case is running")
    cases.add(c, p, d.get("name") or p.stem, d.get("role"))
    return {"job": _start(c)}


@router.post("/cases/{cid}/order")
async def reorder(cid: str, request: Request):
    """Distruggidocumenti: l'ordine corretto a mano."""
    d = await request.json()
    c = _case(cid)
    if c.meta.get("tool") != "shred" or _busy(cid):
        raise HTTPException(409, "not available now")
    from .shred import reorder as redo
    try:
        res = await run_in_threadpool(redo, c, d.get("layout") or [], d.get("locks"), bool(d.get("solve")))
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(400, str(e))
    c.write("result.json", res)
    return res


@router.post("/cases/{cid}/exports")
async def make_export(cid: str, request: Request):
    d = await request.json()
    kind = d.get("kind")
    if kind not in ("html", "video", "clips", "data"):
        raise HTTPException(400, "unknown export")
    c = _case(cid)
    job = jobs.start(f"osint-export-{kind}", None, {"case": cid, "kind": kind}, lambda j: export.run_export(c, kind, j))
    return {"job": job.id}


@router.get("/cases/{cid}/files/{name:path}")
def case_file(cid: str, name: str):
    c = _case(cid)
    p = (c.dir / name).resolve()
    if not p.is_relative_to(c.dir.resolve()) or not p.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(p)


@router.get("/cases/{cid}/exports/{name:path}")
def export_file(cid: str, name: str):
    return case_file(cid, "exports/" + name)
