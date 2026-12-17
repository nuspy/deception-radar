"""Video esportati.

- affiancato: tutto il video originale con a fianco l'analisi (rete, onda, scheda, segnali,
  spiegazioni) e l'avviso in fondo; in coda, se c'è stato il riscontro, il cartello delle fonti;
- spezzoni: per ogni frase segnalata un cartello, poi il tratto originale con qualche secondo
  prima e dopo e l'analisi affiancata; in coda il cartello delle fonti.

Fotogrammi grezzi a ffmpeg (NVENC se c'è), l'audio preso dal file originale.
"""
from __future__ import annotations

import asyncio
import shutil
import subprocess
import time
from pathlib import Path

import av
import cv2
import numpy as np

from ..session import Session
from .renderer import RendererPool

BATCH = 24
# come in ui/src/core/derive.ts: le altre notizie sono un rimando, non un verdetto
EXT_TEXT = {"contradicted": "Other reports disagree", "confirmed": "Other reports agree",
            "only aligned sources": "Reported only by aligned sources", "mixed": "Other reports partly agree",
            "no public record": "No other reports found", "appears invented": "Not found in other reports"}


def _ffmpeg() -> str:
    return shutil.which("ffmpeg") or "ffmpeg"


def _encoder_args() -> list[str]:
    try:
        out = subprocess.run([_ffmpeg(), "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    except OSError:
        out = ""
    if "h264_nvenc" in out:
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "23", "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p"]


class _Writer:
    """ffmpeg che riceve fotogrammi BGR dallo standard input e prende l'audio da un file."""

    def __init__(self, out: Path, w: int, h: int, fps: float, audio: Path | None = None,
                 a_start: float = 0.0, a_dur: float | None = None, silent: bool = False) -> None:
        cmd = [_ffmpeg(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
               "-s", f"{w}x{h}", "-r", f"{fps:.6f}", "-i", "-"]
        if audio is not None:
            cmd += ["-ss", f"{a_start:.3f}"] + (["-t", f"{a_dur:.3f}"] if a_dur else []) + ["-i", str(audio)]
            cmd += ["-map", "0:v", "-map", "1:a?"]
        elif silent:
            cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a", "-shortest"]
        cmd += _encoder_args() + ["-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
                                  "-movflags", "+faststart", str(out)]
        if audio is not None:
            cmd.insert(-1, "-shortest")
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        self.n = 0

    def write(self, img: np.ndarray) -> None:
        self.p.stdin.write(np.ascontiguousarray(img).tobytes())
        self.n += 1

    def close(self) -> None:
        self.p.stdin.close()
        if self.p.wait() != 0:
            raise RuntimeError("ffmpeg non ha chiuso il video")


def _source_frames(path: Path, fps: float, a: float, b: float, box: tuple[int, int]):
    """Fotogrammi BGR del video originale campionati a `fps` tra a e b (il più vicino a ogni istante)."""
    with av.open(str(path)) as c:
        if not c.streams.video:
            t = a
            while t < b:
                yield t, None
                t += 1 / fps
            return
        s = c.streams.video[0]
        s.thread_type = "AUTO"
        base = c.start_time / av.time_base if c.start_time else 0.0
        if a > 1.0:
            c.seek(int(max(0.0, a - 1.0) / s.time_base) if s.time_base else 0, stream=s, backward=True)
        bw, bh = box
        nxt = a
        last = None
        for fr in c.decode(s):
            if fr.time is None:
                continue
            ft = fr.time - base
            if ft < a - 1 / fps:
                continue
            img = None
            while nxt <= ft + 0.5 / fps and nxt < b:
                if img is None:
                    w, h = fr.width, fr.height
                    sc = min(bw / w, bh / h, 1.0)
                    img = fr.to_ndarray(format="bgr24", width=int(w * sc) // 2 * 2, height=int(h * sc) // 2 * 2)
                    last = img
                yield nxt, img
                nxt += 1 / fps
            if nxt >= b:
                break
        while nxt < b:
            yield nxt, last
            nxt += 1 / fps


async def _render_range(pool: RendererPool, writer: _Writer, src: Path, fps: float, a: float, b: float,
                        box: tuple[int, int], progress, cancel) -> None:
    batch: list = []
    total = max(1e-6, b - a)
    for t, img in _source_frames(src, fps, a, b, box):
        if cancel is not None and cancel.is_set():
            return
        batch.append((t, img))
        if len(batch) >= BATCH:
            for f in await pool.frames(batch):
                writer.write(f)
            progress((t - a) / total)
            batch = []
    if batch:
        for f in await pool.frames(batch):
            writer.write(f)
    progress(1.0)


def _sources_lines(claims: list[dict]) -> list[str]:
    lines = []
    for c in claims:
        x = c.get("external_check") or {}
        if not x or x.get("outcome") == "error":
            continue
        m, s = divmod(int(c["start"]), 60)
        lines.append(f"{m}:{s:02d}  {EXT_TEXT.get(x.get('outcome', ''), x.get('outcome', ''))}  “{c['text'][:90]}”")
        for src in (x.get("sources") or [])[:3]:
            lines.append(f"      {src.get('publisher') or ''} {src.get('date') or ''}  {src.get('url') or ''}")
    if lines:
        checked = max((c.get("external_check") or {}).get("checked_at") or 0 for c in claims)
        lines.insert(0, f"Searched on {time.strftime('%Y-%m-%d %H:%M', time.localtime(checked))}")
    return lines


def _concat(parts: list[Path], out: Path) -> None:
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    r = subprocess.run([_ffmpeg(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-c", "copy", "-movflags", "+faststart", str(out)])
    lst.unlink(missing_ok=True)
    if r.returncode != 0:
        raise RuntimeError("unione degli spezzoni non riuscita")


def export_video(s: Session, timeline: dict, job, params: dict, clips: bool = False) -> dict:
    from ..config import settings
    st = settings()
    W, H = int(params.get("width") or st.export_width), int(params.get("height") or st.export_height)
    src = s.path("original.mp4")
    if not src.is_file():
        raise RuntimeError("the session has no video")
    vinfo = timeline["meta"].get("video") or {}
    fps = min(float(vinfo.get("fps") or 30.0), float(st.export_fps))
    duration = float(timeline["meta"].get("duration") or 0.0)
    box = (W // 2, H - round(H * 0.064))
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_dir = s.path("exports")
    out_dir.mkdir(exist_ok=True)
    tmp = out_dir / f".tmp-{stamp}"
    tmp.mkdir()
    cancel = getattr(job, "cancel", None)
    claims = timeline["claims"]
    flagged = [c for c in claims if (c.get("verdict") or {}).get("label") in ("LIE", "FABRICATED")]
    src_lines = _sources_lines(claims)

    async def run() -> Path:
        async with RendererPool(timeline, workers=st.export_workers, width=W, height=H) as pool:
            parts: list[Path] = []
            if not clips:
                p = tmp / "main.mp4"
                w = _Writer(p, W, H, fps, audio=src)
                await _render_range(pool, w, src, fps, 0.0, duration, box,
                                    lambda f: job.update(0.02 + 0.9 * f, f"rendering {f * 100:.0f}%"), cancel)
                w.close()
                parts.append(p)
            else:
                if not flagged:
                    raise RuntimeError("no flagged claims: nothing to cut")
                tail = float(timeline["meta"].get("tail") or 1.5)
                for k, c in enumerate(flagged):
                    if cancel is not None and cancel.is_set():
                        break
                    v = c["verdict"]
                    m, sec = divmod(int(c["start"]), 60)
                    ext = (c.get("external_check") or {})
                    ext_line = None
                    if ext and ext.get("outcome") not in (None, "error"):
                        n = len(ext.get("sources") or [])
                        ext_line = f"See also: {EXT_TEXT.get(ext.get('outcome'), ext.get('outcome'))} · {n} sources (reference only)"
                    card = await pool.card(f"CLIP {k + 1} OF {len(flagged)}  ·  {m}:{sec:02d}", c["text"],
                                           (c.get("explanation") or "")[:160], ext_line, v["label"], v["p"])
                    cp = tmp / f"card{k:03d}.mp4"
                    w = _Writer(cp, W, H, fps, silent=True)
                    for _ in range(int(fps * 2.5)):
                        w.write(card)
                    w.close()
                    a = max(0.0, c["start"] - 2.0)
                    b = min(duration or c["end"] + tail + 1.5, c["end"] + tail + 1.5)
                    clp = tmp / f"clip{k:03d}.mp4"
                    w = _Writer(clp, W, H, fps, audio=src, a_start=a, a_dur=b - a)
                    base = k / len(flagged)
                    await _render_range(pool, w, src, fps, a, b, box,
                                        lambda f, base=base: job.update(0.02 + 0.9 * (base + f / len(flagged)),
                                                                        f"clip {k + 1}/{len(flagged)}"), cancel)
                    w.close()
                    parts += [cp, clp]
            if src_lines:
                img = await pool.text_card("OTHER REPORTS · REFERENCE ONLY, NOT USED FOR THE INDEX", src_lines)
                sp = tmp / "sources.mp4"
                w = _Writer(sp, W, H, fps, silent=True)
                for _ in range(int(fps * max(4, min(12, len(src_lines) * 0.6)))):
                    w.write(img)
                w.close()
                parts.append(sp)
            name = f"{'clips' if clips else 'side-by-side'}_{stamp}.mp4"
            out = out_dir / name
            if len(parts) == 1:
                parts[0].replace(out)
            else:
                job.update(0.95, "joining parts")
                _concat(parts, out)
            return out

    try:
        out = asyncio.run(run())
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"file": out.name, "path": str(out), "size": out.stat().st_size}
