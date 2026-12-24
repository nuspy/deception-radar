import json
import subprocess

PY = r"E:\Projects\deception-radar\.venv\Scripts\python.exe"
SCRIPT = r"E:\Projects\deception-radar\radar\mcp_server.py"

msgs = [
    {"jsonrpc": "2.0", "id": 1, "method": "initialize",
     "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                "clientInfo": {"name": "test", "version": "0"}}},
    {"jsonrpc": "2.0", "method": "notifications/initialized"},
    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
]
payload = "".join(json.dumps(m) + "\n" for m in msgs)

proc = subprocess.run([PY, SCRIPT], input=payload, capture_output=True, text=True,
                      timeout=45, cwd="C:/")
out_path = r"C:\Users\atain\AppData\Local\Temp\_rec_out.txt"
with open(out_path, "w", encoding="utf-8") as f:
    f.write("RC=%d\n" % proc.returncode)
    f.write("STDOUT:\n")
    f.write(proc.stdout)
    f.write("STDERR:\n")
    f.write(proc.stderr)
print("written:", out_path)
