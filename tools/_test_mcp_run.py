import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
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
    {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
     "params": {"name": "radar_run_tool",
                "arguments": {"tool_id": "ocr", "path": str(ROOT / "tools" / "_ocr_input.png")}}},
]


async def main() -> None:
    proc = await asyncio.create_subprocess_exec(
        PY, "-c", CODE,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    for m in msgs:
        proc.stdin.write((json.dumps(m) + "\n").encode())
    await proc.stdin.drain()
    # initialize
    out = await asyncio.wait_for(proc.stdout.readline(), 30)
    d = json.loads(out)
    print("INIT ok:", d["result"].get("protocolVersion"))
    # tools/call: il tool OCR puo richiedere数十 secondi
    out2 = await asyncio.wait_for(proc.stdout.readline(), 180)
    d2 = json.loads(out2)
    if "error" in d2:
        print("ERROR:", d2["error"])
    else:
        content = d2["result"]["content"]
        txt = content[0]["text"] if content else ""
        print("RUN:", txt[:800])
    proc.terminate()


asyncio.run(main())
