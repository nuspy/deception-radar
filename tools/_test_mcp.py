import json
import subprocess
import sys
from pathlib import Path

ROOT = str(Path(__file__).resolve().parent.parent)
PY = sys.executable

CODE = f"""
import sys
sys.path.insert(0, r'{ROOT}')
from radar.mcp_server import main
main()
"""

msgs = [
    {"jsonrpc": "2.0", "id": 1, "method": "initialize",
     "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"}}},
    {"jsonrpc": "2.0", "method": "notifications/initialized"},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
     "params": {"name": "radar_list_tools", "arguments": {}}},
]
payload = "".join(json.dumps(m) + "\n" for m in msgs)

proc = subprocess.run([PY, "-c", CODE], input=payload, capture_output=True, text=True, timeout=90)
print("RC:", proc.returncode)
lines = [l for l in proc.stdout.splitlines() if l.strip()]
for l in lines:
    d = json.loads(l)
    if d.get("id") == 2:
        print("TOOLS:", [t["name"] for t in d["result"]["tools"]])
    elif d.get("id") == 3:
        content = d["result"]["content"]
        print("CALL list_tools:", content[0]["text"][:400] if content else content)
    elif d.get("id") == 1:
        print("INIT ok, protocol:", d["result"].get("protocolVersion"))
if proc.stderr.strip():
    print("STDERR:", proc.stderr[:1500])
