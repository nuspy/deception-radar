"""Scaricamento dei modelli di lettura labiale dalle fonti dei loro autori, dall'app o dallo script.

Il radar non ridistribuisce nulla: chi usa l'app accetta i termini degli autori e scarica codice e
pesi direttamente da loro (GitHub, lo Space Hugging Face dell'autore, Dropbox degli autori). Il codice
arriva come archivio zip: git non serve.
"""
from __future__ import annotations

import io
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

from . import LOWRES, MODELS, MULTI, THIRD

TERMS = (
    "The lip reading models are third-party research models, downloaded from their authors: "
    "Auto-AVSR / Visual Speech Recognition for Multiple Languages (Imperial College London; license: "
    "individual research, private study and non-commercial comparison only) and Visual Speech Recognition "
    "for Languages with Limited Labeled Data (KAIST; license: CC BY-NC 4.0). They are trained on datasets "
    "with their own terms (LRS3, mTEDx, VoxCeleb2, AVSpeech). They are not part of Deception Radar."
)
SOURCES = {
    "code": {
        "Imperial College (mpc001)": "https://github.com/mpc001/Visual_Speech_Recognition_for_Multiple_Languages",
        "KAIST": "https://github.com/JeongHun0716/Visual-Speech-Recognition-for-Low-Resource-Languages",
    },
    "licenses": {
        "Imperial College (mpc001)":
            "https://github.com/mpc001/Visual_Speech_Recognition_for_Multiple_Languages/blob/master/LICENSE",
        "KAIST": "https://github.com/JeongHun0716/Visual-Speech-Recognition-for-Low-Resource-Languages/blob/main/LICENSE",
    },
}
# archivi del codice (ramo principale di ciascun repository)
REPOS = {
    MULTI: ("mpc001/Visual_Speech_Recognition_for_Multiple_Languages", "master"),
    LOWRES: ("JeongHun0716/Visual-Speech-Recognition-for-Low-Resource-Languages", "main"),
}
HF = "https://huggingface.co/spaces/mpc001/auto_avsr/resolve/main/benchmarks/LRS3/models/LRS3_V_WER19.1/"
WEIGHTS = {
    "en": [(HF + "model.json", "model.json"), (HF + "model.pth", "model.pth")],
    "it": [("https://www.dropbox.com/scl/fi/609u2o3ulc35ziceoxpqs/it_mted_vox_avs_wer_51.8.pth"
            "?rlkey=hqmczohabyo2ixij92w2podj0&st=2lc9areg&dl=1", None)],
    "es": [("https://www.dropbox.com/scl/fi/tzddk1nl8yylirq4ja79j/es_mted_vox_avs_wer_45.7.pth"
            "?rlkey=ldml1kaexags7zm2jplw7j4jk&st=d7tyezgf&dl=1", None)],
    "fr": [("https://www.dropbox.com/scl/fi/6pzmsmmvx2fjrjlvx6gkr/fr_mted_vox_avs_wer_58.3.pth"
            "?rlkey=sfqbsxcrfplzsumroyarw0e43&st=rv4ull1x&dl=1", None)],
    "pt": [("https://www.dropbox.com/scl/fi/c8wyurx379zhbebwxn763/pt_mted_vox_avs_wer_47.9.pth"
            "?rlkey=2h3o4xcazmx4si2347gbrxwkv&st=2abb5z28&dl=1", None)],
}
SIZE_MB = {"en": 1000, "it": 965, "es": 965, "fr": 965, "pt": 965}
PIP = ["hydra-core>=1.3.2", "scikit-image", "six"]


def _say(job, frac: float | None, msg: str) -> None:
    if job is not None:
        job.update(frac, msg)
    else:
        print(msg, flush=True)


def _code(repo_dir: Path, job) -> None:
    """Il codice di un repository, dall'archivio zip di GitHub (git non serve)."""
    if (repo_dir / "espnet").is_dir() or (repo_dir / "pipelines").is_dir():
        return
    name, branch = REPOS[repo_dir]
    _say(job, None, f"code of {name}")
    req = urllib.request.Request(f"https://codeload.github.com/{name}/zip/refs/heads/{branch}",
                                 headers={"User-Agent": "deception-radar"})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    tmp = repo_dir.with_name(repo_dir.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        z.extractall(tmp)
    inner = next(tmp.iterdir())
    repo_dir.parent.mkdir(parents=True, exist_ok=True)
    if repo_dir.exists():
        # una cartella già iniziata (pesi scaricati prima del codice): il codice si unisce a quella
        shutil.copytree(inner, repo_dir, dirs_exist_ok=True)
    else:
        inner.replace(repo_dir)
    shutil.rmtree(tmp, ignore_errors=True)


def _fetch(url: str, dest: Path, job, frac0: float, frac1: float, label: str) -> None:
    if dest.is_file() and dest.stat().st_size > 0:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "deception-radar"})
    with urllib.request.urlopen(req, timeout=120) as r, tmp.open("wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done, last = 0, -1
        while chunk := r.read(1 << 20):
            if job is not None and job.cancel.is_set():
                raise RuntimeError("canceled")
            f.write(chunk)
            done += len(chunk)
            pct = done * 100 // total if total else -1
            if pct != last and (pct % 2 == 0 or pct < 0):
                last = pct
                frac = frac0 + (frac1 - frac0) * (done / total if total else 0)
                _say(job, frac, f"{label}: {done / 1e6:.0f}" + (f" / {total / 1e6:.0f} MB" if total else " MB"))
    tmp.replace(dest)


def install(langs: list[str], job=None) -> dict:
    """Codice, pacchetti Python e pesi per le lingue chieste. I file già presenti non si riscaricano."""
    langs = [x for x in langs if x in MODELS]
    if not langs:
        raise RuntimeError("no language chosen")
    THIRD.mkdir(parents=True, exist_ok=True)
    _say(job, 0.01, "code of the models")
    _code(MULTI, job)
    if any(MODELS[x]["backend"] == "kaist" for x in langs):
        _code(LOWRES, job)
    _say(job, 0.04, "Python packages used by the models")
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", *PIP], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    step = 0.94 / len(langs)
    for i, lang in enumerate(langs):
        m = MODELS[lang]
        base = Path(m["repo"])
        for url, fname in WEIGHTS[lang]:
            dest = base / m["model"] if fname in (None, "model.pth") else base / m["conf"]
            _fetch(url, dest, job, 0.05 + step * i, 0.05 + step * (i + 1), f"{m['label']}")
    from . import installed
    have = sorted(installed())
    _say(job, 1.0, "installed: " + ", ".join(have))
    return {"installed": have}
