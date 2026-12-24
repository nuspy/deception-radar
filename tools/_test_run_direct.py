import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cv2
import numpy as np

img = np.full((400, 900, 3), 245, np.uint8)
cv2.putText(img, "MEETING FRIDAY 14:30", (40, 120), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (20, 20, 20), 3)
cv2.rectangle(img, (60, 300), (420, 380), (30, 30, 30), 3)
cv2.putText(img, "AB 123 CD", (80, 360), cv2.FONT_HERSHEY_SIMPLEX, 1.3, (240, 240, 240), 3)
tmp = ROOT / "tools" / "_ocr_input.png"
cv2.imwrite(str(tmp), img)

from radar.mcp_server import _run_case_sync, _import_tool, TOOLS
from radar.osint import cases

c = cases.create("ocr", "test-ocr", [{"path": str(tmp), "name": "_ocr_input.png"}], {})
module = _import_tool(TOOLS["ocr"][1])
out = _run_case_sync(c, module)
print("status:", out.get("status"))
print("error:", out.get("error"))
res = out.get("result") or {}
print("result keys:", sorted(res.keys()) if isinstance(res, dict) else res)
if isinstance(res, dict):
    for t in res.get("texts", [])[:5]:
        print("text:", t)
    for s in res.get("signals", [])[:5]:
        print("signal:", s)
