"""La pagina HTML: una cartella autosufficiente che si apre con un doppio clic, anche sul telefono.

    exports/report_<data>/report.html   script, stile, caratteri e dati incorporati
    exports/report_<data>/original.mp4  il video (collegamento fisico se possibile, altrimenti copia)
"""
from __future__ import annotations

import html
import json
import os
import shutil
import time

from ..config import ROOT
from ..session import Session

DIST = ROOT / "ui" / "dist-report"


def export_html(s: Session, timeline: dict, job, params: dict) -> dict:
    js = DIST / "report.js"
    css = DIST / "report.css"
    if not js.is_file():
        raise RuntimeError("report page not built: run `npm run build` in ui/")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = s.path("exports") / (params.get("folder") or f"report_{stamp}")
    out.mkdir(parents=True, exist_ok=True)
    page_name = params.get("page_name") or "report.html"
    video_name = params.get("video_name") or "original.mp4"
    job.update(0.2, "copying the video")
    src = s.path("original.mp4")
    if src.is_file() and not (out / video_name).exists():
        try:
            os.link(src, out / video_name)
        except OSError:
            shutil.copyfile(src, out / video_name)
    job.update(0.6, "writing the page")
    # i dati dentro uno <script>: «</» non deve chiudere il tag
    data = json.dumps(timeline, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    title = html.escape(f"{timeline['meta'].get('name') or 'Session'} · Deception Radar report")
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#07131F">
<title>{title}</title>
<style>{css.read_text(encoding="utf-8") if css.is_file() else ""}</style>
</head>
<body>
<noscript>{html.escape(timeline['meta'].get('disclaimer') or '')}</noscript>
<div id="root"></div>
<script>window.RADAR_DATA = {data}; window.RADAR_VIDEO = {json.dumps(video_name)};</script>
<script>{js.read_text(encoding="utf-8")}</script>
</body>
</html>
"""
    (out / page_name).write_text(page, encoding="utf-8")
    job.update(1.0, "done")
    return {"file": f"{out.name}/{page_name}", "path": str(out / page_name)}
