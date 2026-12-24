"""Ricerca della scena sulla mappa e punto di scatto, con risposta nota."""
from __future__ import annotations

import math

import numpy as np

from radar.osint import mapsearch as ms


def test_scene_direction_is_found():
    fr = ms.Frame(55.75, 37.8)
    anchor = {"lat": 55.75, "lon": 37.8}
    feats = {"wide_road": np.array([fr.geo(x, 300) for x in range(-200, 201, 15)]),
             "church": np.array([fr.geo(-150, 900)])}
    wanted = [{"kind": "wide_road", "min": 200, "max": 500, "weight": 2}, {"kind": "church", "min": 600, "max": 1500}]
    score, bearing, found = ms.score_anchor(anchor, feats, wanted)
    assert score > 0.9 and min(bearing, 360 - bearing) <= 25 and all(f["found"] for f in found)
    score, _, _ = ms.score_anchor(anchor, {"wide_road": feats["wide_road"], "church": np.zeros((0, 2))}, wanted)
    assert score < 0.75


def test_camera_position_and_floor_are_recovered():
    fr = ms.Frame(55.75, 37.8)
    cam = np.array([20.0, -90.0, 31.0])  # undicesimo piano
    b, p, f, w, h = math.radians(12), math.radians(-12), 1.3, 1200, 1500
    fwd = np.array([math.sin(b) * math.cos(p), math.cos(b) * math.cos(p), math.sin(p)])
    right = np.array([math.cos(b), -math.sin(b), 0])
    up = np.cross(right, fwd)
    points = []
    for x, y, z in ((-30, 0, 12), (25, 5, 12), (60, 120, 0), (-80, 300, 8), (-150, 900, 30), (40, 60, 0)):
        c = np.array([x, y, z]) - cam
        u = 0.5 + f * np.dot(c, right) / np.dot(c, fwd)
        v = (h / 2 - f * w * np.dot(c, up) / np.dot(c, fwd)) / h
        lat, lon = fr.geo(x, y)
        points.append({"u": float(u), "v": float(v), "lat": lat, "lon": lon, "h": z})
    out = ms.resect(points, (w, h), {"lat": 55.7506, "lon": 37.8, "bearing": 0})
    got = fr.xy([(out["lat"], out["lon"])])[0]
    assert np.hypot(*(got - cam[:2])) < 6 and abs(out["height"] - 31) < 3 and out["floor"] in (10, 11, 12)


def test_skyline_gives_back_place_direction_and_lens():
    from radar.osint import skyline as sk
    cell = 100.0
    axis = np.arange(-20000, 20001, cell)
    x, y = np.meshgrid(axis, axis)
    rng = np.random.default_rng(3)
    z = np.zeros_like(x)
    for _ in range(60):
        cx, cy = rng.uniform(-18000, 18000, 2)
        z += rng.uniform(150, 1100) * np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * rng.uniform(500, 1500) ** 2))
    t = sk.Terrain(46.5, 8.0, z, cell)
    w, h = 1200, 800
    truth = {"x": 700.0, "y": -900.0, "bearing": 130.0, "pitch": 2.0, "fov": 55.0}
    rows = sk.predicted_rows(t, truth, (w, h), 14000).astype(np.float32)
    best = sk.search(t, rows, (w, h), 3000, 14000)[0]
    assert math.hypot(best["x"] - 700, best["y"] + 900) < 250
    assert abs((best["bearing"] - 130 + 180) % 360 - 180) < 3 and abs(best["fov"] - 55) <= 8
