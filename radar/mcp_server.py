"""Server MCP di Deception Radar: motore e kit OSINT come tool per TaDaMoo.

Trasporto stdio. Ogni tool del kit OSINT (`radar/osint/`) è esposto come tool MCP;
l'esecuzione ricrea il flusso della GUI: caso in `sessions/osint/<id>/`, file dentro,
`run(case, job)` in un thread, `result.json` alla fine.

Avvio:
    .venv\\Scripts\\python.exe -m radar.mcp_server

Tool:
- radar_list_tools: i tool OSINT disponibili
- radar_run_tool: esegue un tool su un file e ne ritorna il risultato
- radar_case_result: il risultato di un caso già fatto
- radar_list_cases: i casi OSINT presenti
"""
from __future__ import annotations

import asyncio
import importlib
import json
import sys
import time
from pathlib import Path

_project_root = Path(__file__).resolve().parent.parent
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from radar import jobs  # noqa: E402
from radar.config import DATA_DIR, ensure_dirs  # noqa: E402
from radar.osint import TOOLS, cases  # noqa: E402

server = MCPServer(
    name="deception-radar",
    title="Deception Radar",
    description="Video e voce analizzati insieme: volto, espressività, prosodia; più il kit OSINT "
                "(OCR, metadati, geolocalizzazione, scrittura a mano, dita su tastiera, andatura, corpo).",
    instructions="Usa radar_list_tools per vedere i tool OSINT, radar_run_tool per eseguirne uno su "
                 "un file del PC. Il risultato è un dict con status, signals, media, scenes, items, texts.",
)


def _import_tool(mod_name: str):
    return importlib.import_module(f"radar.osint.{mod_name}")


def _run_case_sync(c: cases.Case, module) -> dict:
    """Esegue il tool come fa la GUI: stato running, run, result.json, stato done."""
    c.set(status="running", error=None)

    def fn(job):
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

    job = jobs.start(f"osint-{c.meta['tool']}", None, {"case": c.id}, fn)
    deadline = time.monotonic() + 600  # mai oltre 10 minuti: un tool bloccato non tiene la chiamata
    while job.finished is None and not job.cancel.is_set() and time.monotonic() < deadline:
        time.sleep(0.2)
    if job.finished is None and not job.cancel.is_set():
        job.cancel.set()
        return {"case": c.id, "status": "error", "error": "timeout: il tool ha superato 10 minuti"}
    meta = c.meta
    if meta.get("status") == "error":
        return {"case": c.id, "status": "error", "error": meta.get("error")}
    return {"case": c.id, "status": meta.get("status"),
            "result": c.read("result.json", {}),
            "artifacts": [str(p) for p in c.path("artifacts").glob("*")]
            if c.path("artifacts").is_dir() else []}


async def radar_list_tools() -> dict:
    out = [{"id": tid, "name": name, "module": mod} for tid, (name, mod) in TOOLS.items()]
    return {"tools": out, "count": len(out)}


async def radar_run_tool(tool_id: str, path: str, options: dict | None = None,
                         name: str | None = None) -> dict:
    if tool_id not in TOOLS:
        return {"error": f"tool sconosciuto: {tool_id}", "known": sorted(TOOLS)}
    p = Path(path)
    if not p.is_file():
        return {"error": f"file non trovato: {path}"}
    c = cases.create(tool_id, (name or p.stem)[:120], [{"path": str(p), "name": p.stem}],
                     options or {})
    module = _import_tool(TOOLS[tool_id][1])
    return await asyncio.to_thread(_run_case_sync, c, module)


async def radar_list_cases(tool: str | None = None) -> dict:
    return {"cases": cases.listing(tool)}


async def radar_case_result(case_id: str) -> dict:
    c = cases.Case(case_id)
    if not c.exists():
        return {"error": f"caso non trovato: {case_id}"}
    return {"case": case_id,
            "meta": {k: v for k, v in c.meta.items() if k != "options"},
            "result": c.read("result.json", {})}


server.add_tool(radar_list_tools, name="radar_list_tools",
                title="Tool OSINT disponibili",
                description="Elenca i tool del kit OSINT: id, nome e modulo",
                annotations=ToolAnnotations(readOnlyHint=True))

server.add_tool(radar_run_tool, name="radar_run_tool",
                title="Esegui un tool OSINT",
                description="Esegue un tool OSINT (vedi radar_list_tools) su un file del PC: path del file, "
                            "opzioni facoltative. Ritorna il risultato completo.",
                annotations=ToolAnnotations(destructiveHint=False, openWorldHint=False))

server.add_tool(radar_list_cases, name="radar_list_cases",
                title="Casi OSINT",
                description="Elenca i casi OSINT già fatti (id, tool, stato, sintesi). Con tool: filtra per tool.",
                annotations=ToolAnnotations(readOnlyHint=True))

server.add_tool(radar_case_result, name="radar_case_result",
                title="Risultato di un caso OSINT",
                description="Ritorna il risultato di un caso OSINT già fatto: id come da radar_run_tool o radar_list_cases",
                annotations=ToolAnnotations(readOnlyHint=True))


def main() -> None:
    ensure_dirs()
    asyncio.run(server.run_stdio_async())


if __name__ == "__main__":
    main()
