"""Gli oggetti riconosciuti diventano dati: dove esiste quella catena, quella linea, quel nome, quel tipo di
idrante. Poi si incrociano: le zone dove ci sono tutti gli indizi insieme.

Fonte: OpenStreetMap (incompleta: un'assenza non esclude un luogo).
"""
from __future__ import annotations

import math
import re
import time

import requests

from . import mapsearch

CELL = 0.25  # gradi: circa una città
MAX = 40000


def _esc(v: str) -> str:
    """Un valore dentro un'espressione regolare di Overpass."""
    return re.sub(r'(["\\.^$*+?()\[\]{}|])', r"\\\1", v.strip())[:80]


def filters(clue: dict) -> list[str]:
    v, kind = _esc(str(clue.get("value", ""))), clue.get("kind")
    if not v:
        return []
    if kind == "brand":
        return [f'nwr["brand"~"^{v}$",i]', f'nwr["name"~"^{v}$",i]["amenity"]']
    if kind == "transit_line":
        route = clue.get("route") if clue.get("route") in ("bus", "tram", "trolleybus", "subway", "train") else "bus|tram|trolleybus"
        return [f'relation["type"="route"]["route"~"^({route})$"]["ref"~"^{v}$",i]']
    if kind == "name":
        return [f'nwr["name"~"{v}",i]']
    if kind == "street":
        return [f'way["highway"]["name"~"{v}",i]']
    if kind == "hydrant":  # es. «pillar», «underground», «wall»; il colore se è segnato
        return [f'node["emergency"="fire_hydrant"]["fire_hydrant:type"~"^{v}$",i]']
    return []


def find(clue: dict, box=None) -> list[dict]:
    """Dove sta l'indizio: [{lat, lon, name, address}], in tutto il mondo o nel riquadro dato."""
    fs = filters(clue)
    if not fs:
        return []
    bb = f"({box[0]:.4f},{box[2]:.4f},{box[1]:.4f},{box[3]:.4f})" if box else ""
    q = "[out:json][timeout:150];(" + "".join(f"{f}{bb};" for f in fs) + f");out center tags {MAX};"
    out = []
    for el in mapsearch.overpass(q):
        c = el.get("center") or el
        if "lat" not in c:
            continue
        t = el.get("tags") or {}
        address = " ".join(x for x in (t.get("addr:street"), t.get("addr:housenumber"), t.get("addr:city")) if x)
        out.append({"lat": c["lat"], "lon": c["lon"], "name": t.get("name") or t.get("brand") or t.get("ref") or "",
                    "address": address, "city": t.get("addr:city", "")})
    return out


def _cell(p) -> tuple[int, int]:
    return int(math.floor(p["lat"] / CELL)), int(math.floor(p["lon"] / CELL))


def intersect(found: dict[str, list[dict]], limit: int = 10) -> list[dict]:
    """Le zone con più indizi insieme; a parità, quelle dove gli indizi sono più rari (più significativi)."""
    cells: dict = {}
    for label, pts in found.items():
        for p in pts:
            i, j = _cell(p)
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    cells.setdefault((i + di, j + dj), {}).setdefault(label, []).append(p)
    ranked = sorted(cells.items(), key=lambda kv: (-len(kv[1]), -sum(min(len(v), 20) / max(1, len(found[k]))
                                                                     for k, v in kv[1].items())))
    out: list[dict] = []
    for (i, j), here in ranked:
        if any(abs(i - o["cell"][0]) <= 2 and abs(j - o["cell"][1]) <= 2 for o in out):
            continue
        pts = [p for v in here.values() for p in v]
        city = max((p["city"] for p in pts if p["city"]), key=[p["city"] for p in pts].count, default="")
        out.append({"cell": (i, j), "lat": round(sum(p["lat"] for p in pts) / len(pts), 4),
                    "lon": round(sum(p["lon"] for p in pts) / len(pts), 4), "city": city, "clues": sorted(here),
                    "examples": [f"{k}: {v[0]['address'] or v[0]['name']}" for k, v in here.items()]})
        if len(out) >= limit:
            break
    return out


def investigate(clues: list[dict], box=None, job=None) -> dict:
    found: dict = {}
    errors = []
    for n, c in enumerate(clues[:6]):
        label = f"{c.get('kind')} “{c.get('value')}”"
        if job is not None:
            job.update(0.76 + 0.02 * n, f"looking up {label} on the map")
        try:
            found[label] = find(c, box)
        except (requests.RequestException, RuntimeError) as e:
            errors.append(f"{label}: {e}")
    places = intersect({k: v for k, v in found.items() if v}) if any(found.values()) else []
    for p in places[:5]:
        if not p["city"]:
            time.sleep(1.1)  # Nominatim chiede al massimo una richiesta al secondo
            p["city"] = mapsearch.address(p["lat"], p["lon"])
    return {"found": found, "places": places, "errors": errors}
