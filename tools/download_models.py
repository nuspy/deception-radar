"""Scarica i modelli che il radar usa, dalle loro fonti ufficiali.

    python tools/download_models.py                 # volto, mani, identità + Whisper large-v3 e small
    python tools/download_models.py --no-whisper    # solo i modelli piccoli in models/

- MediaPipe Face Landmarker e Hand Landmarker (Google, Apache 2.0) → models/
- SFace, riconoscimento del volto (OpenCV Zoo, Apache 2.0) → models/
- Whisper large-v3 (trascrizione finale) e small (trascrizione dal vivo) (OpenAI, MIT) → ~/.cache/whisper
WavLM (voci dei parlanti) lo scarica Hugging Face da solo al primo uso.
I file già presenti non si riscaricano.
"""
from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"
FILES = {
    "face_landmarker.task":
        "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
    "hand_landmarker.task":
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
    "face_recognition_sface_2021dec.onnx":
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
}


def fetch(url: str, dest: Path) -> None:
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url, timeout=60) as r, tmp.open("wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            if total:
                print(f"\r  {dest.name}: {done * 100 // total}%", end="", flush=True)
    tmp.replace(dest)
    print(f"\r  {dest.name}: {dest.stat().st_size / 1e6:.1f} MB")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--no-whisper", action="store_true", help="do not download the Whisper models")
    ap.add_argument("--whisper", default="large-v3,small", help="Whisper models to download (comma separated)")
    args = ap.parse_args()
    MODELS.mkdir(exist_ok=True)
    for name, url in FILES.items():
        dest = MODELS / name
        if dest.is_file() and dest.stat().st_size > 0:
            print(f"  {name}: already there")
            continue
        fetch(url, dest)
    if not args.no_whisper:
        import whisper  # openai-whisper: scarica in ~/.cache/whisper
        for m in (x.strip() for x in args.whisper.split(",") if x.strip()):
            print(f"  Whisper {m}…", flush=True)
            whisper._download(whisper._MODELS[m], str(Path.home() / ".cache" / "whisper"), False)
    print("Models ready.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
