"""Le uscite di un caso, le stesse del radar: pagina HTML, video affiancato, spezzoni; più il pacchetto dati."""
from __future__ import annotations

import html
import json
import shutil
import textwrap
import time
import zipfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ..export.report import DIST
from ..export.video import _Writer
from ..ingest.file import iter_video, probe
from . import TOOLS
from .cases import Case

INK, PANEL, TEXT, MUTED = (7, 19, 31), (11, 27, 43), (228, 240, 249), (134, 160, 182)
TONES = {"ok": (92, 214, 240), "warn": (255, 159, 67), "alert": (255, 77, 106), "info": (134, 160, 182)}
W, H, FPS = 1920, 1080, 25


def _font(size: int, bold: bool = False):
    for name in (("arialbd.ttf", "DejaVuSans-Bold.ttf") if bold else ("arial.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def export_html(case: Case, res: dict, job) -> dict:
    js, css = DIST / "report.js", DIST / "report.css"
    if not js.is_file():
        raise RuntimeError("report page not built: run `npm run build` in ui/")
    out = case.path("exports") / f"report_{time.strftime('%Y%m%d-%H%M%S')}"
    out.mkdir(parents=True, exist_ok=True)
    job.update(0.2, "copying the files")
    shutil.copytree(case.path("artifacts"), out / "artifacts", dirs_exist_ok=True)
    meta = case.meta
    data = {"result": res, "name": meta.get("name"), "tool": TOOLS[meta["tool"]][0], "created": meta.get("created")}
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#07131F">
<title>{html.escape(f"{meta.get('name')} · {TOOLS[meta['tool']][0]}")}</title>
<style>{css.read_text(encoding="utf-8") if css.is_file() else ""}</style>
</head>
<body>
<noscript>{html.escape(res.get('disclaimer') or '')}</noscript>
<div id="root"></div>
<script>window.RADAR_OSINT = {text};</script>
<script>{js.read_text(encoding="utf-8")}</script>
</body>
</html>
"""
    (out / "report.html").write_text(page, encoding="utf-8")
    return {"file": f"{out.name}/report.html", "path": str(out / "report.html")}


def _panel(res: dict, title: str, t: float, active: list[dict], width: int) -> np.ndarray:
    """La colonna di destra del video affiancato: stato, segnali, cosa si vede adesso."""
    im = Image.new("RGB", (width, H), PANEL)
    d = ImageDraw.Draw(im)
    y = 34
    d.text((32, y), title.upper(), font=_font(24, True), fill=MUTED)
    y += 46
    st = res["status"]
    d.text((32, y), st["label"], font=_font(46, True), fill=TONES.get(st["tone"], TEXT))
    y += 70
    for s in res["signals"][:8]:
        d.text((32, y), textwrap.shorten(f"{s['name']}: {s['value']}", 52), font=_font(23), fill=TEXT)
        y += 32
        d.rectangle((32, y, width - 32, y + 7), fill=(22, 48, 74))
        d.rectangle((32, y, 32 + int((width - 64) * s["level"]), y + 7), fill=TONES.get(s["tone"], TEXT))
        y += 22
    y += 14
    d.text((32, y), f"NOW  {int(t // 60)}:{t % 60:04.1f}", font=_font(22, True), fill=MUTED)
    y += 38
    for it in active[:4]:
        for line in textwrap.wrap(it["title"], 44)[:2]:
            d.text((32, y), line, font=_font(26, True), fill=TONES.get(it["tone"], TEXT))
            y += 33
        for line in textwrap.wrap(it.get("text") or "", 56)[:2]:
            d.text((32, y), line, font=_font(21), fill=MUTED)
            y += 27
        y += 8
    return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)


def _footer(text: str) -> np.ndarray:
    im = Image.new("RGB", (W, 60), INK)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 3), fill=TONES["warn"])
    d.text((24, 18), "NOT EVIDENCE   " + text, font=_font(22), fill=TEXT)
    return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)


def _frame(img: np.ndarray, overlays: list[dict], t: float) -> np.ndarray:
    """Il fotogramma con i riquadri validi in quell'istante, dentro un'area 1280×1020."""
    aw, ah = 1280, H - 60
    h, w = img.shape[:2]
    s = min(aw / w, ah / h)
    nw, nh = int(w * s) // 2 * 2, int(h * s) // 2 * 2
    pic = cv2.resize(img, (nw, nh))
    for o in overlays:
        if o["t"] <= t < o["t1"]:
            x0, y0, x1, y1 = (int(v * m) for v, m in zip(o["box"], (nw, nh, nw, nh)))
            r, g, b = TONES.get(o["tone"], TEXT)
            cv2.rectangle(pic, (x0, y0), (x1, y1), (b, g, r), 2, cv2.LINE_AA)
            cv2.putText(pic, o["label"].encode("ascii", "replace").decode(), (x0, max(18, y0 - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (b, g, r), 2, cv2.LINE_AA)
    area = np.full((ah, aw, 3), INK[::-1], np.uint8)
    y, x = (ah - nh) // 2, (aw - nw) // 2
    area[y:y + nh, x:x + nw] = pic
    return area


def export_video(case: Case, res: dict, job, clips: bool) -> dict:
    videos = [m for m in res["media"] if m["kind"] == "video"]
    if not videos:
        raise RuntimeError("this case has no video")
    out_dir = case.path("exports")
    out_dir.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    foot = _footer(res.get("disclaimer") or "")
    title = TOOLS[case.meta["tool"]][0]
    parts: list[Path] = []
    made = []
    for k, m in enumerate(videos):
        src = case.path(m["file"])
        dur = probe(src).get("duration") or 0
        items = [i for i in res["items"] if i.get("media") == m["id"] and "t" in i]
        if clips:
            spans: list[list[float]] = []
            for i in sorted(items, key=lambda i: i["t"]):
                a, b = max(0.0, i["t"] - 2), min(dur, max(i.get("t1", i["t"]), i["t"] + 1) + 1)
                if spans and a <= spans[-1][1] + 0.5:
                    spans[-1][1] = max(spans[-1][1], b)
                else:
                    spans.append([a, b])
        else:
            spans = [[0.0, dur + 1]]
        if not spans:
            continue
        name = f"{'clips' if clips else 'side-by-side'}_{stamp}_{k}.mp4"
        dest = out_dir / f".{name}"  # nome provvisorio: compare tra le uscite solo quando è completo
        # il video intero tiene il suo audio; gli spezzoni, montati da tratti diversi, no
        audio = None if clips or not probe(src).get("audio") else src
        writer = _Writer(dest, W, H, FPS, audio)
        n = 0
        cur = 0
        panel, key = None, None
        source = iter_video(src, max_side=1280)
        t_src, rgb = next(source)
        nxt = next(source, None)
        total = sum(max(0.0, min(b, dur) - a) for a, b in spans) or 1
        while cur < len(spans):
            a, b = spans[cur]
            t = a + n / FPS
            if t >= min(b, dur):
                cur, n = cur + 1, 0
                continue
            while nxt is not None and nxt[0] <= t:
                t_src, rgb = nxt
                nxt = next(source, None)
            active = [i for i in items if i["t"] <= t <= max(i.get("t1", i["t"]), i["t"] + 1)]
            akey = (tuple(i["id"] for i in active), int(t * 2))
            if akey != key:
                panel, key = _panel(res, title, t, active, W - 1280), akey
            left = _frame(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), res["overlays"].get(m["id"], []), t)
            writer.write(np.vstack([np.hstack([left, panel[:H - 60]]), foot]))
            n += 1
            if n % 50 == 0:
                if job.cancel.is_set():
                    break
                job.update((k + min(1.0, (sum(x[1] - x[0] for x in spans[:cur]) + n / FPS) / total)) / len(videos),
                           f"rendering {m['name']}")
        writer.close()
        dest.replace(out_dir / name)
        made.append(name)
    if not made:
        raise RuntimeError("nothing to cut: no finding with a time")
    return {"file": made[0], "files": made, "path": str(out_dir / made[0])}


def export_data(case: Case, res: dict, job) -> dict:
    out = case.path("exports")
    out.mkdir(exist_ok=True)
    name = f"data_{time.strftime('%Y%m%d-%H%M%S')}.zip"
    with zipfile.ZipFile(out / f".{name}", "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("result.json", json.dumps(res, indent=2, ensure_ascii=False))
        for p in case.path("artifacts").iterdir():
            if p.suffix.lower() in (".jpg", ".png"):
                z.write(p, f"artifacts/{p.name}")
    (out / f".{name}").replace(out / name)
    return {"file": name, "path": str(out / name)}


def run_export(case: Case, kind: str, job) -> dict:
    res = case.read("result.json")
    if not res:
        raise RuntimeError("run the analysis first")
    if kind == "html":
        return export_html(case, res, job)
    if kind == "data":
        return export_data(case, res, job)
    return export_video(case, res, job, clips=kind == "clips")


def listing(case: Case) -> list[dict]:
    d = case.path("exports")
    out = []
    for p in sorted(d.iterdir()) if d.is_dir() else []:
        if p.is_file() and p.suffix in (".mp4", ".zip") and not p.name.startswith("."):
            out.append({"name": p.name, "size": p.stat().st_size})
        elif p.is_dir() and (p / "report.html").is_file():
            out.append({"name": p.name + "/report.html",
                        "size": sum(f.stat().st_size for f in p.rglob("*") if f.is_file())})
    return out
