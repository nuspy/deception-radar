"""La scena cercata sulla cartina (OpenStreetMap) e il punto di scatto.

1. Nell'area si prendono tutti i «punti di partenza» (es. le scuole) e gli elementi della scena.
2. Per ogni punto di partenza si prova ogni direzione di sguardo: quanti elementi stanno davanti, alla
   distanza giusta? I migliori sono i candidati.
3. Per ogni candidato si disegna la vista prevista dagli edifici della mappa, da confrontare con la foto.
4. Con punti segnati sulla foto e sulla mappa si calcola dove stava la fotocamera e a che altezza (piano).
"""
from __future__ import annotations

import math
import re

import cv2
import numpy as np
import requests
from scipy.optimize import least_squares

from ..config import DATA_DIR
from . import common as cm

OVERPASS = ("https://maps.mail.ru/osm/tools/overpass/api/interpreter", "https://overpass-api.de/api/interpreter",
            "https://overpass.kumi.systems/api/interpreter")
NOMINATIM = "https://nominatim.openstreetmap.org"
UA = {"User-Agent": "DeceptionRadar-OSINT/1.0 (https://github.com/nuspy/deception-radar)"}

# nome per la GUI → filtro Overpass
KINDS = {
    "school": ('["amenity"="school"]',), "kindergarten": ('["amenity"="kindergarten"]',), "hospital": ('["amenity"="hospital"]',),
    "church": ('["amenity"="place_of_worship"]["religion"="christian"]', '["building"="church"]'),
    "mosque": ('["amenity"="place_of_worship"]["religion"="muslim"]',),
    "wide_road": ('["highway"~"^(motorway|trunk|primary)$"]',), "street": ('["highway"~"^(secondary|tertiary|residential)$"]',),
    "garages": ('["building"~"^(garage|garages)$"]', '["landuse"="garages"]'), "water": ('["natural"="water"]',),
    "open_ground": ('["landuse"~"^(grass|meadow|farmland|brownfield)$"]', '["natural"="grassland"]', '["leisure"="park"]'),
    "forest": ('["landuse"="forest"]', '["natural"="wood"]'), "railway": ('["railway"="rail"]',), "tram": ('["railway"="tram"]',),
    "stadium": ('["leisure"="stadium"]',), "industrial": ('["landuse"="industrial"]',), "bridge": ('["man_made"="bridge"]',),
    "tower": ('["man_made"~"^(tower|chimney)$"]',),
}


def geocode(name: str) -> tuple[float, float, float, float] | None:
    """Nome di una zona → riquadro (sud, nord, ovest, est)."""
    r = requests.get(NOMINATIM + "/search", params={"q": name, "format": "json", "limit": 1}, headers=UA, timeout=30)
    r.raise_for_status()
    d = r.json()
    return tuple(float(v) for v in d[0]["boundingbox"]) if d else None


def address(lat: float, lon: float) -> str:
    try:
        r = requests.get(NOMINATIM + "/reverse", params={"lat": lat, "lon": lon, "format": "json", "zoom": 18},
                         headers=UA, timeout=30)
        return r.json().get("display_name", "")
    except (requests.RequestException, ValueError):
        return ""


def overpass(query: str, tries: int = 4) -> list[dict]:
    import hashlib
    import json
    import time
    cache = DATA_DIR / "osm" / (hashlib.sha1(query.encode()).hexdigest() + ".json")
    if cache.is_file():
        return json.loads(cache.read_text(encoding="utf-8"))
    last = None
    for k in range(tries * len(OVERPASS)):  # i server pubblici sono spesso occupati: si aspetta e si riprova
        url = OVERPASS[k % len(OVERPASS)]
        try:
            r = requests.post(url, data={"data": query}, headers=UA, timeout=200)
            r.raise_for_status()
            body = r.json()
            if "runtime error" in str(body.get("remark", "")):
                raise ValueError(body["remark"])
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(body["elements"]), encoding="utf-8")
            return body["elements"]
        except (requests.RequestException, ValueError, KeyError) as e:
            last = e
            time.sleep(min(30, 4 * (k + 1)))
    raise RuntimeError(f"OpenStreetMap query failed: {last}")


def tiles(box, dlat: float = 0.06, dlon: float = 0.1) -> list[tuple[float, float, float, float]]:
    s, n, w, e = box
    ny, nx = max(1, math.ceil((n - s) / dlat)), max(1, math.ceil((e - w) / dlon))
    return [(s + (n - s) * j / ny, s + (n - s) * (j + 1) / ny, w + (e - w) * i / nx, w + (e - w) * (i + 1) / nx)
            for j in range(ny) for i in range(nx)]


def _matches(tags: dict, kind: str) -> bool:
    """Le stesse condizioni dei filtri di KINDS, applicate a un elemento già scaricato."""
    for f in KINDS[kind]:
        ok = True
        for key, op, value in re.findall(r'\["([^"]+)"(=|~)"([^"]+)"\]', f):
            got = tags.get(key)
            if got is None or (op == "=" and got != value) or (op == "~" and not re.search(value, got)):
                ok = False
                break
        if ok:
            return True
    return False


def _shapes(el: dict) -> list[list[tuple[float, float]]]:
    """Le linee di un elemento Overpass (con `out geom`)."""
    if "geometry" in el:
        return [[(p["lat"], p["lon"]) for p in el["geometry"] if p]]
    if el.get("type") == "relation":
        return [[(p["lat"], p["lon"]) for p in m["geometry"] if p] for m in el.get("members", []) if m.get("geometry")]
    return [[(el["lat"], el["lon"])]] if "lat" in el else []


class Frame:
    """Metri attorno a un punto: x verso est, y verso nord."""

    def __init__(self, lat: float, lon: float) -> None:
        self.lat, self.lon = lat, lon
        self.kx = 111320 * math.cos(math.radians(lat))

    def xy(self, pts) -> np.ndarray:
        a = np.asarray(pts, np.float64).reshape(-1, 2)
        return np.stack([(a[:, 1] - self.lon) * self.kx, (a[:, 0] - self.lat) * 111320], axis=1)

    def geo(self, x: float, y: float) -> tuple[float, float]:
        return self.lat + y / 111320, self.lon + x / self.kx


def _densify(line: list, step: float = 15.0) -> np.ndarray:
    """Punti (lat, lon) lungo una linea, ogni ~15 m: così una strada lunga «sta» in ogni punto."""
    a = np.asarray(line, np.float64)
    if len(a) < 2:
        return a
    out = [a[:1]]
    for p, q in zip(a[:-1], a[1:]):
        d = math.hypot((q[0] - p[0]) * 111320, (q[1] - p[1]) * 111320 * math.cos(math.radians(p[0])))
        n = max(1, int(d / step))
        out.append(p + (q - p) * (np.arange(1, n + 1) / n)[:, None])
    return np.concatenate(out)


def fetch(box, anchor: str, kinds: list[str], job=None):
    """(punti di partenza, {tipo: punti lat/lon}) nel riquadro (sud, nord, ovest, est), a riquadri piccoli."""
    s, n, w, e = box
    # gli elementi anche un po' oltre il riquadro: la vista guarda lontano
    parts = tiles((s - 0.02, n + 0.02, w - 0.035, e + 0.035))
    if len(parts) > 220:
        raise RuntimeError("the area is too large for a map search: name a district or give a smaller radius")
    wanted = sorted(set(kinds) | {anchor})
    elements: dict = {}
    todo = [(t, kind) for t in parts for kind in wanted]
    for k, (t, kind) in enumerate(todo):  # richieste piccole: i server le reggono e restano in memoria
        if job is not None:
            job.update(0.6 + 0.05 * k / len(todo), f"asking OpenStreetMap, request {k + 1} of {len(todo)}")
        bb = f"({t[0]:.5f},{t[2]:.5f},{t[1]:.5f},{t[3]:.5f})"
        for el in overpass("[out:json][timeout:120];(" + "".join(f"nwr{f}{bb};" for f in KINDS[kind]) + ");out geom;"):
            elements[el["type"], el["id"]] = el
    anchors, lines = [], {k: [] for k in kinds}
    for el in elements.values():
        tags, shapes = el.get("tags") or {}, [x for x in _shapes(el) if x]
        if not shapes:
            continue
        if _matches(tags, anchor):
            pts = np.concatenate([np.asarray(x) for x in shapes])
            lat, lon = float(pts[:, 0].mean()), float(pts[:, 1].mean())
            if s <= lat <= n and w <= lon <= e:
                anchors.append({"lat": lat, "lon": lon, "shape": shapes[0], "name": tags.get("name", ""), "tags": tags})
        for kind in lines:
            if _matches(tags, kind):
                lines[kind] += [_densify(x) for x in shapes]
    return anchors, {k: np.concatenate(v) if v else np.zeros((0, 2)) for k, v in lines.items()}


# elementi che nella vista si stendono da un lato all'altro; gli altri sono punti (una chiesa, una torre)
EXTENDED = {"wide_road", "street", "garages", "open_ground", "forest", "railway", "tram", "industrial"}
BINS = 72  # direzioni di 5 gradi


def _by_direction(fr: Frame, pts: np.ndarray, lo: float, hi: float):
    """Per ogni direzione: la distanza più vicina e più lontana a cui l'elemento c'è, tra lo e hi."""
    near_d, far_d = np.full(BINS, np.inf), np.full(BINS, -np.inf)
    if len(pts):
        box = (np.abs(pts[:, 0] - fr.lat) < 1.25 * hi / 111320) & (np.abs(pts[:, 1] - fr.lon) < 1.25 * hi / fr.kx)
        xy = fr.xy(pts[box])
        r = np.hypot(xy[:, 0], xy[:, 1])
        band = (r >= lo * 0.85) & (r <= hi * 1.15)
        k = (np.degrees(np.arctan2(xy[band, 0], xy[band, 1])) % 360 / (360 / BINS)).astype(int) % BINS
        np.minimum.at(near_d, k, r[band])
        np.maximum.at(far_d, k, r[band])
    return near_d, far_d


def score_anchor(anchor: dict, features: dict, wanted: list[dict], sector: float = 30.0):
    """La direzione di sguardo che spiega meglio la scena: (punteggio 0..1, direzione, elementi trovati).

    Un elemento esteso deve coprire la visuale da un lato all'altro; un punto deve stare vicino al centro.
    Gli elementi estesi contano anche per l'ordine: quello dichiarato più vicino deve stare davanti al successivo.
    """
    fr = Frame(anchor["lat"], anchor["lon"])
    half = int(round(sector / (360 / BINS)))
    offs = np.arange(-half, half + 1)
    window = (np.arange(BINS)[:, None] + offs[None, :]) % BINS  # (direzione, spicchi nella visuale)
    closeness = 1 - np.abs(offs) / (half + 1)
    total, weights = np.zeros(BINS), 0.0
    data = []
    for c in wanted:
        near_d, far_d = _by_direction(fr, features.get(c["kind"], np.zeros((0, 2))), float(c["min"]), float(c["max"]))
        seen = np.isfinite(near_d)
        if c["kind"] in EXTENDED:
            # un buco di una direzione sola non conta: le linee sono campionate
            solid = seen | (np.roll(seen, 1) & np.roll(seen, -1))
            col = solid[window].mean(axis=1)
        else:
            col = (seen[window] * closeness[None, :]).max(axis=1)
        w = float(c.get("weight") or 1)
        total += w * col
        weights += w
        data.append((c, col, near_d, far_d))
    if not weights:
        return 0.0, 0, []
    order = sorted((d for d in data if d[0]["kind"] in EXTENDED), key=lambda d: float(d[0]["min"]) + float(d[0]["max"]))
    for (ca, _, near_a, _), (cb, _, _, far_b) in zip(order, order[1:]):
        both = np.isfinite(near_a) & np.isfinite(far_b)
        col = (both & (near_a < far_b - 10))[window].mean(axis=1)
        w = 0.5 * (float(ca.get("weight") or 1) + float(cb.get("weight") or 1))
        total += w * col
        weights += w
    total /= weights
    top = total.max()
    good = np.flatnonzero(total >= top - 1e-6)
    z = np.exp(2j * np.pi * good / BINS).mean()
    i = int(good[np.argmin(np.abs(np.angle(np.exp(2j * np.pi * good / BINS) / (z if abs(z) > 1e-9 else 1))))])
    found = []
    for c, col, near_d, _ in data:
        inside = near_d[window[i]]
        ok = col[i] > 0.3
        found.append({"kind": c["kind"], "found": bool(ok), "cover": round(float(col[i]), 2),
                      "distance": int(np.median(inside[np.isfinite(inside)])) if ok else None})
    return float(total[i]), int(i * 360 / BINS), found


def search(box, anchor: str, wanted: list[dict], job=None, limit: int = 12) -> tuple[list[dict], int]:
    wanted = [c for c in wanted if c.get("kind") in KINDS]
    if job is not None:
        job.update(0.6, "asking OpenStreetMap for the area")
    anchors, features = fetch(box, anchor, sorted({c["kind"] for c in wanted}), job)
    out = []
    for k, a in enumerate(anchors):
        if job is not None and k % 25 == 0:
            job.update(0.65 + 0.2 * k / max(1, len(anchors)), f"comparing {anchor} {k + 1} of {len(anchors)}")
        score, bearing, found = score_anchor(a, features, wanted)
        out.append({**a, "score": score, "bearing": bearing, "found": found})
    out.sort(key=lambda x: -x["score"])
    return out[:limit], len(anchors)


# --- la vista prevista dalla mappa -------------------------------------------

def surroundings(lat: float, lon: float, radius: int = 450) -> list[dict]:
    q = (f"[out:json][timeout:120];(way[\"building\"](around:{radius},{lat},{lon});way[\"highway\"](around:{radius},{lat},{lon});"
         f"way[\"natural\"=\"water\"](around:{radius * 3},{lat},{lon}););out geom;")
    out = []
    for el in overpass(q):
        tags = el.get("tags") or {}
        kind = "building" if "building" in tags else "water" if tags.get("natural") == "water" else "road"
        try:
            levels = float(str(tags.get("building:levels", "")).split(";")[0])
        except ValueError:
            levels = 2.0 if tags.get("building") in ("garage", "garages", "shed") else 4.0
        try:
            height = float(str(tags.get("height", "")).split()[0])
        except (ValueError, IndexError):
            height = 1.0 if tags.get("building") in ("garage", "garages") else 3.1 * levels
        width = {"motorway": 30, "trunk": 28, "primary": 20, "secondary": 14}.get(tags.get("highway"), 7)
        for line in _shapes(el):
            out.append({"kind": kind, "pts": line, "height": height, "width": width, "levels": levels, "tags": tags})
    return out


def render_view(items: list[dict], cam: dict, size: tuple[int, int] = (900, 1200)) -> np.ndarray:
    """La scena come la vedrebbe la fotocamera: `cam` = lat, lon, height, bearing, pitch, focal (in larghezze)."""
    w, h = size
    fr = Frame(cam["lat"], cam["lon"])
    b, p = math.radians(cam["bearing"]), math.radians(cam.get("pitch", -8))
    fwd = np.array([math.sin(b) * math.cos(p), math.cos(b) * math.cos(p), math.sin(p)])
    right = np.array([math.cos(b), -math.sin(b), 0.0])
    up = np.cross(right, fwd)
    f = cam.get("focal", 1.1) * w
    img = np.full((h, w, 3), (60, 48, 40), np.uint8)
    hy = int(h / 2 + f * math.tan(p))
    img[max(0, min(h, hy)):] = (96, 110, 118)
    eye = np.array([0.0, 0.0, cam["height"]])

    def project(pts: np.ndarray):
        q = (pts - eye) @ np.stack([right, up, fwd], axis=1)
        # ritaglio sul piano vicino, per non ribaltare ciò che sta dietro
        out = []
        for i in range(len(q)):
            a, c = q[i], q[(i + 1) % len(q)]
            if a[2] > 2:
                out.append(a)
            if (a[2] > 2) != (c[2] > 2):
                out.append(a + (c - a) * (2 - a[2]) / (c[2] - a[2]))
        if len(out) < 3:
            return None, 0.0
        o = np.array(out)
        xy = np.stack([w / 2 + f * o[:, 0] / o[:, 2], h / 2 - f * o[:, 1] / o[:, 2]], axis=1)
        return np.clip(xy, -4 * w, 4 * w).astype(np.int32), float(o[:, 2].mean())

    faces = []
    for it in items:
        xy = fr.xy(it["pts"])
        if it["kind"] == "road" and len(xy) > 1:
            for a, c in zip(xy[:-1], xy[1:]):
                d = c - a
                n = np.array([-d[1], d[0]]) / (np.linalg.norm(d) + 1e-9) * it["width"] / 2
                quad = np.array([[*(a + n), 0], [*(c + n), 0], [*(c - n), 0], [*(a - n), 0]])
                poly, z = project(quad)
                if poly is not None:
                    faces.append((1e7 + z, poly, (70, 70, 74), None))
        elif it["kind"] == "water" and len(xy) > 2:
            poly, z = project(np.c_[xy, np.zeros(len(xy))])
            if poly is not None:
                faces.append((2e7 + z, poly, (130, 100, 40), None))
        elif it["kind"] == "building" and len(xy) > 2:
            top = it["height"]
            for a, c in zip(xy, np.roll(xy, -1, axis=0)):
                poly, z = project(np.array([[*a, 0], [*c, 0], [*c, top], [*a, top]]))
                if poly is not None:
                    shade = 110 + int(60 * abs(math.sin(math.atan2(*(c - a)[::-1]))))
                    faces.append((z, poly, (shade - 20, shade, shade + 12), (30, 30, 30)))
            poly, z = project(np.c_[xy, np.full(len(xy), top)])
            if poly is not None:
                faces.append((z - 0.1, poly, (200, 196, 190), (60, 60, 60)))
    for _, poly, fill, edge in sorted(faces, key=lambda x: -x[0]):
        cv2.fillPoly(img, [poly], fill, cv2.LINE_AA)
        if edge:
            cv2.polylines(img, [poly], True, edge, 1, cv2.LINE_AA)
    return img


def plan_view(lat: float, lon: float, bearing: float, size=(780, 1400), scale: float = 1 / 0.7) -> np.ndarray:
    """La pianta di un candidato con la direzione di sguardo in alto, da confrontare con la foto."""
    q = ("[out:json][timeout:120];(" + "".join(f"nwr{f}(around:1200,{lat},{lon});" for f in (
        '["building"]', '["highway"~"^(motorway|trunk|primary|secondary|tertiary|residential)$"]', '["natural"="water"]',
        '["amenity"="place_of_worship"]', '["landuse"~"^(grass|meadow|garages|forest)$"]', '["natural"="wood"]',
        '["leisure"="park"]', '["railway"="rail"]')) + ");out geom;")
    els = overpass(q)
    fr = Frame(lat, lon)
    b = math.radians(bearing)
    w, h = size
    img = np.full((h, w, 3), (70, 95, 80), np.uint8)

    def px(line):
        xy = fr.xy(line)
        right = xy[:, 0] * math.cos(b) - xy[:, 1] * math.sin(b)
        ahead = xy[:, 0] * math.sin(b) + xy[:, 1] * math.cos(b)
        return np.stack([w / 2 + right * scale, h * 0.84 - ahead * scale], axis=1).astype(np.int32)

    def order(e):
        t = e.get("tags") or {}
        return 0 if "landuse" in t or "leisure" in t else 1 if t.get("natural") else 2 if "highway" in t else 3

    for e in sorted(els, key=order):
        t = e.get("tags") or {}
        for line in _shapes(e):
            if not line:
                continue
            p = px(line)
            if "highway" in t:
                width = {"motorway": 75, "trunk": 40, "primary": 28, "secondary": 18, "tertiary": 14}.get(t["highway"], 8)
                cv2.polylines(img, [p], False, (150, 150, 150), width, cv2.LINE_AA)
            elif "railway" in t:
                cv2.polylines(img, [p], False, (20, 20, 20), 4, cv2.LINE_AA)
            elif t.get("natural") == "water" and len(p) > 2:
                cv2.fillPoly(img, [p], (130, 90, 30))
            elif t.get("amenity") == "place_of_worship":
                c = p.mean(axis=0).astype(int)
                cv2.circle(img, (int(c[0]), int(c[1])), 14, (60, 255, 60), -1)
            elif "building" in t and len(p) > 2:
                garage = t["building"] in ("garage", "garages")
                cv2.fillPoly(img, [p], (130, 140, 190) if garage else (170, 170, 175))
            elif len(p) > 2:
                cv2.fillPoly(img, [p], (110, 135, 140) if t.get("landuse") == "garages" else (60, 130, 60))
    cv2.circle(img, (w // 2, int(h * 0.84)), 10, (0, 220, 255), -1)
    cv2.circle(img, (w // 2, int(h * 0.84) + 130), 40, (0, 0, 255), 3)
    return img


def model_scene(items: list[dict], lat: float, lon: float, bearing: int, name: str) -> dict:
    """Gli edifici della mappa in 3D, da girare."""
    fr = Frame(lat, lon)
    sc = cm.scene(name, "Buildings from the map around the candidate; the orange line is the viewing direction. Drag to turn.",
                  yaw=bearing, pitch=40)
    k = 1.6 / 350
    for it in items:
        xy = fr.xy(it["pts"])
        if np.abs(xy.mean(axis=0)).max() > 380 or len(xy) < 2:
            continue
        ground = [[float(x * k), 0.0, float(-y * k)] for x, y in xy]
        if it["kind"] == "building" and len(xy) > 2:
            top = [[p[0], float(it["height"] * k * 1.6), p[2]] for p in ground]
            sc["lines"].append({"pts": top + top[:1], "color": "#5CD6F0", "width": 1})
            for i in range(0, len(top), max(1, len(top) // 6)):
                sc["lines"].append({"pts": [ground[i], top[i]], "color": "#2A8FB0", "width": 1})
        elif it["kind"] == "road":
            sc["lines"].append({"pts": ground, "color": "#86A0B6", "width": 2 if it["width"] > 10 else 1})
        elif it["kind"] == "water":
            sc["lines"].append({"pts": ground, "color": "#3D7BFF", "width": 2})
    b = math.radians(bearing)
    sc["lines"].append({"pts": [[-math.sin(b) * 0.5, 0.3, math.cos(b) * 0.5], [math.sin(b) * 1.2, 0, -math.cos(b) * 1.2]],
                        "color": "#FF9F43", "width": 3})
    sc["points"].append({"p": [-math.sin(b) * 0.5, 0.3, math.cos(b) * 0.5], "color": "#FF9F43", "size": 6, "label": "camera side"})
    return sc


# --- punto di scatto ----------------------------------------------------------

def resect(points: list[dict], size: tuple[int, int], guess: dict) -> dict:
    """`points`: [{u, v (frazioni dell'immagine), lat, lon, h (m da terra)}] → dove stava la fotocamera.

    Incognite: posizione, altezza, direzione, inclinazione, rollio e focale.
    """
    if len(points) < 4:
        raise ValueError("mark at least four points on the picture and on the map")
    w, h = size
    fr = Frame(float(np.mean([p["lat"] for p in points])), float(np.mean([p["lon"] for p in points])))
    X = np.c_[fr.xy([(p["lat"], p["lon"]) for p in points]), [float(p.get("h") or 0) for p in points]]
    uv = np.array([(p["u"] * w, p["v"] * h) for p in points])

    def residuals(q):
        x, y, z, b, pt, roll, f = q
        fwd = np.array([math.sin(b) * math.cos(pt), math.cos(b) * math.cos(pt), math.sin(pt)])
        right = np.array([math.cos(b), -math.sin(b), 0.0])
        up = np.cross(right, fwd)
        right, up = right * math.cos(roll) + up * math.sin(roll), up * math.cos(roll) - right * math.sin(roll)
        c = (X - np.array([x, y, z])) @ np.stack([right, up, fwd], axis=1)
        depth = np.maximum(c[:, 2], 1.0)
        pred = np.stack([w / 2 + f * w * c[:, 0] / depth, h / 2 - f * w * c[:, 1] / depth], axis=1)
        return np.r_[((pred - uv) / (0.012 * w)).ravel(), np.where(c[:, 2] < 1, 100.0, 0.0), (f - 1.2) / 0.8, roll / 0.05]

    g = fr.xy([(guess["lat"], guess["lon"])])[0]
    best = None
    for db in range(0, 360, 45):
        b = math.radians(guess.get("bearing", 0) + db)
        for back in (60, 150, 300):
            q0 = [g[0] - math.sin(b) * back, g[1] - math.cos(b) * back, 25, b, -0.15, 0.0, 1.2]
            r = least_squares(residuals, q0, loss="soft_l1", x_scale=[50, 50, 10, 0.3, 0.1, 0.05, 0.3],
                              bounds=([-5000, -5000, 1.5, -10, -1.2, -0.3, 0.4], [5000, 5000, 250, 16, 0.6, 0.3, 6]),
                              max_nfev=150)
            if best is None or r.cost < best.cost:
                best = r
    x, y, z, b, pt, roll, f = (float(v) for v in best.x)
    lat, lon = fr.geo(x, y)
    err = float(np.sqrt(np.mean(residuals(best.x)[:2 * len(points)] ** 2)) * 0.012 * w)
    # quanto è incerto: dallo jacobiano
    J = best.jac
    cov = np.linalg.pinv(J.T @ J) * max(1.0, 2 * best.cost / max(1, len(best.fun) - 7))
    sd = np.sqrt(np.clip(np.diag(cov), 0, None))
    return {"lat": round(lat, 6), "lon": round(lon, 6), "height": round(z, 1), "height_sd": round(float(sd[2]), 1),
            "ground_sd": round(float(math.hypot(sd[0], sd[1])), 1), "floor": max(1, int(round((z - 1.5) / 3.0)) + 1),
            "bearing": round(math.degrees(b) % 360, 1), "pitch": round(math.degrees(pt), 1), "focal": round(f, 2),
            "error_px": round(err, 1)}
