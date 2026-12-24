"""Posizione del sole (formule NOAA) e quello che se ne ricava da un'ombra."""
from __future__ import annotations

import datetime as dt
import math


def position(when: dt.datetime, lat: float, lon: float) -> tuple[float, float]:
    """(altezza sull'orizzonte, azimut da nord in senso orario) in gradi. `when` in UTC."""
    if when.tzinfo is not None:
        when = when.astimezone(dt.timezone.utc).replace(tzinfo=None)
    jd = (when - dt.datetime(2000, 1, 1, 12)).total_seconds() / 86400.0
    T = jd / 36525.0
    L0 = (280.46646 + T * (36000.76983 + 0.0003032 * T)) % 360
    M = math.radians((357.52911 + T * (35999.05029 - 0.0001537 * T)) % 360)
    C = (math.sin(M) * (1.914602 - T * (0.004817 + 0.000014 * T)) + math.sin(2 * M) * (0.019993 - 0.000101 * T)
         + math.sin(3 * M) * 0.000289)
    om = math.radians(125.04 - 1934.136 * T)
    lam = math.radians(L0 + C - 0.00569 - 0.00478 * math.sin(om))
    eps = math.radians(23.439291 - 0.0130042 * T + 0.00256 * math.cos(om))
    dec = math.asin(math.sin(eps) * math.sin(lam))
    ra = math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))
    gmst = (280.46061837 + 360.98564736629 * jd) % 360
    ha = math.radians((gmst + lon - math.degrees(ra)) % 360)
    la = math.radians(lat)
    alt = math.asin(math.sin(la) * math.sin(dec) + math.cos(la) * math.cos(dec) * math.cos(ha))
    az = math.atan2(-math.sin(ha), math.tan(dec) * math.cos(la) - math.sin(la) * math.cos(ha))
    return math.degrees(alt), math.degrees(az) % 360


def places(when: dt.datetime, elevation: float, azimuth: float | None = None, hint=None, radius_km: float = 500,
           tol_el: float = 1.0, tol_az: float = 10.0) -> list[tuple[float, float]]:
    """Punti della Terra dove in quel momento il sole ha quell'altezza (e azimut, se noto)."""
    out = []
    step = 1.0
    lats, lons = (-66.0, 72.0), (-180.0, 180.0)
    if hint:
        d = radius_km / 111.0
        step = max(0.05, d / 40)
        lats = (hint[0] - d, hint[0] + d)
        dl = d / max(0.2, math.cos(math.radians(hint[0])))
        lons = (hint[1] - dl, hint[1] + dl)
        tol_el = max(0.25, tol_el * min(1.0, step))
    la = lats[0]
    while la <= lats[1]:
        lo = lons[0]
        while lo <= lons[1]:
            al, az = position(when, la, lo)
            if abs(al - elevation) <= tol_el and (azimuth is None or abs((az - azimuth + 180) % 360 - 180) <= tol_az):
                out.append((round(la, 3), round((lo + 180) % 360 - 180, 3)))
            lo += step
        la += step
    return out


def times(date: dt.date, lat: float, lon: float, elevation: float, azimuth: float | None = None) -> list[dict]:
    """Le ore UTC di quel giorno in cui il sole, visto da lì, dà quell'ombra."""
    out, prev = [], None
    start = dt.datetime.combine(date, dt.time())
    for m in range(0, 1440):
        t = start + dt.timedelta(minutes=m)
        al, az = position(t, lat, lon)
        if prev is not None and (prev - elevation) * (al - elevation) <= 0 and prev != al and al > 0:
            if azimuth is None or abs((az - azimuth + 180) % 360 - 180) <= 20:
                out.append({"utc": t.strftime("%H:%M"), "azimuth": round(az, 1), "elevation": round(al, 1),
                            "side": "sun rising" if al > prev else "sun setting"})
        prev = al
    return out
