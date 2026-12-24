"""Cancella i casi OSINT creati dai test del server MCP (name test-ocr o input _ocr_input.png)."""
import json
import shutil
from pathlib import Path

base = Path(__file__).resolve().parent.parent / "sessions" / "osint"
removed = []
for d in sorted(base.iterdir()):
    meta = d / "case.json"
    if not meta.is_file():
        continue
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
    except Exception:
        continue
    name = data.get("name", "")
    inputs = json.dumps(data.get("inputs", []))
    if name == "test-ocr" or "_ocr_input" in inputs:
        shutil.rmtree(d)
        removed.append(d.name)
print("rimossi:", removed if removed else "nessuno")
