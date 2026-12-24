"""La tabella delle strade: per ogni funzione, ricerca e lettura, quale via si usa.

Sta fuori dal repository (`%LOCALAPPDATA%\\deception-radar\\routing.json`); le chiavi degli
harness in un file a parte (`secrets.json`), mai restituite alla GUI: di una chiave si sa solo
se c'è. Si rilegge a ogni richiesta, quindi un cambio vale subito, senza riavviare.
"""
from __future__ import annotations

import copy
import json
import threading

from ..config import APP_DIR

# funzioni = consumer di llmswitch
FUNCTIONS = {
    "spiegazione_live": {"label": "Live explanation", "live": True,
                         "help": "Rewrites the fixed explanation as one sentence, right after the verdict."},
    "linguaggio": {"label": "Language cues", "live": True,
                   "help": "Evasive or distancing wording in the claim."},
    "contraddizioni": {"label": "Contradictions", "live": True,
                       "help": "Compares the claim with what the person said earlier in the session."},
    "spiegazione_dettagliata": {"label": "Detailed explanation", "live": False,
                                "help": "Full write-up for the evidence index, HTML page and videos."},
    "affermazioni": {"label": "Verifiable claims", "live": False,
                     "help": "Extracts who/what/when/numbers that can be checked online."},
    "riscontro": {"label": "Other reports comparison", "live": False,
                  "help": "Compares the reports found online with the claim. Reference only: never part of the index."},
    "giudizio_tipizzato": {"label": "Typed judgement (Jev)", "live": True,
                           "help": "Calibrated yes/no and scores on a short excerpt (TypeSafe Jev)."},
    "geolocalizzazione": {"label": "Location hypotheses", "live": False,
                          "help": "Where & when: hypotheses from the clues and your observations, and the searches to check them."},
    "restauro": {"label": "Damaged writing", "live": False,
                 "help": "Proposes the missing parts of damaged text, marked as guesses."},
    "plausibilita": {"label": "Content plausibility", "live": True,
                     "help": "Technical, historical and contextual reasoning only: no news, no web. A note, never part of the index."},
    "secondo_parere": {"label": "Second opinion (vision)", "live": False,
                       "help": "A vision model looks at three frames of each flagged claim with its measurements."},
}

DEFAULT = {
    "version": 1,
    "functions": {k: {"mode": "direct", "harness": None, "level": "none" if v["live"] else "inherit"}
                  for k, v in FUNCTIONS.items()},
    # riscontro completo: "harness" (tutto all'agente) oppure "direct" (le strade qui sotto).
    # Di base nessun LLM: le funzioni si accendono dalle impostazioni (llmswitch o un harness)
    "factcheck": {"mode": "direct", "harness": "tadamoo-a2a", "scope": "flagged", "max_sources": 5},
    "search": {"mode": "duckduckgo", "harness": "tadamoo-a2a"},
    "reader": {"mode": "plain", "harness": "tadamoo-a2a"},
    "harnesses": [
        {"id": "tadamoo-a2a", "name": "TaDaMoo (A2A)", "protocol": "a2a", "url": "http://127.0.0.1:7232",
         "skill": "ricerca", "timeout": 600, "poll": 10, "concurrency": 1},
        {"id": "tadamoo-agent", "name": "TaDaMoo agent (OpenAI API)", "protocol": "openai",
         "url": "http://127.0.0.1:7232/v1", "model": "tadamoo-agent", "api": "chat",
         "session_header": "X-Session-Id", "timeout": 600, "concurrency": 1},
    ],
    "firecrawl": {
        "url": "http://127.0.0.1:3002",
        # il docker-compose con il servizio Firecrawl (vuoto: Firecrawl non si accende da qui)
        "compose_file": "",
        "profile": "ricerca",
        "service": "firecrawl",
        "services": ["firecrawl", "playwright-ricerca", "rabbitmq-ricerca", "nuq-postgres", "redis-ricerca", "searxng"],
        "start": "",
        "stop": "",
        "docker_desktop": r"C:\Program Files\Docker\Docker\Docker Desktop.exe",
        "idle_minutes": 5,
        "start_for_harness": False,
        "wait_seconds": 240,
    },
}

_lock = threading.Lock()


def _path():
    return APP_DIR / "routing.json"


def _secrets_path():
    return APP_DIR / "secrets.json"


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load() -> dict:
    with _lock:
        try:
            data = json.loads(_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
    return _merge(DEFAULT, data)


def save(data: dict) -> dict:
    merged = _merge(DEFAULT, data)
    with _lock:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        _path().write_text(json.dumps(merged, indent=2, ensure_ascii=False), encoding="utf-8")
    return merged


def update(patch: dict) -> dict:
    cur = load()
    if "harnesses" in patch:
        cur["harnesses"] = patch.pop("harnesses")
    return save(_merge(cur, patch))


def harness(hid: str | None) -> dict | None:
    if not hid:
        return None
    return next((h for h in load()["harnesses"] if h.get("id") == hid), None)


def route(func: str) -> dict:
    return load()["functions"].get(func) or {"mode": "direct", "harness": None, "level": "inherit"}


# --- chiavi ---------------------------------------------------------------

def _secrets() -> dict:
    try:
        return json.loads(_secrets_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def secret(name: str) -> str:
    return str(_secrets().get(name) or "")


def set_secret(name: str, value: str) -> None:
    with _lock:
        d = _secrets()
        if value:
            d[name] = value
        else:
            d.pop(name, None)
        APP_DIR.mkdir(parents=True, exist_ok=True)
        _secrets_path().write_text(json.dumps(d, indent=2), encoding="utf-8")


def public() -> dict:
    """La tabella per la GUI: le chiavi diventano un booleano."""
    data = load()
    for h in data["harnesses"]:
        h["has_key"] = bool(secret(f"harness:{h['id']}"))
    data["function_info"] = FUNCTIONS
    return data
