"""Voli veri e posizione dai sorvoli.

1. Lo storico del giorno si legge dall'archivio pubblico di adsb.lol (ODbL, circa 3 GB al giorno) mentre
   arriva: si tengono solo i punti dentro la zona cercata, l'archivio non si salva.
2. Con due o più sorvoli misurati nell'audio si cercano insieme il punto di chi registra e l'ora di inizio
   della registrazione: ogni sorvolo deve corrispondere a un volo passato a quella distanza, a quella
   velocità e a quel momento.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import math
import tarfile

import numpy as np
import requests
from scipy.optimize import least_squares
from scipy.spatial import cKDTree

from ..config import DATA_DIR

API = "https://api.github.com/repos/adsblol/globe_history_{year}/releases/tags/v{day}-planes-readsb-{kind}"
C = 340.0
FT = 0.3048


class _Parts:
    """Le parti di un tar diviso, lette una dopo l'altra come un file solo."""

    def __init__(self, urls: list[str], total: int, job=None, span=(0.0, 1.0)) -> None:
        self.urls, self.total, self.job, self.span = list(urls), max(1, total), job, span
        self.resp = None
        self.done = 0

    def read(self, n: int = -1) -> bytes:
        out = b""
        while n < 0 or len(out) < n:
            if self.resp is None:
                if not self.urls:
                    break
                self.resp = requests.get(self.urls.pop(0), stream=True, timeout=120)
                self.resp.raise_for_status()
            chunk = self.resp.raw.read(1 << 20 if n < 0 else n - len(out))
            if not chunk:
                self.resp.close()
                self.resp = None
                continue
            out += chunk
            self.done += len(chunk)
            if self.job is not None:
                if self.job.cancel.is_set():
                    raise RuntimeError("canceled")
                self.job.update(self.span[0] + (self.span[1] - self.span[0]) * self.done / self.total,
                                f"reading the day's flights {self.done / 1e9:.2f} of {self.total / 1e9:.1f} GB")
        return out


def _day_assets(day: dt.date) -> tuple[list[str], int]:
    for kind in ("prod-0", "staging-0"):
        r = requests.get(API.format(year=day.year, day=day.strftime("%Y.%m.%d"), kind=kind), timeout=60)
        if r.status_code == 200:
            a = sorted(r.json().get("assets", []), key=lambda x: x["name"])
            if a:
                return [x["browser_download_url"] for x in a], sum(x["size"] for x in a)
    raise RuntimeError(f"no flight archive for {day} (adsb.lol publishes each day after it has ended)")


def bbox(lat: float, lon: float, radius_km: float) -> tuple[float, float, float, float]:
    d = radius_km / 111.0
    dl = d / max(0.2, math.cos(math.radians(lat)))
    return lat - d, lat + d, lon - dl, lon + dl


def parse_trace(data: dict, box) -> tuple[str, list] | None:
    """Una traccia di readsb → (nome del volo, [(epoca, lat, lon, quota m)]) dentro il riquadro."""
    t0 = data.get("timestamp") or 0
    s, n, w, e = box
    pts, call = [], None
    for row in data.get("trace") or []:
        lat, lon, alt = row[1], row[2], row[3]
        if len(row) > 8 and isinstance(row[8], dict) and row[8].get("flight"):
            call = row[8]["flight"].strip()
        if lat is None or lon is None or not isinstance(alt, (int, float)):
            continue
        if s <= lat <= n and w <= lon <= e:
            pts.append((t0 + row[0], lat, lon, alt * FT))
    if len(pts) < 2:
        return None
    return f"{call or data.get('r') or data.get('icao')} ({data.get('icao')})", pts


def fetch_day(day: dt.date, lat: float, lon: float, radius_km: float, job=None, span=(0.0, 1.0)) -> dict:
    """{volo: punti} del giorno (UTC) dentro la zona; resta in `sessions/flights` per le volte dopo."""
    cache = DATA_DIR / "flights" / f"{day.isoformat()}_{lat:.2f}_{lon:.2f}_{radius_km:.0f}.json.gz"
    if cache.is_file():
        with gzip.open(cache, "rt", encoding="utf-8") as f:
            return json.load(f)
    urls, total = _day_assets(day)
    box = bbox(lat, lon, radius_km)
    out: dict = {}
    with tarfile.open(fileobj=_Parts(urls, total, job, span), mode="r|") as tar:
        for member in tar:
            if "trace_full_" not in member.name or not member.isfile():
                continue
            raw = tar.extractfile(member).read()
            try:
                data = json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
                got = parse_trace(data, box)
            except (ValueError, OSError, KeyError, IndexError, TypeError):
                continue
            if got:
                out[got[0]] = got[1]
    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_suffix(".part")
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(out, f)
    tmp.replace(cache)
    return out


# --- i voli di tutto il mondo ------------------------------------------------

LOW = 8000.0  # oltre questa quota un aereo non si sente come un sorvolo
STEP = 8.0


def pack(tracks) -> dict:
    """(nome, punti) → campioni a bassa quota ogni 8 s, in pochi vettori: è il «mondo» in cui si cerca."""
    names, cols = [], [[], [], [], [], [], []]  # t, lat, lon, quota, velocità, tratto
    for name, pts in tracks:
        a = np.array(pts, np.float64)
        a = a[a[:, 3] <= LOW]
        if len(a) < 2:
            continue
        for seg in np.split(a, np.flatnonzero(np.diff(a[:, 0]) > 90) + 1):
            if len(seg) < 2 or seg[-1, 0] - seg[0, 0] < STEP:
                continue
            t = np.arange(seg[0, 0], seg[-1, 0], STEP)
            lat, lon, alt = (np.interp(t, seg[:, 0], seg[:, i]) for i in (1, 2, 3))
            v = np.hypot(np.gradient(lat) * 111320, np.gradient(lon) * 111320 * np.cos(np.radians(lat))) / STEP \
                if len(t) > 1 else np.zeros(len(t))
            for col, val in zip(cols, (t, lat, lon, alt, v, np.full(len(t), len(names)))):
                col.append(val)
            names.append(name)
    kinds = (np.float64, np.float32, np.float32, np.float32, np.float32, np.int32)
    out = {k: (np.concatenate(c).astype(d) if c else np.zeros(0, d))
           for k, c, d in zip(("t", "lat", "lon", "alt", "v", "leg"), cols, kinds)}
    out["names"] = np.array(names)
    return out


def fetch_world(day: dt.date, job=None, span=(0.0, 1.0)) -> dict:
    """I voli a bassa quota di tutto il mondo in un giorno (UTC); resta in `sessions/flights`."""
    cache = DATA_DIR / "flights" / f"{day.isoformat()}_world.npz"
    if cache.is_file():
        with np.load(cache) as z:
            return {k: z[k] for k in z.files}
    urls, total = _day_assets(day)
    world = (-90.0, 90.0, -180.0, 180.0)

    def tracks():
        with tarfile.open(fileobj=_Parts(urls, total, job, span), mode="r|") as tar:
            for member in tar:
                if "trace_full_" not in member.name or not member.isfile():
                    continue
                raw = tar.extractfile(member).read()
                try:
                    got = parse_trace(json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw), world)
                except (ValueError, OSError, KeyError, IndexError, TypeError):
                    continue
                if got:
                    yield got

    out = pack(tracks())
    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_name(cache.stem + ".part.npz")
    np.savez_compressed(tmp, **out)
    tmp.replace(cache)
    return out


def _cells(lat, lon, size: float):
    ilat = np.floor(lat / size).astype(np.int64)
    ilon = np.floor(lon * np.cos(np.radians((ilat + 0.5) * size)) / size).astype(np.int64)
    return ilat, ilon


def _pack_key(ilat, ilon, tb) -> np.ndarray:
    return ((ilat + 20000) * 100000 + ilon + 50000) * 100000 + tb + 10000


def _embed(lat, lon, t0, reach: float) -> np.ndarray:
    """Posto (in raggi d'ascolto) e ora d'inizio (in passi di 8 s) come un punto, per cercare i più vicini."""
    la, lo = np.radians(lat.astype(np.float64)), np.radians(lon.astype(np.float64))
    r = 6371000.0 / reach
    return np.stack([r * np.cos(la) * np.cos(lo), r * np.cos(la) * np.sin(lo), r * np.sin(la), t0 / 8.0], axis=1)


def candidates(events: list[dict], world: dict, window=None, job=None):
    """I posti e le ore del mondo dove, con gli stessi intervalli, è passato un aereo compatibile con ogni sorvolo.

    Unione per cella (grande quanto la distanza d'ascolto) e per fascia di 16 s dell'ora d'inizio. Ritorna
    (lat, lon, t0, quanti altri sorvoli concordano), i migliori davanti, senza doppioni.
    """
    bucket = 16.0
    size = float(np.clip((max(e["distance_m"] for e in events) + 1000) / 111320, 0.02, 0.08))
    picked = []
    for ev in events:
        # la quota dei voli è sul livello del mare: chi ascolta può stare in alto
        ok = np.flatnonzero((world["alt"] <= ev["distance_m"] + 1500)
                            & (np.abs(world["v"] - ev["speed_ms"]) <= 0.25 * ev["speed_ms"]))
        t0 = world["t"][ok] - (ev["t_heard"] - ev["distance_m"] / C)
        if window:
            keep = (t0 >= window[0]) & (t0 <= window[1])
            ok, t0 = ok[keep], t0[keep]
        picked.append((ok, t0))
    if any(not len(ok) for ok, _ in picked):
        return []
    origin = window[0] if window else min(t0.min() for _, t0 in picked)
    ref = int(np.argmin([len(ok) for ok, _ in picked]))
    ok, t0 = picked[ref]
    ilat, ilon = _cells(world["lat"][ok], world["lon"][ok], size)
    keys, first = np.unique(_pack_key(ilat, ilon, np.floor((t0 - origin) / bucket).astype(np.int64)), return_index=True)
    count = np.zeros(len(keys), np.int16)
    for e, (oke, t0e) in enumerate(picked):
        if e == ref:
            continue
        if job is not None:
            job.update(message=f"looking for places of the world that heard fly-by {e + 1} too")
        ila, ilo = _cells(world["lat"][oke], world["lon"][oke], size)
        base = np.unique(_pack_key(ila, ilo, np.floor((t0e - origin) / bucket).astype(np.int64)))
        hit = np.zeros(len(keys), bool)
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                for k in (-1, 0, 1):
                    hit |= np.isin(keys, base + (i * 100000 + j) * 100000 + k, assume_unique=True)
        count += hit
    good = np.flatnonzero(count >= min(len(events) - 1, max(1, int(count.max()))))
    if not len(good) or count.max() == 0:
        return []
    # classifica: per ogni candidato, quanto vicino (nello spazio e nell'ora) passa l'aereo di ogni altro sorvolo
    if job is not None:
        job.update(message=f"ranking {len(good)} candidate places")
    misfit = np.zeros(len(good))
    c = first[good]
    for e, (oke, t0e) in enumerate(picked):
        if e == ref:
            continue
        reach = events[e]["distance_m"] + events[ref]["distance_m"] + 300.0
        tree = cKDTree(_embed(world["lat"][oke], world["lon"][oke], t0e - origin, reach))
        d, _ = tree.query(_embed(world["lat"][ok[c]], world["lon"][ok[c]], t0[c] - origin, reach), distance_upper_bound=4.0)
        misfit += np.minimum(d, 4.0) ** 2
    good = good[np.argsort(misfit, kind="stable")]
    out, seen = [], {}
    for g in good:
        i = first[g]
        clat, clon, ct = float(world["lat"][ok[i]]), float(world["lon"][ok[i]]), float(t0[i])
        cell = (round(clat / (2 * size)), round(clon / (3 * size)), int(ct // 90))
        if cell not in seen:
            seen[cell] = True
            out.append((clat, clon, ct, int(count[g])))
    return out


def world_search(events: list[dict], world: dict, window=None, job=None, limit: int = 800) -> list[dict]:
    """Senza zona: si trovano i candidati in tutto il mondo e si risolve ciascuno in dettaglio."""
    found = candidates(events, world, window, job)
    if not found:
        return []
    order = np.argsort(world["t"], kind="stable")
    ts, lats, lons, alts, legs = (world[k][order] for k in ("t", "lat", "lon", "alt", "leg"))
    names = world["names"]
    last = max(e["t_heard"] for e in events)
    out: list[dict] = []
    for n, (clat, clon, t0, _) in enumerate(found[:limit]):
        if job is not None and n % 50 == 0:
            job.update(message=f"checking candidate place {n + 1} of {min(limit, len(found))}")
        a, b = np.searchsorted(ts, (t0 - 200, t0 + last + 200))
        near = a + np.flatnonzero((np.abs(lats[a:b] - clat) < 0.2) & (np.abs(lons[a:b] - clon) < 0.3))
        if len(near) < 4:
            continue
        near = near[np.argsort(legs[near], kind="stable")]
        cut = np.flatnonzero(np.diff(legs[near])) + 1
        tracks = {f"{names[legs[g[0]]]}#{legs[g[0]]}": list(zip(ts[g], lats[g], lons[g], alts[g]))
                  for g in np.split(near, cut) if len(g) >= 2}
        if len(tracks) < 2:
            continue
        for sol in solve(events, tracks, (clat, clon), 8.0, (t0 - 60, t0 + 60)):
            for f in sol["flights"]:
                f["flight"] = f["flight"].rsplit("#", 1)[0]
            if not any(abs(sol["lat"] - o["lat"]) < 0.01 and abs(sol["lon"] - o["lon"]) < 0.015
                       and abs(sol["t0"] - o["t0"]) < 30 for o in out):
                out.append(sol)
    out.sort(key=lambda s: (-s["matched"], s["rms"]))
    for o in out:
        o["candidates"] = len(found)
    return out[:12]


# --- posizione e ora dai sorvoli --------------------------------------------

def _legs(tracks: dict, lat0: float, lon0: float, window) -> list[dict]:
    """Ogni tratto continuo di un volo, ricampionato ogni 2 s, in metri attorno al centro."""
    kx = 111320 * math.cos(math.radians(lat0))
    legs = []
    for name, pts in tracks.items():
        a = np.array(pts, np.float64)
        cut = np.flatnonzero(np.diff(a[:, 0]) > 90) + 1
        for seg in np.split(a, cut):
            if len(seg) < 2 or (window and (seg[-1, 0] < window[0] or seg[0, 0] > window[1] + 3600)):
                continue
            t = np.arange(seg[0, 0], seg[-1, 0] + 1e-9, 2.0)
            if len(t) < 3:
                continue
            x = np.interp(t, seg[:, 0], (seg[:, 2] - lon0) * kx)
            y = np.interp(t, seg[:, 0], (seg[:, 1] - lat0) * 111320)
            z = np.interp(t, seg[:, 0], seg[:, 3])
            v = np.gradient(np.stack([x, y, z]), 2.0, axis=1)
            legs.append({"name": name, "t": t, "p": np.stack([x, y, z]), "speed": np.linalg.norm(v, axis=0)})
    return legs


def _closest(leg: dict, obs: np.ndarray, height: float = 0.0):
    """Per ogni punto osservatore: distanza minima, istante, velocità; valido solo se il minimo è interno al tratto."""
    p = leg["p"]
    d2 = (p[0][None, :] - obs[:, 0:1]) ** 2 + (p[1][None, :] - obs[:, 1:2]) ** 2 + (p[2][None, :] - height) ** 2
    i = np.argmin(d2, axis=1)
    inside = (i > 0) & (i < p.shape[1] - 1)
    j = np.clip(i, 1, p.shape[1] - 2)
    rows = np.arange(len(obs))
    y0, y1, y2 = d2[rows, j - 1], d2[rows, j], d2[rows, j + 1]
    off = np.clip(0.5 * (y0 - y2) / (y0 - 2 * y1 + y2 + 1e-9), -1, 1)
    d = np.sqrt(np.maximum(y1 - 0.25 * (y0 - y2) * off, 0))
    return d, leg["t"][j] + off * 2.0, leg["speed"][j], inside


def solve(events: list[dict], tracks: dict, center: tuple[float, float], radius_km: float,
          window: tuple[float, float] | None = None, job=None) -> list[dict]:
    """`events`: [{t_heard (s dall'inizio), distance_m, speed_ms}]. `window`: intervallo possibile (epoca) per
    l'inizio della registrazione. Ritorna le soluzioni, la migliore davanti."""
    lat0, lon0 = center
    kx = 111320 * math.cos(math.radians(lat0))
    step = max(500.0, radius_km * 1000 / 30)
    axis = np.arange(-radius_km * 1000, radius_km * 1000 + 1, step)
    obs = np.array([(x, y) for x in axis for y in axis if math.hypot(x, y) <= radius_km * 1000 + step])
    legs = _legs(tracks, lat0, lon0, window)
    cand: list[list] = [[] for _ in events]  # per evento: (indice punto, t0, peso, tratto)
    for k, leg in enumerate(legs):
        if job is not None and k % 50 == 0:
            job.update(message=f"matching flight {k} of {len(legs)}")
        d, tc, speed, inside = _closest(leg, obs)
        for e, ev in enumerate(events):
            tol = 0.4 * ev["distance_m"] + 200 + step
            sd = (d - ev["distance_m"]) / tol
            sv = (speed - ev["speed_ms"]) / (0.25 * ev["speed_ms"])
            t0 = tc + d / C - ev["t_heard"]
            ok = inside & (np.abs(sd) < 1.5) & (np.abs(sv) < 1.5)
            if window:
                ok &= (t0 >= window[0]) & (t0 <= window[1])
            for i in np.flatnonzero(ok):
                cand[e].append((int(i), float(t0[i]), float(np.exp(-sd[i] ** 2 - sv[i] ** 2)), k))
    # per ogni punto della griglia: ore di inizio su cui concordano più sorvoli
    by_point: dict = {}
    for e, rows in enumerate(cand):
        for i, t0, w, k in rows:
            by_point.setdefault(i, []).append((t0, w, e, k))
    tol_t = 6 + step / 150
    seeds: dict = {}
    for i, rows in by_point.items():
        rows.sort()
        for a, (t0, w, e, k) in enumerate(rows):
            best = {e: (w, k, t0)}
            for t1, w1, e1, k1 in rows[a + 1:]:
                if t1 - t0 > tol_t:
                    break
                if (e1 not in best or w1 > best[e1][0]) and all(k1 != v[1] for j, v in best.items() if j != e1):
                    best[e1] = (w1, k1, t1)
            if len(best) >= min(2, len(events)):
                key = tuple(sorted((j, v[1]) for j, v in best.items()))
                score = len(best) + sum(v[0] for v in best.values()) / len(best)
                if key not in seeds or score > seeds[key][0]:
                    seeds[key] = (score, i, float(np.median([v[2] for v in best.values()])))
    out = []
    for key, (score, i, t0) in sorted(seeds.items(), key=lambda kv: -kv[1][0])[:80]:
        pairs = list(key)

        def residuals(q, pairs=pairs, t0=t0):
            r = []
            for e, k in pairs:
                d, tc, speed, _ = _closest(legs[k], q[None, :2], q[3])
                ev = events[e]
                r += [(t0 + q[2] + ev["t_heard"] - (tc[0] + d[0] / C)) / 3.0,
                      (d[0] - ev["distance_m"]) / (0.25 * ev["distance_m"] + 100),
                      (speed[0] - ev["speed_ms"]) / (0.15 * ev["speed_ms"])]
            return np.array(r + [q[3] / 1500.0])  # la quota di chi ascolta, di solito bassa

        fit = least_squares(residuals, [obs[i][0], obs[i][1], 0.0, 100.0], loss="soft_l1", x_scale=[500, 500, 3, 100],
                            bounds=([-np.inf, -np.inf, -np.inf, -100], [np.inf, np.inf, np.inf, 3500]),
                            diff_step=1e-6, max_nfev=60)
        rms = float(np.sqrt(np.mean(residuals(fit.x) ** 2)))
        if rms > 1.5:
            continue
        x, y, shift, height = fit.x
        sol = {"lat": round(lat0 + y / 111320, 5), "lon": round(lon0 + x / kx, 5), "t0": float(t0 + shift), "height_m": int(round(height)),
               "rms": round(rms, 2), "matched": len(pairs),
               "flights": [{"event": e, "flight": legs[k]["name"]} for e, k in pairs],
               "path": [k for _, k in pairs]}
        if not any(abs(sol["lat"] - o["lat"]) < 0.01 and abs(sol["lon"] - o["lon"]) < 0.015 and abs(sol["t0"] - o["t0"]) < 30
                   for o in out):
            out.append(sol)
    out.sort(key=lambda s: (-s["matched"], s["rms"]))
    for s in out:
        s["paths"] = [[[float(lat0 + y / 111320), float(lon0 + x / kx)] for x, y in legs[k]["p"][:2, ::5].T]
                      for k in s.pop("path")]
    return out[:8]
