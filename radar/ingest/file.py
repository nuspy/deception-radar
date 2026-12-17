"""File video e video in rete.

- `probe`: durata, dimensioni, fotogrammi al secondo, codec.
- `iter_video`: fotogrammi RGB con il loro tempo (PyAV, decodifica su più thread).
- `read_audio`: tutto l'audio a 16 kHz mono float32.
- `download`: un link (YouTube, Facebook, X, TikTok…) scaricato con yt-dlp, preferendo H.264,
  così il video si riproduce ovunque e le esportazioni non devono ricodificarlo.
- `ensure_browser_playable`: se il codec non è H.264/AAC in MP4 si crea una copia che il
  browser e la pagina HTML possono riprodurre.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from typing import Iterator

import av
import numpy as np

AUDIO_SR = 16000


def probe(path: str | Path) -> dict:
    with av.open(str(path)) as c:
        info = {"duration": float(c.duration / av.time_base) if c.duration else 0.0,
                "video": None, "audio": None}
        if c.streams.video:
            v = c.streams.video[0]
            fps = float(v.average_rate) if v.average_rate else 30.0
            info["video"] = {"width": v.codec_context.width, "height": v.codec_context.height,
                             "fps": fps, "codec": v.codec_context.name}
            if not info["duration"] and v.duration and v.time_base:
                info["duration"] = float(v.duration * v.time_base)
        if c.streams.audio:
            a = c.streams.audio[0]
            info["audio"] = {"rate": a.codec_context.sample_rate, "codec": a.codec_context.name,
                             "channels": a.codec_context.channels}
    return info


def iter_video(path: str | Path, max_side: int = 1280) -> Iterator[tuple[float, np.ndarray]]:
    """Fotogrammi RGB, ridotti se il lato lungo supera `max_side` (MediaPipe lavora comunque in piccolo)."""
    with av.open(str(path)) as c:
        if not c.streams.video:
            return
        s = c.streams.video[0]
        s.thread_type = "AUTO"
        w, h = s.codec_context.width, s.codec_context.height
        scale = min(1.0, max_side / max(w, h)) if max_side else 1.0
        tw, th = (int(w * scale) // 2 * 2, int(h * scale) // 2 * 2) if scale < 1 else (w, h)
        # tempi relativi all'inizio del contenitore: gli stessi dell'audio
        base = c.start_time / av.time_base if c.start_time else 0.0
        for frame in c.decode(s):
            if frame.time is None:
                continue
            img = frame.to_ndarray(format="rgb24", width=tw, height=th) if scale < 1 \
                else frame.to_ndarray(format="rgb24")
            yield max(0.0, frame.time - base), img


def read_audio(path: str | Path, sr: int = AUDIO_SR) -> np.ndarray:
    """Audio mono float32. Vuoto se il file non ha audio."""
    out = []
    with av.open(str(path)) as c:
        if not c.streams.audio:
            return np.zeros(0, np.float32)
        s = c.streams.audio[0]
        base = c.start_time / av.time_base if c.start_time else 0.0
        res = av.AudioResampler(format="flt", layout="mono", rate=sr)
        first = None
        for frame in c.decode(s):
            if first is None and frame.time is not None:
                first = frame.time - base
            for f in res.resample(frame):
                out.append(f.to_ndarray().reshape(-1))
        for f in res.resample(None):
            out.append(f.to_ndarray().reshape(-1))
    if not out:
        return np.zeros(0, np.float32)
    audio = np.concatenate(out).astype(np.float32)
    # allineamento al video: l'audio può cominciare un po' dopo (o prima) dell'inizio del contenitore
    shift = int(round((first or 0.0) * sr))
    if shift > 0:
        audio = np.concatenate([np.zeros(shift, np.float32), audio])
    elif shift < 0:
        audio = audio[-shift:]
    return audio


LOGIN_HINTS = ("login", "log in", "sign in", "cookies", "rate-limit", "rate limit", "not available",
               "private", "requested content is not available", "checkpoint")


def download(url: str, dest_dir: Path, name: str = "source", cookies_browser: str = "") -> Path:
    """Scarica con yt-dlp (H.264 preferito). Ritorna il percorso del file. `cookies_browser`: il browser
    in cui si è connessi, per i siti che chiedono l'accesso (Instagram)."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "yt_dlp", "--no-update", "--no-playlist", "--js-runtimes", "node",
           "-S", "vcodec:h264,res:1080,acodec:m4a", "--merge-output-format", "mp4",
           "-P", str(dest_dir), "-o", f"{name}.%(ext)s", "--print", "after_move:filepath",
           "--print-to-file", "%(title)s", str(dest_dir / "title.txt")]
    if cookies_browser:
        cmd += ["--cookies-from-browser", cookies_browser]
    p = subprocess.run(cmd + [url], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        err = (p.stderr or p.stdout).strip()
        if not cookies_browser and any(h in err.lower() for h in LOGIN_HINTS):
            raise RuntimeError("this site wants you to be signed in: in Settings → Video links choose the browser "
                               "where you are signed in (Firefox works best), then retry. Details: " + err[-300:])
        if cookies_browser and "cookie" in err.lower() and ("could not" in err.lower() or "failed" in err.lower()):
            raise RuntimeError(f"could not read the sign-in of {cookies_browser}: close {cookies_browser} and retry, "
                               "or choose Firefox in Settings → Video links. Details: " + err[-300:])
        raise RuntimeError("download non riuscito: " + err[-500:])
    lines = [ln.strip() for ln in p.stdout.splitlines() if ln.strip()]
    path = Path(lines[-1]) if lines else None
    if not path or not path.is_file():
        found = sorted(dest_dir.glob(f"{name}.*"))
        if not found:
            raise RuntimeError("download terminato ma il file non c'è")
        path = found[0]
    return path


def ensure_browser_playable(src: Path, dest: Path) -> Path:
    """MP4 H.264 + AAC: se `src` lo è già lo si copia, altrimenti si ricodifica (NVENC se c'è)."""
    info = probe(src)
    v = (info.get("video") or {}).get("codec")
    a = (info.get("audio") or {}).get("codec")
    if src.suffix.lower() == ".mp4" and v == "h264" and a in (None, "aac"):
        if src.resolve() != dest.resolve():
            shutil.copyfile(src, dest)
        return dest
    ffmpeg = shutil.which("ffmpeg") or "ffmpeg"
    for venc in (["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "21"], ["-c:v", "libx264", "-crf", "20"]):
        cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", str(src), *venc, "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(dest)]
        if subprocess.run(cmd).returncode == 0:
            return dest
    raise RuntimeError("conversione in MP4 H.264 non riuscita")


def as_fraction(fps: float) -> Fraction:
    return Fraction(fps).limit_denominator(1001)


def dump(info: dict) -> str:
    return json.dumps(info, indent=2)
