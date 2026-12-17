"""Installa la lettura labiale: codice e pesi dei modelli di terze parti, in third_party/.

    python tools/install_lipreading.py --accept-terms                 # inglese e italiano
    python tools/install_lipreading.py --accept-terms --lang en,it,es,fr,pt

I modelli NON sono di Deception Radar e non stanno nel suo repository:
- inglese: Auto-AVSR (Ma et al., Imperial College London), dallo Space Hugging Face dell'autore;
  codice e modelli di https://github.com/mpc001/Visual_Speech_Recognition_for_Multiple_Languages
- italiano, spagnolo, francese, portoghese: Yeo, Kim, Watanabe, Ro (KAIST), da
  https://github.com/JeongHun0716/Visual-Speech-Recognition-for-Low-Resource-Languages
Il loro uso è limitato a ricerca e studio personale, non commerciale (vedi le licenze dei due
repository e dei dati con cui sono addestrati: LRS3, mTEDx, VoxCeleb2, AVSpeech).
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THIRD = ROOT / "third_party"
REPOS = {
    "vsr_multi": "https://github.com/mpc001/Visual_Speech_Recognition_for_Multiple_Languages",
    "vsr_lowres": "https://github.com/JeongHun0716/Visual-Speech-Recognition-for-Low-Resource-Languages",
}
HF = "https://huggingface.co/spaces/mpc001/auto_avsr/resolve/main/benchmarks/LRS3/models/LRS3_V_WER19.1/"
DROPBOX = {
    "it": "https://www.dropbox.com/scl/fi/609u2o3ulc35ziceoxpqs/it_mted_vox_avs_wer_51.8.pth?rlkey=hqmczohabyo2ixij92w2podj0&st=2lc9areg&dl=1",
    "es": "https://www.dropbox.com/scl/fi/tzddk1nl8yylirq4ja79j/es_mted_vox_avs_wer_45.7.pth?rlkey=ldml1kaexags7zm2jplw7j4jk&st=d7tyezgf&dl=1",
    "fr": "https://www.dropbox.com/scl/fi/6pzmsmmvx2fjrjlvx6gkr/fr_mted_vox_avs_wer_58.3.pth?rlkey=sfqbsxcrfplzsumroyarw0e43&st=rv4ull1x&dl=1",
    "pt": "https://www.dropbox.com/scl/fi/c8wyurx379zhbebwxn763/pt_mted_vox_avs_wer_47.9.pth?rlkey=2h3o4xcazmx4si2347gbrxwkv&st=2abb5z28&dl=1",
}
TERMS = """The lip reading models are third-party research models:
  - Auto-AVSR / Visual Speech Recognition for Multiple Languages (Imperial College London):
    https://github.com/mpc001/Visual_Speech_Recognition_for_Multiple_Languages
  - Visual Speech Recognition for Languages with Limited Labeled Data (KAIST):
    https://github.com/JeongHun0716/Visual-Speech-Recognition-for-Low-Resource-Languages
Their licenses allow only individual research, private study and non-commercial comparison,
and they are trained on datasets with their own terms (LRS3, mTEDx, VoxCeleb2, AVSpeech).
Re-run with --accept-terms if you accept them."""


def fetch(url: str, dest: Path) -> None:
    if dest.is_file() and dest.stat().st_size > 0:
        print(f"  {dest.name}: already there")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "deception-radar"})
    with urllib.request.urlopen(req, timeout=60) as r, tmp.open("wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while chunk := r.read(1 << 20):
            f.write(chunk)
            done += len(chunk)
            if total:
                print(f"\r  {dest.name}: {done * 100 // total}%", end="", flush=True)
    tmp.replace(dest)
    print(f"\r  {dest.name}: {dest.stat().st_size / 1e6:.0f} MB")


def main() -> int:
    ap = argparse.ArgumentParser(description="Install the lip reading models (third-party, research use).")
    ap.add_argument("--accept-terms", action="store_true")
    ap.add_argument("--lang", default="en,it", help="languages: en, it, es, fr, pt (comma separated)")
    args = ap.parse_args()
    if not args.accept_terms:
        print(TERMS)
        return 1
    langs = [x.strip() for x in args.lang.split(",") if x.strip()]
    THIRD.mkdir(exist_ok=True)
    for name, url in REPOS.items():
        d = THIRD / name
        if not d.is_dir():
            print(f"cloning {url}")
            subprocess.run(["git", "clone", "-q", "--depth", "1", url, str(d)], check=True)
    print("python packages used by the models")
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "hydra-core>=1.3.2", "scikit-image", "six"], check=True)
    if "en" in langs:
        d = THIRD / "vsr_multi" / "benchmarks" / "LRS3" / "models" / "LRS3_V_WER19.1"
        fetch(HF + "model.json", d / "model.json")
        fetch(HF + "model.pth", d / "model.pth")
    for lang in langs:
        if lang in DROPBOX:
            url = DROPBOX[lang]
            name = url.split("/")[-1].split("?")[0]
            fetch(url, THIRD / "vsr_lowres" / "pretrained_models" / lang / name)
    sys.path.insert(0, str(ROOT))
    from radar.lipread import installed
    print("installed:", ", ".join(f"{k} ({v['label']})" for k, v in installed().items()) or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
