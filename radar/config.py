"""Percorsi e impostazioni.

Tre posti distinti:
- la cartella del progetto (codice, modelli scaricati in `models/`);
- la cartella dei dati (`sessions/`, o `RADAR_DATA`): una sottocartella per analisi;
- la cartella dell'applicazione fuori dal repository (`%LOCALAPPDATA%\\deception-radar`):
  impostazioni, tabella delle strade, harness e chiavi. Lì sta anche il registro di llmswitch.
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = Path(__file__).resolve().parent / "assets"
MODELS_DIR = Path(os.environ.get("RADAR_MODELS") or ROOT / "models")
DATA_DIR = Path(os.environ.get("RADAR_DATA") or ROOT / "sessions")
APP_DIR = Path(os.environ.get("RADAR_APP_DIR")
               or Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".config") / "deception-radar")
UI_DIST = ROOT / "ui" / "dist"
# Whisper già presente sul PC: si riusa, non si scarica.
WHISPER_ROOT = Path(os.environ.get("RADAR_WHISPER_ROOT") or Path.home() / ".cache" / "whisper")

DEFAULT_PORT = int(os.environ.get("RADAR_PORT") or 7340)


@dataclass
class Settings:
    whisper_model: str = "large-v3"
    # None: lingua riconosciuta da Whisper
    language: str | None = None
    # linea di base: i primi N secondi del soggetto ("start") oppure tutta la sessione ("session")
    # dal 17/12/2026 l'intero video (scelta dell'utente): più solida contro chi cambia tono durante il
    # video; dal vivo la base cresce frase dopo frase
    baseline_mode: str = "session"
    baseline_seconds: float = 60.0
    # soglie dell'indice (0..1)
    # più severe dal 17/12/2026 (richiesta dell'utente: il radar era troppo generoso)
    attention_threshold: float = 0.50
    lie_threshold: float = 0.65
    # secondi guardati dopo la fine della frase (reazioni a posteriori)
    tail_seconds: float = 1.5
    # pagina HTML: quanti secondi prima della frase parte il video
    rewind_seconds: float = 3.0
    # mani e battito dal colore della pelle
    hands: bool = True
    rppg: bool = True
    max_faces: int = 4
    # analisi dei file: "fast" (più veloce del tempo reale) o "paced" (al passo del video)
    file_mode: str = "fast"
    # video da link sui siti che chiedono l'accesso (Instagram, a volte Facebook): il browser in cui
    # si è già connessi, da cui yt-dlp legge la sessione ("" = nessuno, "firefox", "edge", "chrome", "brave")
    cookies_browser: str = ""
    # trascrizione parziale dal vivo ogni N secondi
    live_partial_every: float = 1.0
    export_width: int = 1920
    export_height: int = 1080
    export_fps: int = 30
    # quante pagine del renderer lavorano insieme nelle esportazioni
    export_workers: int = 3

    @classmethod
    def path(cls) -> Path:
        return APP_DIR / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        try:
            data = json.loads(cls.path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in names})

    def save(self) -> None:
        self.path().parent.mkdir(parents=True, exist_ok=True)
        self.path().write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    def update(self, values: dict) -> "Settings":
        names = {f.name for f in fields(self)}
        for k, v in values.items():
            if k in names:
                setattr(self, k, v)
        self.save()
        return self


_lock = threading.Lock()
_settings: Settings | None = None


def settings() -> Settings:
    global _settings
    with _lock:
        if _settings is None:
            _settings = Settings.load()
        return _settings


def asset(name: str) -> dict:
    return json.loads((ASSETS / name).read_text(encoding="utf-8"))


def ensure_dirs() -> None:
    for d in (DATA_DIR, APP_DIR):
        d.mkdir(parents=True, exist_ok=True)
