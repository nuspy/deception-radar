"""Registra Deception Radar come server MCP in TaDaMoo.

Scrive il record nel formato esatto dei server locali (vedi il record `mcp:rea` in installed.json):
command = [python del venv, script del server], kind = "mcp", route = "local", source = "local".

Uso:
    .venv\\Scripts\\python.exe tools\\register_mcp.py
"""
from __future__ import annotations

import datetime as dt
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CAPS = Path(sys.argv[1]) if len(sys.argv) > 1 else (
    Path.home() / "AppData" / "Roaming" / "TaDaMoo" / "capabilities")
INSTALLED = CAPS / "installed.json"
CID = "mcp:deception-radar"

PY = str(ROOT / ".venv" / "Scripts" / "python.exe")
SCRIPT = str(ROOT / "radar" / "mcp_server.py")

RECORD = {
    "command": [PY, SCRIPT],
    "description": ("Deception Radar: video e voce analizzati insieme (volto, espressività, prosodia) "
                    "più il kit OSINT: OCR, metadati, geolocalizzazione, scrittura a mano, dita su "
                    "tastiera, andatura, corpo, microespressioni, stress vocale, forense di schermo, "
                    "layout documento, geo-verifica immagine."),
    "env": [],
    "id": CID,
    "installed_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    "kind": "mcp",
    "name": "deception-radar",
    "route": "local",
    "source": "local",
    "version": "1.0.0",
}


def main() -> None:
    if not INSTALLED.is_file():
        print(f"installed.json non esiste ancora: {INSTALLED}")
        print("creo la cartella e il file con il solo record.")
        CAPS.mkdir(parents=True, exist_ok=True)
        data: dict = {"items": {}}
    else:
        # backup prima di toccare il file
        shutil.copy2(INSTALLED, INSTALLED.with_suffix(".json.bak"))
        data = json.loads(INSTALLED.read_text(encoding="utf-8"))
    items = data.setdefault("items", {})
    old = items.get(CID)
    if old and old.get("command") != RECORD["command"]:
        print("record già presente con command diverso: sovrascrivo")
    items[CID] = RECORD
    INSTALLED.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"registrato: {CID}")
    print(f"file: {INSTALLED}")
    print(f"backup: {INSTALLED.with_suffix('.json.bak')}")


if __name__ == "__main__":
    main()
