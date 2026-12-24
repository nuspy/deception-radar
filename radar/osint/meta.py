"""Metadati di foto e video: cosa dichiara il file (apparecchio, ora, luogo, programma) e dove le
dichiarazioni non tornano. I metadati si cambiano con poco: sono indizi, non prove."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import cv2
import numpy as np

from . import common as cm
from .cases import kind_of

EDITORS = ("photoshop", "gimp", "lightroom", "snapseed", "picsart", "canva", "affinity", "pixelmator",
           "premiere", "after effects", "davinci", "capcut", "final cut", "inshot", "kinemaster", "lavf", "ffmpeg", "handbrake")
GENERATORS = ("stable diffusion", "midjourney", "dall-e", "dall·e", "firefly", "comfyui", "automatic1111",
              "novelai", "sora", "runway", "pika", "veo", "kling", "trainedalgorithmicmedia", "imagen")


def _deg(v) -> float:
    return float(v[0]) + float(v[1]) / 60 + float(v[2]) / 3600


def image_meta(p: Path) -> dict:
    from PIL import ExifTags, Image
    raw = p.read_bytes()
    out: dict = {"fields": {}, "gps": None, "thumbnail": None, "marks": []}
    with Image.open(p) as im:
        out["fields"]["Format"] = f"{im.format} {im.width}×{im.height}"
        ex = im.getexif()
        for items in (ex.items(), ex.get_ifd(0x8769).items()):
            for tag, val in items:
                name = ExifTags.TAGS.get(tag, str(tag))
                if name in ("MakerNote", "UserComment", "PrintImageMatching", "ExifOffset", "GPSInfo"):
                    continue
                text = val.decode("utf-8", "replace") if isinstance(val, bytes) else str(val)
                out["fields"][name] = text.strip("\x00 ")[:200]
        gps = {ExifTags.GPSTAGS.get(k, k): v for k, v in ex.get_ifd(0x8825).items()}
        if "GPSLatitude" in gps and "GPSLongitude" in gps:
            lat = _deg(gps["GPSLatitude"]) * (-1 if gps.get("GPSLatitudeRef") == "S" else 1)
            lon = _deg(gps["GPSLongitude"]) * (-1 if gps.get("GPSLongitudeRef") == "W" else 1)
            out["gps"] = [round(lat, 6), round(lon, 6)]
            for k in ("GPSDateStamp", "GPSTimeStamp", "GPSAltitude", "GPSImgDirection"):
                if k in gps:
                    out["fields"][k] = str(gps[k])
        for k, v in (im.info or {}).items():
            if isinstance(v, str) and k != "icc_profile":
                out["fields"][f"Text: {k}"] = v[:600]
        if im.format == "JPEG" and getattr(im, "quantization", None):
            t = im.quantization.get(0)
            if t:
                # stima grossolana dalla tabella di quantizzazione di riferimento (media 57.6 a qualità 50)
                s = sum(t) / len(t) / 57.6 * 100
                q = (200 - s) / 2 if s <= 100 else 5000 / s
                out["fields"]["JPEG quality (estimate)"] = f"{max(1, min(100, round(q)))}"
    try:
        import piexif
        th = piexif.load(raw).get("thumbnail")
        if th:
            out["thumbnail"] = th
    except Exception:  # noqa: BLE001 - non tutti i formati hanno il blocco EXIF di piexif
        pass
    xmp = re.search(rb"<x:xmpmeta.*?</x:xmpmeta>", raw, re.S)
    if xmp:
        text = xmp.group(0).decode("utf-8", "replace")
        out["fields"]["XMP"] = re.sub(r"\s+", " ", re.sub(r"<[^>]*?(\w+)=\"", r" \1=", text))[:800]
        if "xmpMM:History" in text or "stEvt:" in text:
            out["marks"].append("XMP editing history")
    if b"c2pa" in raw and b"jumb" in raw:
        out["marks"].append("C2PA content credentials present")
    return out


def video_meta(p: Path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(p)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    d = json.loads(r.stdout or "{}")
    fmt = d.get("format", {})
    out: dict = {"fields": {"Container": fmt.get("format_long_name", "?"),
                            "Duration": f"{float(fmt.get('duration') or 0):.1f} s",
                            "Bit rate": f"{int(fmt.get('bit_rate') or 0) // 1000} kb/s"},
                 "gps": None, "marks": [], "thumbnail": None, "times": []}
    for k, v in (fmt.get("tags") or {}).items():
        out["fields"][k] = str(v)[:200]
    for s in d.get("streams", []):
        t = s.get("codec_type", "stream")
        desc = f"{s.get('codec_name')} {s.get('profile') or ''}".strip()
        if t == "video":
            desc += f", {s.get('width')}×{s.get('height')}, {s.get('avg_frame_rate')} fps"
            if s.get("r_frame_rate") != s.get("avg_frame_rate"):
                out["marks"].append("variable frame rate")
        out["fields"][f"Stream {t}"] = desc
        for k, v in (s.get("tags") or {}).items():
            if k.lower() in ("creation_time", "encoder", "handler_name", "vendor_id"):
                out["fields"][f"{t}: {k}"] = str(v)[:200]
    for k, v in out["fields"].items():
        if "creation_time" in k.lower():
            out["times"].append(v)
        m = re.match(r"^([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)", v) if "location" in k.lower() else None
        if m:
            out["gps"] = [float(m.group(1)), float(m.group(2))]
    with p.open("rb") as f:
        head = f.read(4_000_000)
    if b"c2pa" in head and b"jumb" in head:
        out["marks"].append("C2PA content credentials present")
    return out


def checks(m: dict) -> list[dict]:
    f = m["fields"]
    blob = " ".join(f"{k} {v}" for k, v in f.items()).lower()
    sig = []
    gen = [g for g in GENERATORS if re.search(rf"\b{re.escape(g)}\b", blob)]
    if f.get("Text: parameters") or f.get("Text: prompt"):
        gen.append("generation prompt stored in the file")
    sig.append(cm.signal("Generator traces", ", ".join(gen) or "none declared", 1.0 if gen else 0,
                         "alert" if gen else "info"))
    ed = [e for e in EDITORS if e in blob]
    sig.append(cm.signal("Editing / re-encoding", ", ".join(ed) or "none declared", 0.6 if ed else 0,
                         "warn" if ed else "info",
                         "ffmpeg/Lavf means the file was re-encoded, typically by a platform or an editor" if ed else ""))
    taken, changed = f.get("DateTimeOriginal"), f.get("DateTime")
    if taken and changed and taken != changed:
        sig.append(cm.signal("Capture vs modification time", f"{taken} → {changed}", 0.6, "warn"))
    else:
        t = taken or changed or (m.get("times") or [None])[0]
        sig.append(cm.signal("Declared capture time", t or "not declared", 0, "info"))
    cam = " ".join(x for x in (f.get("Make"), f.get("Model")) if x) or f.get("com.apple.quicktime.model") \
        or f.get("com.android.model")
    sig.append(cm.signal("Declared device", cam or "not declared", 0, "info",
                         "" if cam else "platforms and messaging apps usually strip it: absence proves nothing"))
    sig.append(cm.signal("Declared location", f"{m['gps'][0]}, {m['gps'][1]}" if m["gps"] else "not declared",
                         0.5 if m["gps"] else 0, "ok" if m["gps"] else "info"))
    for mark in m["marks"]:
        sig.append(cm.signal("Mark", mark, 0.5, "warn" if "history" in mark else "info"))
    return sig


def run(case, job) -> dict:
    files = case.inputs("image", "video", "audio")
    if not files:
        raise RuntimeError("add a photo, a video or an audio file")
    signals, media, images, links, points, tables = [], [], [], [], [], []
    for k, (name, p) in enumerate(files):
        job.update(k / len(files), f"reading {name}")
        m = image_meta(p) if kind_of(p) == "image" else video_meta(p)
        media.append(case.media(f"m{k}", name, p))
        sig = checks(m)
        signals += [{**s, "name": f"{name} · {s['name']}" if len(files) > 1 else s["name"]} for s in sig]
        tables.append({"name": f"Everything declared by {name}", "head": ["Field", "Value"],
                       "rows": [[kk, vv] for kk, vv in m["fields"].items()]})
        if m["gps"]:
            lat, lon = m["gps"]
            points.append((lat, lon, name))
            links.append({"label": f"{name}: declared location on OpenStreetMap",
                          "url": f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=16/{lat}/{lon}"})
        if m.get("thumbnail"):
            th = cv2.imdecode(np.frombuffer(m["thumbnail"], np.uint8), cv2.IMREAD_COLOR)
            if th is not None:
                images.append({"file": cm.save(case, f"thumb{k}.jpg", th),
                               "caption": f"{name}: thumbnail stored inside the file (compare with the picture: "
                                          "an older thumbnail can show what was cut or changed)"})
    alerts = sum(s["tone"] == "alert" for s in signals)
    warns = sum(s["tone"] == "warn" for s in signals)
    label, tone = ("GENERATOR TRACES", "alert") if alerts else \
        (("LOOK CLOSER", "warn") if warns else ("NOTHING ODD DECLARED", "ok"))
    res = cm.result("meta", label, tone, f"{len(files)} file(s), {alerts + warns} point(s) to look at.",
                    signals=signals, media=media, images=images, links=links, tables=tables)
    if points:
        g = cm.globe("Declared locations", "Drag to turn the globe. The point is what the file declares.",
                     center=(points[0][0], points[0][1]))
        for lat, lon, name in points:
            g["points"].append({"p": cm.sphere(lat, lon, 1.01), "color": "#FF9F43", "size": 7, "label": name})
        res["scenes"].append(g)
    return res
