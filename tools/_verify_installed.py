"""Verifica: il record mcp:deception-radar in installed.json è valido per InstalledStore."""
import importlib.util
import json
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "taadamoo_installed", r"E:\Projects\basalt\tadamoo\discovery\installed.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

store = mod.InstalledStore(Path(r"C:\Users\atain\AppData\Roaming\TaDaMoo\capabilities"))
items = store.load()
rec = items.get("mcp:deception-radar")
if rec is None:
    print("FAIL: record non trovato")
    print("items:", sorted(items))
    sys.exit(1)
print("record trovato")
print("  name:", rec.get("name"))
print("  kind:", rec.get("kind"))
print("  route:", rec.get("route"))
print("  command:", rec.get("command"))
print("  source:", rec.get("source"))

# e i metodi del store
try:
    got = store.get("mcp:deception-radar")
    print("store.get ->", "OK" if got else "None")
except Exception as e:
    print("store.get FALLITO:", e)
try:
    mcps = store.list_by_kind("mcp") if hasattr(store, "list_by_kind") else None
    if mcps is not None:
        print("mcp records:", [r.get("name") for r in mcps])
except Exception as e:
    print("list_by_kind FALLITO:", e)
print("OK")
