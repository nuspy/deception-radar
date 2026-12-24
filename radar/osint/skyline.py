"""Riconoscere il posto dal profilo dell'orizzonte (montagne, colline).

Il profilo cielo/terra della foto si confronta con quello che si vedrebbe, secondo le quote del terreno,
da ogni punto della zona, in ogni direzione e con diverse ampiezze di obiettivo. Quote: «terrain tiles»
pubbliche (formato terrarium, da SRTM e altri rilievi aperti). Serve un orizzonte con della forma: in
pianura non dice niente.
"""
from __future__ import annotations

import math

import cv2
import numpy as np
import requests

from ..config import DATA_DIR

TILES = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"
R_EARTH = 6371000.0
STEP = 0.5  # gradi di azimut
AZ = np.arange(0, 360, STEP)
FOVS = (30.0, 40.0, 48.0, 55.0, 63.0, 70.0, 80.0)


class Terrain:
    """Quote su una griglia regolare in metri attorno a (lat, lon): `z[riga, colonna]`, riga 0 a sud."""

    def __init__(self, lat: float, lon: float, z: np.ndarray, cell: float) -> None:
        self.lat, self.lon, self.z, self.cell = lat, lon, z.astype(np.float32), cell
        self.half = (z.shape[0] - 1) * cell / 2
        self.kx = 111320 * math.cos(math.radians(lat))

    def height(self, x, y):
        col = (np.asarray(x) + self.half) / self.cell
        row = (np.asarray(y) + self.half) / self.cell
        n = self.z.shape[0] - 1
        col, row = np.clip(col, 0, n - 1e-3), np.clip(row, 0, n - 1e-3)
        i, j = row.astype(np.int64), col.astype(np.int64)
        fi, fj = row - i, col - j
        z = self.z
        return ((z[i, j] * (1 - fj) + z[i, j + 1] * fj) * (1 - fi)
                + (z[i + 1, j] * (1 - fj) + z[i + 1, j + 1] * fj) * fi)

    def geo(self, x: float, y: float) -> tuple[float, float]:
        return self.lat + y / 111320, self.lon + x / self.kx


def _tile(z: int, x: int, y: int) -> np.ndarray:
    cache = DATA_DIR / "terrain" / f"{z}_{x}_{y}.png"
    if not cache.is_file():
        r = requests.get(TILES.format(z=z, x=x, y=y), timeout=60)
        r.raise_for_status()
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(r.content)
    bgr = cv2.imdecode(np.frombuffer(cache.read_bytes(), np.uint8), cv2.IMREAD_COLOR).astype(np.float32)
    return bgr[:, :, 2] * 256 + bgr[:, :, 1] + bgr[:, :, 0] / 256 - 32768


def load_terrain(lat: float, lon: float, reach_m: float, job=None, zoom: int = 11) -> Terrain:
    """Le quote in un quadrato di lato 2·reach attorno al punto."""
    cell = max(60.0, reach_m / 1000)
    axis = np.arange(-reach_m, reach_m + cell, cell)
    kx = 111320 * math.cos(math.radians(lat))
    lats, lons = lat + axis / 111320, lon + axis / kx
    n = 2 ** zoom
    px = (lons + 180) / 360 * n * 256
    py = (1 - np.arcsinh(np.tan(np.radians(lats))) / math.pi) / 2 * n * 256
    tiles = {(x, y) for x in set((px // 256).astype(int)) for y in set((py // 256).astype(int))}
    if len(tiles) > 120:
        return load_terrain(lat, lon, reach_m, job, zoom - 1)
    data = {}
    for k, (x, y) in enumerate(sorted(tiles)):
        if job is not None:
            job.update(0.3 + 0.2 * k / len(tiles), f"reading the terrain heights {k + 1}/{len(tiles)}")
        data[x, y] = _tile(zoom, x % n, y)
    gx, gy = np.meshgrid(px, py)
    z = np.zeros(gx.shape, np.float32)
    tx, ty = (gx // 256).astype(int), (gy // 256).astype(int)
    for (x, y), tile in data.items():
        m = (tx == x) & (ty == y)
        z[m] = tile[(gy[m] % 256).astype(int), (gx[m] % 256).astype(int)]
    return Terrain(lat, lon, z, cell)


def horizon(t: Terrain, x: float, y: float, reach: float, eye: float = 2.0) -> np.ndarray:
    """Per ogni azimut: l'angolo (gradi) più alto del terreno visto dal punto."""
    d = np.geomspace(max(60.0, t.cell), reach, 220)
    az = np.radians(AZ)
    hx = x + np.sin(az)[:, None] * d[None, :]
    hy = y + np.cos(az)[:, None] * d[None, :]
    h0 = float(t.height(x, y)) + eye
    drop = d ** 2 / (2 * R_EARTH) * 0.87  # curvatura meno rifrazione
    return np.degrees(np.arctan((t.height(hx, hy) - h0 - drop[None, :]) / d[None, :])).max(axis=1)


def profile_from_mask(sky: np.ndarray) -> np.ndarray:
    """Per ogni colonna la riga dove finisce il cielo (NaN se la colonna non comincia con cielo)."""
    h, w = sky.shape
    first = np.argmax(~sky, axis=0).astype(np.float32)
    first[~sky[0]] = np.nan
    first[sky.all(axis=0)] = np.nan
    good = ~np.isnan(first)
    if good.sum() > 10:  # pali e rami sottili: mediana su una finestra
        v = np.interp(np.arange(w), np.flatnonzero(good), first[good]).astype(np.float32)
        k = max(3, w // 120) | 1
        pad = np.pad(v, k // 2, mode="edge")
        v = np.median(np.lib.stride_tricks.sliding_window_view(pad, k), axis=1).astype(np.float32)
        first = np.where(good, v, np.nan)
    return first


def _angles(rows: np.ndarray, width: int, height: int, fov: float):
    """Profilo in pixel → (azimut relativo, elevazione) in gradi, ricampionato ogni STEP."""
    f = width / 2 / math.tan(math.radians(fov) / 2)
    cols = np.flatnonzero(~np.isnan(rows))
    u = (cols - width / 2) / f
    az = np.degrees(np.arctan(u))
    el = np.degrees(np.arctan((height / 2 - rows[cols]) / f / np.sqrt(1 + u ** 2)))
    grid = np.arange(math.ceil(az.min() / STEP), math.floor(az.max() / STEP) + 1) * STEP
    return grid, np.interp(grid, az, el).astype(np.float32)


def _fit(horizons: np.ndarray, grid: np.ndarray, el: np.ndarray):
    """Per ogni punto: lo scarto minimo, la direzione e l'inclinazione che lo danno."""
    offs = np.round(grid / STEP).astype(int)
    idx = (np.arange(len(AZ))[:, None] + offs[None, :]) % len(AZ)
    best_e = np.full(len(horizons), np.inf)
    best_b = np.zeros(len(horizons))
    best_p = np.zeros(len(horizons))
    for i, hz in enumerate(horizons):
        diff = el[None, :] - hz[idx]
        mean = diff.mean(axis=1)
        err = np.sqrt(np.clip((diff ** 2).mean(axis=1) - mean ** 2, 0, None))
        k = int(np.argmin(err))
        best_e[i], best_b[i], best_p[i] = err[k], AZ[k], -mean[k]
    return best_e, best_b, best_p


def search(terrain: Terrain, rows: np.ndarray, size: tuple[int, int], radius_m: float, reach_m: float,
           job=None) -> list[dict]:
    """I punti entro `radius_m` dal centro da cui l'orizzonte somiglia di più al profilo della foto."""
    width, height = size
    step = max(150.0, radius_m / 22)
    axis = np.arange(-radius_m, radius_m + 1, step)
    pts = np.array([(x, y) for x in axis for y in axis if math.hypot(x, y) <= radius_m + 1])
    hz = []
    for k, (x, y) in enumerate(pts):
        if job is not None and k % 40 == 0:
            job.update(0.52 + 0.2 * k / len(pts), f"computing the horizon from {k + 1} of {len(pts)} places")
        hz.append(horizon(terrain, x, y, reach_m))
    hz = np.array(hz, np.float32)
    score = np.full(len(pts), np.inf)
    info = [None] * len(pts)
    for fov in FOVS:
        if job is not None:
            job.update(0.75, f"matching the skyline, lens {fov:.0f}°")
        grid, el = _angles(rows, width, height, fov)
        if len(grid) < 20 or el.std() < 0.25:
            continue
        err, bearing, pitch = _fit(hz, grid, el)
        rel = err / el.std()  # un profilo piatto si adatta ovunque: conta lo scarto rispetto alla sua forma
        for i in np.flatnonzero(rel < score):
            score[i] = rel[i]
            info[i] = (float(err[i]), float(bearing[i]), float(pitch[i]), fov)
    order = np.argsort(score)
    out: list[dict] = []
    for i in order:
        if info[i] is None or len(out) >= 8:
            break
        x, y = pts[i]
        if any(math.hypot(x - o["x"], y - o["y"]) < 3 * step for o in out):
            continue
        # rifinitura: attorno al punto, a passo più fitto
        best = (float(score[i]), float(x), float(y), info[i])
        grid, el = _angles(rows, width, height, info[i][3])
        fine = [(x + dx, y + dy) for dx in np.linspace(-step, step, 7) for dy in np.linspace(-step, step, 7)]
        err, bearing, pitch = _fit(np.array([horizon(terrain, a, b, reach_m) for a, b in fine], np.float32), grid, el)
        k = int(np.argmin(err))
        if err[k] / el.std() < best[0]:
            best = (float(err[k] / el.std()), float(fine[k][0]), float(fine[k][1]),
                    (float(err[k]), float(bearing[k]), float(pitch[k]), info[i][3]))
        s, bx, by, (e, b, p, fov) = best
        lat, lon = terrain.geo(bx, by)
        out.append({"x": bx, "y": by, "lat": round(lat, 5), "lon": round(lon, 5), "bearing": round(b, 1), "pitch": round(p, 1),
                    "fov": fov, "error_deg": round(e, 2), "match": round(max(0.0, 1 - s), 3)})
    return sorted(out, key=lambda o: -o["match"])


def predicted_rows(terrain: Terrain, sol: dict, size: tuple[int, int], reach_m: float) -> np.ndarray:
    """Il profilo previsto in pixel della foto, per sovrapporlo."""
    width, height = size
    f = width / 2 / math.tan(math.radians(sol["fov"]) / 2)
    hz = horizon(terrain, sol["x"], sol["y"], reach_m)
    u = (np.arange(width) - width / 2) / f
    az = (sol["bearing"] + np.degrees(np.arctan(u))) % 360
    el = np.interp(az, AZ, hz, period=360) - sol["pitch"]
    return height / 2 - np.tan(np.radians(el)) * f * np.sqrt(1 + u ** 2)
