"""Lettura labiale: il testo che dicono le labbra, senza audio.

I modelli sono di terze parti, con licenze di sola ricerca o uso non commerciale: non stanno nel
repository, si installano a parte in `third_party/` (tools/install_lipreading.py), ognuno con il suo
codice. Girano in un processo separato (worker.py), uno per modello: le due basi di codice usano gli
stessi nomi di pacchetto, e così memoria della GPU ed errori restano isolati.

La lettura labiale non entra mai nell'indice: serve a trascrivere quando manca l'audio, a vedere se
labbra e voce coincidono, a leggere chi parla fuori microfono e a capire chi sta parlando.
"""
from __future__ import annotations

from pathlib import Path

from ..config import ROOT

THIRD = ROOT / "third_party"
MULTI = THIRD / "vsr_multi"     # mpc001/Visual_Speech_Recognition_for_Multiple_Languages
LOWRES = THIRD / "vsr_lowres"   # JeongHun0716/Visual-Speech-Recognition-for-Low-Resource-Languages

# lingua → modello. wer: parole sbagliate su 100 dichiarate dagli autori sul loro banco di prova
MODELS: dict[str, dict] = {
    "en": {"backend": "mpc", "repo": MULTI, "wer": 19.1, "label": "English (Auto-AVSR, LRS3)",
           "model": "benchmarks/LRS3/models/LRS3_V_WER19.1/model.pth",
           "conf": "benchmarks/LRS3/models/LRS3_V_WER19.1/model.json"},
    "it": {"backend": "kaist", "repo": LOWRES, "wer": 51.8, "label": "Italian (KAIST, mTEDx+VoxCeleb2+AVSpeech)",
           "model": "pretrained_models/it/it_mted_vox_avs_wer_51.8.pth", "spm": "spm/mted_vox_avs/it/unigram1000"},
    "es": {"backend": "kaist", "repo": LOWRES, "wer": 45.7, "label": "Spanish (KAIST)",
           "model": "pretrained_models/es/es_mted_vox_avs_wer_45.7.pth", "spm": "spm/mted_vox_avs/es/unigram1000"},
    "fr": {"backend": "kaist", "repo": LOWRES, "wer": 58.3, "label": "French (KAIST)",
           "model": "pretrained_models/fr/fr_mted_vox_avs_wer_58.3.pth", "spm": "spm/mted_vox_avs/fr/unigram1000"},
    "pt": {"backend": "kaist", "repo": LOWRES, "wer": 47.9, "label": "Portuguese (KAIST)",
           "model": "pretrained_models/pt/pt_mted_vox_avs_wer_47.9.pth", "spm": "spm/mted_vox_avs/pt/unigram1000"},
}


def installed() -> dict[str, dict]:
    """Le lingue il cui modello è stato scaricato."""
    return {k: v for k, v in MODELS.items() if (v["repo"] / v["model"]).is_file()}


def model_for(language: str | None) -> str | None:
    """Il modello per la lingua riconosciuta da Whisper; senza lingua, l'inglese se c'è."""
    have = installed()
    lang = (language or "en")[:2].lower()
    return lang if lang in have else None
