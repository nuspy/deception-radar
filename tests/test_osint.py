"""Test di base dei calcoli del kit OSINT."""
from __future__ import annotations

import datetime as dt

import numpy as np

from radar.osint import sound, sun, where


def test_sun_at_noon_on_equator_at_equinox_is_overhead():
    alt, _ = sun.position(dt.datetime(2026, 3, 20, 12, 7), 0.0, 0.0)
    assert alt > 88


def test_shadow_gives_back_the_place():
    when = dt.datetime(2026, 6, 1, 10, 0)
    alt, az = sun.position(when, 47.5, 19.0)
    pts = sun.places(when, alt, az, hint=(47.0, 19.0), radius_km=200)
    assert any(abs(a - 47.5) < 0.5 and abs(b - 19.0) < 0.7 for a, b in pts)
    found = sun.times(when.date(), 47.5, 19.0, alt, az)
    assert any(x["utc"] in ("09:59", "10:00", "10:01") for x in found)


def test_doppler_fit_recovers_speed_and_distance():
    t = np.arange(0, 30, 0.128)
    f = sound.doppler_model([400.0, 80.0, 600.0, 12.0], t)
    fit = sound.fit_doppler(t, f, np.full(len(t), 5.0))
    assert abs(fit["speed_ms"] - 80) < 2 and abs(fit["distance_m"] - 600) < 30 and abs(fit["t_cpa"] - 12) < 0.3


def test_steady_tone_is_not_a_flyby():
    t = np.arange(0, 30, 0.128)
    assert sound.fit_doppler(t, np.full(len(t), 400.0), np.full(len(t), 5.0)) is None


def test_observer_is_beside_the_track(tmp_path):
    csv = tmp_path / "t.csv"
    t0 = dt.datetime(2026, 6, 1, 10, 0, tzinfo=dt.timezone.utc).timestamp()
    csv.write_text(f"time,lat,lon,alt,callsign\n{t0},47.5,18.99,300,X\n{t0 + 30},47.5,19.022,300,X\n", encoding="utf-8")
    out = where.observers(where.read_tracks(csv), {"t_cpa": 12.0, "distance_m": 600.0, "speed_kmh": 288.0}, t0)
    lats = sorted(p[0] for p in out[0]["points"])
    assert lats[0] < 47.5 < lats[1] and abs((lats[1] - 47.5) * 111320 - np.sqrt(600 ** 2 - 300 ** 2)) < 15
