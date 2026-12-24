"""Dove e quando è stata registrata una scena: suoni, rumore degli aerei con le tracce di volo, ombre, meteo."""
from __future__ import annotations

import csv
import datetime as dt
import io
import math

import numpy as np
import requests

from ..ingest.file import read_audio
import cv2
from . import common as cm
from . import flights as fl
from . import geollm, investigator, mapsearch, objects, scene, segments, skyline, sound, sun, vlm
from .cases import kind_of
from ..llm import router

EARTH = 6371000.0


def _num(v):
    try:
        return float(str(v).replace(",", ".")) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def parse_when(v: str | None) -> dt.datetime | None:
    """Data e ora UTC («2026-12-24T14:30» o con fuso)."""
    if not v:
        return None
    t = dt.datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
    return t.astimezone(dt.timezone.utc).replace(tzinfo=None) if t.tzinfo else t


def read_tracks(path) -> dict[str, list[tuple[float, float, float, float]]]:
    """Tracce di volo da CSV (time, lat, lon, alt in metri o alt_ft, callsign): {volo: [(epoch, lat, lon, alt_m)]}."""
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    out: dict = {}
    for r in csv.DictReader(io.StringIO(text)):
        r = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
        pos = r.get("position", "").split(",")
        lat = _num(r.get("lat") or r.get("latitude") or (pos[0] if len(pos) == 2 else None))
        lon = _num(r.get("lon") or r.get("lng") or r.get("longitude") or (pos[1] if len(pos) == 2 else None))
        raw = r.get("time") or r.get("timestamp") or r.get("utc")
        if lat is None or lon is None or not raw:
            continue
        t = _num(raw)
        if t is None:
            t = parse_when(raw).replace(tzinfo=dt.timezone.utc).timestamp()
        if r.get("alt_ft") or r.get("altitude"):  # «altitude» negli export di FlightRadar24 è in piedi
            alt = (_num(r.get("alt_ft") or r.get("altitude")) or 0) * 0.3048
        else:
            alt = _num(r.get("alt") or r.get("alt_m")) or 0
        out.setdefault(r.get("callsign") or r.get("flight") or "flight", []).append((t, lat, lon, alt))
    for v in out.values():
        v.sort()
    return out


def _bearing(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return math.degrees(math.atan2(y, x)) % 360


def _ground(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * EARTH * math.asin(math.sqrt(h))


def _offset(lat, lon, bearing, meters) -> tuple[float, float]:
    d, b = meters / EARTH, math.radians(bearing)
    la, lo = math.radians(lat), math.radians(lon)
    la2 = math.asin(math.sin(la) * math.cos(d) + math.cos(la) * math.sin(d) * math.cos(b))
    lo2 = lo + math.atan2(math.sin(b) * math.sin(d) * math.cos(la), math.cos(d) - math.sin(la) * math.sin(la2))
    return math.degrees(la2), (math.degrees(lo2) + 180) % 360 - 180


def observers(tracks: dict, fit: dict, t_video0: float) -> list[dict]:
    """Dove può stare chi registra: di fianco alla rotta, alla distanza stimata, nel punto di passaggio."""
    want = t_video0 + fit["t_cpa"]
    out = []
    for name, pts in tracks.items():
        for a, b in zip(pts, pts[1:]):
            if a[0] <= want <= b[0] and b[0] > a[0]:
                k = (want - a[0]) / (b[0] - a[0])
                lat, lon, alt = (a[i] + (b[i] - a[i]) * k for i in (1, 2, 3))
                head = _bearing((a[1], a[2]), (b[1], b[2]))
                speed = _ground((a[1], a[2]), (b[1], b[2])) / (b[0] - a[0]) * 3.6
                ground = math.sqrt(max(0.0, fit["distance_m"] ** 2 - alt ** 2))
                out.append({"flight": name, "lat": lat, "lon": lon, "alt": alt, "heading": head, "speed_kmh": speed,
                            "speed_match": abs(speed - fit["speed_kmh"]) <= 0.25 * fit["speed_kmh"],
                            "below": alt > fit["distance_m"] * 1.15,
                            "points": [_offset(lat, lon, head + s, ground) for s in (90, -90)],
                            "path": [(p[1], p[2]) for p in pts]})
                break
    return sorted(out, key=lambda x: (x["below"], not x["speed_match"], abs(x["speed_kmh"] - fit["speed_kmh"])))


def weather(points: list[tuple[float, float]], when: dt.datetime) -> list[dict]:
    """Tempo registrato in quel giorno e ora (archivio open-meteo.com, senza chiave)."""
    d = when.date().isoformat()
    r = requests.get("https://archive-api.open-meteo.com/v1/archive", timeout=60, params={
        "latitude": ",".join(f"{p[0]:.3f}" for p in points), "longitude": ",".join(f"{p[1]:.3f}" for p in points),
        "start_date": d, "end_date": d, "hourly": "cloud_cover,precipitation,snowfall,temperature_2m", "timezone": "GMT"})
    r.raise_for_status()
    data = r.json()
    data = data if isinstance(data, list) else [data]
    out = []
    for p, x in zip(points, data):
        h = x.get("hourly") or {}
        out.append({"lat": p[0], "lon": p[1], **{k: (h.get(k) or [None] * 24)[when.hour]
                    for k in ("cloud_cover", "precipitation", "snowfall", "temperature_2m")}})
    return out


def weather_match(observed: str, w: dict) -> float:
    cloud, rain, snow = w.get("cloud_cover"), w.get("precipitation") or 0, w.get("snowfall") or 0
    if cloud is None:
        return 0.0
    if observed == "sunny":
        return max(0.0, 1 - cloud / 80) * (0.3 if rain > 0.2 else 1)
    if observed == "overcast":
        return min(1.0, cloud / 80)
    if observed == "rain":
        return 1.0 if rain > 0.2 else 0.1 * cloud / 100
    if observed == "snow":
        return 1.0 if snow > 0.05 else 0.0
    return 0.0


def _sun_scene(elevation: float, azimuth: float | None) -> dict:
    """Terreno, asta, ombra e direzione del sole: per confrontare a occhio con il video."""
    sc = cm.scene("Sun and shadow", "A vertical post, its shadow and the sun direction. N marks north.", yaw=30, pitch=30)
    for i in range(-4, 5):
        sc["lines"].append({"pts": [[i * 0.4, 0, -1.6], [i * 0.4, 0, 1.6]], "color": "#16304A", "width": 1})
        sc["lines"].append({"pts": [[-1.6, 0, i * 0.4], [1.6, 0, i * 0.4]], "color": "#16304A", "width": 1})
    az = math.radians(azimuth if azimuth is not None else 180)
    el = math.radians(max(1.0, elevation))
    sdir = (math.sin(az) * math.cos(el), math.sin(el), -math.cos(az) * math.cos(el))  # nord = -z
    length = min(2.2, 0.8 / math.tan(el))
    tip = [-math.sin(az) * length, 0.002, math.cos(az) * length]
    sun_p = [sdir[0] * 1.8, sdir[1] * 1.8, sdir[2] * 1.8]
    sc["lines"].append({"pts": [[0, 0, 0], [0, 0.8, 0]], "color": "#F4FAFF", "width": 5})
    sc["lines"].append({"pts": [[0, 0, 0], tip], "color": "#86A0B6", "width": 6})
    sc["lines"].append({"pts": [tip, [0, 0.8, 0], sun_p], "color": "#FF9F43", "width": 1})
    sc["points"].append({"p": sun_p, "color": "#FF9F43", "size": 12,
                         "label": f"sun {elevation:.0f}°" + ("" if azimuth is None else f", azimuth {azimuth:.0f}°")})
    sc["points"].append({"p": [0, 0, -1.7], "color": "#5CD6F0", "size": 4, "label": "N"})
    return sc


def _fit_scene(fit: dict) -> dict:
    sc = cm.scene("Engine tone", "Dots: the measured tone over time. Line: the fitted fly-by.", yaw=0, pitch=0)
    t0, t1 = fit["t"][0], fit["t"][-1]
    lo, hi = min(fit["f"]), max(fit["f"])

    def xy(t, f):
        return [-1.6 + 3.2 * (t - t0) / max(1e-6, t1 - t0), -0.8 + 1.6 * (f - lo) / max(1e-6, hi - lo), 0]

    sc["lines"].append({"pts": [xy(t, f) for t, f in zip(fit["t"], fit["fit"])], "color": "#FF9F43", "width": 2})
    sc["points"] += [{"p": xy(t, f), "color": "#5CD6F0", "size": 2} for t, f in zip(fit["t"][::2], fit["f"][::2])]
    sc["points"] += [{"p": xy(t0, hi), "color": "#86A0B6", "size": 1, "label": f"{hi:.0f} Hz"},
                     {"p": xy(t0, lo), "color": "#86A0B6", "size": 1, "label": f"{lo:.0f} Hz"}]
    return sc


def _language(audio: np.ndarray) -> tuple[str, float]:
    import whisper
    from ..audio import stt
    m = stt.model("small")
    mel = whisper.log_mel_spectrogram(whisper.pad_or_trim(audio.astype(np.float32)), n_mels=m.dims.n_mels).to(m.device)
    _, probs = m.detect_language(mel)
    lang = max(probs, key=probs.get)
    return lang, float(probs[lang])


def _writings(files, job) -> tuple[list[str], list]:
    """Le scritte in qualche fotogramma (insegne, cartelli): indizi sul luogo. E i fotogrammi presi."""
    visual = [(n, p) for n, p in files if kind_of(p) in ("video", "image")]
    if not visual:
        return [], []
    job.update(0.75, "reading signs in a few frames")
    stills = []
    for _, p in visual[:3]:
        if kind_of(p) == "image":
            stills.append(cm.imread(p))
        else:
            dur = cm.probe(p).get("duration") or 0
            stills += [f for _, f in cm.frames(p, every=max(1.0, dur / 6), max_side=1280)][:6]
    from .ocr import texts_in
    seen: dict = {}
    for f in stills:
        for h in texts_in(f):
            if h["conf"] > 0.8 and len(h["text"]) > 2:
                seen[h["text"]] = max(seen.get(h["text"], 0), h["conf"])
    return sorted(seen, key=lambda t: -seen[t]), stills


def _wav(path, x: np.ndarray) -> None:
    import wave
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sound.SR)
        w.writeframes((np.clip(x, -1, 1) * 32000).astype(np.int16).tobytes())


def _epoch(t: dt.datetime) -> float:
    return t.replace(tzinfo=dt.timezone.utc).timestamp()


def _triangulate(case, job, opt, passes, tracks_file, when, hint, radius, signals, tables, links, notes):
    """Con due o più sorvoli: dove si trovava chi registrava e a che ora ha cominciato."""
    if len(passes) < 2:
        notes.append(f"position and time need at least two fly-bys in the audio; found {len(passes)}")
        return None
    day = str(opt.get("flight_day") or "") or (when.date().isoformat() if when else "")
    window = None
    if when:  # ora nota: si cerca lì attorno
        window = (_epoch(when) - 600, _epoch(when) + 600)
    elif day:
        start = dt.datetime.fromisoformat(day)
        h0, h1 = _num(opt.get("hour_from")), _num(opt.get("hour_to"))
        window = (_epoch(start) + 3600 * (h0 or 0), _epoch(start) + 3600 * (24 if h1 is None else h1))
    events = [{"t_heard": p["t_heard"], "distance_m": p["distance_m"], "speed_ms": p["speed_ms"]} for p in passes]
    if not hint:
        sols, known = _worldwide(job, opt, events, tracks_file, day, window, notes)
        if known is None:
            return None
        return _solutions(sols, known, "worldwide", passes, tracks_file, signals, tables, links)
    if tracks_file is not None:
        tracks = read_tracks(tracks_file)
    elif day:
        try:
            tracks = fl.fetch_day(dt.date.fromisoformat(day), hint[0], hint[1], min(radius, 150) + 20, job, (0.35, 0.7))
        except (requests.RequestException, RuntimeError, OSError) as e:
            notes.append(f"flight data not available: {e}")
            return None
    else:
        notes.append("give the day of the recording, or a CSV with the flight tracks")
        return None
    job.update(0.72, "searching position and time that fit all the fly-bys")
    sols = fl.solve(events, tracks, hint, min(radius, 150), window, job)
    return _solutions(sols, len(tracks), "in the area", passes, tracks_file, signals, tables, links)


def _worldwide(job, opt, events, tracks_file, day, window, notes):
    """Zona sconosciuta: si cerca nei voli di tutto il mondo, giorno per giorno."""
    if tracks_file is not None:
        world = fl.pack(read_tracks(tracks_file).items())
        return fl.world_search(events, world, window, job), len(world["names"])
    if not day:
        notes.append("give the day of the recording (or a range of days): the flights of that day are needed")
        return [], None
    first = dt.date.fromisoformat(day)
    last = dt.date.fromisoformat(str(opt.get("flight_day_to") or day))
    days = [first + dt.timedelta(days=i) for i in range(min(7, max(1, (last - first).days + 1)))]
    sols, known = [], 0
    for k, d in enumerate(days):
        span = (0.35 + 0.35 * k / len(days), 0.35 + 0.35 * (k + 0.8) / len(days))
        try:
            world = fl.fetch_world(d, job, span)
        except (requests.RequestException, RuntimeError, OSError) as e:
            notes.append(f"flight data not available: {e}")
            continue
        known += len(world["names"])
        start = _epoch(dt.datetime.combine(d, dt.time()))
        h0, h1 = _num(opt.get("hour_from")), _num(opt.get("hour_to"))
        win = window if window and len(days) == 1 else (start + 3600 * (h0 or 0), start + 3600 * (24 if h1 is None else h1))
        sols += fl.world_search(events, world, win, job)
    sols.sort(key=lambda s: (-s["matched"], s["rms"]))
    return sols[:12], known or None


def _solutions(sols, known, scope, passes, tracks_file, signals, tables, links):
    signals.append(cm.signal(f"Flights searched {scope}", f"{known} flight(s)", min(1, known / 200), "info",
                             "from your CSV" if tracks_file is not None else
                             "from the adsb.lol archive (ODbL); not every aircraft transmits its position, and only "
                             "below 8000 m are kept worldwide"))
    if not sols:
        signals.append(cm.signal("Position and time from flights", "no combination fits", 0, "warn",
                                 "check the area and the day, or whether the sounds are really aircraft"))
        return None
    best = sols[0]
    rival = [s for s in sols[1:] if s["matched"] == best["matched"] and s["rms"] < max(0.5, 2 * best["rms"])]
    stamp = lambda s: dt.datetime.fromtimestamp(s["t0"], dt.timezone.utc).replace(tzinfo=None)  # noqa: E731
    signals.append(cm.signal(
        "Position and time from flights", f"{best['lat']}, {best['lon']} · start {stamp(best):%Y-%m-%d %H:%M:%S} UTC",
        1 / (1 + best["rms"]), "warn" if rival or best["matched"] < 3 else "ok",
        f"{best['matched']} fly-by(s) of {len(passes)} explained"
        + (f"; {len(rival)} other combination(s) fit almost as well" if rival else "")
        + ("; with only two, confirm with another clue" if best["matched"] < 3 else "")))
    tables.append({"name": "Positions and start times that fit the fly-bys",
                   "head": ["Lat", "Lon", "Start (UTC)", "Fly-bys", "Error", "Flights"],
                   "rows": [[s["lat"], s["lon"], f"{stamp(s):%Y-%m-%d %H:%M:%S}", s["matched"], s["rms"],
                             ", ".join(f"{f['event'] + 1}: {f['flight']}" for f in s["flights"])] for s in sols]})
    for s in sols[:3]:
        links.append({"label": f"{s['lat']}, {s['lon']} on OpenStreetMap",
                      "url": f"https://www.openstreetmap.org/?mlat={s['lat']}&mlon={s['lon']}#map=14/{s['lat']}/{s['lon']}"})
    return best["lat"], best["lon"], stamp(best), best["paths"]


def _investigate(case, job, opt, stills, tables, links, notes, out) -> dict | None:
    """La ricerca autonoma: capire la scena e decidere che cosa cercare."""
    if vlm.backend() is None:
        notes.append("Investigating by itself needs a vision model: assign one to “Location hypotheses” in Settings.")
        return None
    seen = [str(o.get("text", "")).strip() for o in opt.get("observations") or [] if str(o.get("text", "")).strip()]
    d = investigator.understand(case, stills[0][1], opt.get("area_name") or "", seen, job)
    out["images"] += d["images"]
    if d.get("looked"):
        tables.append({"name": "What each reference is, according to the model", "head": ["#", "What", "Distance m", "Reliable"],
                       "rows": [[x.get("n"), x.get("what"), str(x.get("distance_m")), "yes" if x.get("reliable") else "no"]
                                for x in d["looked"]]})
    tables.append({"name": "The scene from near to far", "head": ["Layer"], "rows": [[x] for x in d["layers"]]})
    tables.append({"name": "What is searched on the map, and why", "head": ["Feature", "From m", "To m", "Weight", "Why"],
                   "rows": [[f["kind"], f["min"], f["max"], f["weight"], f["why"]] for f in d["features"]]})
    if d["hypotheses"]:
        tables.append({"name": "Hypotheses of the model (verify them)", "head": ["Place", "Confidence", "For", "Against"],
                       "rows": [[h.get("place"), h.get("confidence"), "; ".join(map(str, h.get("supports") or [])),
                                 "; ".join(map(str, h.get("against") or []))] for h in d["hypotheses"][:5]]})
    notes += [f"Model ({d['model']}) doubt: {x}" for x in d["doubts"]]
    return d


def _check_candidates(case, job, stills, investigation, tables, notes, out) -> None:
    """Il modello confronta la foto con le piante dei primi candidati."""
    top = out["places"][:4]
    if not top:
        return
    job.update(0.9, "drawing the plans of the best candidates")
    plans = [mapsearch.plan_view(p["lat"], p["lon"], p["bearing"]) for p in top]
    for i, plan in enumerate(plans):
        out["images"].append({"file": cm.save(case, f"plan{i}.jpg", plan),
                              "caption": f"Candidate #{i + 1} from above, viewing direction up: compare the layers with the picture"})
    job.update(0.93, "the model compares the picture with the plans")
    try:
        d = investigator.verify(investigation["bright"], plans, top, job)
    except Exception as e:  # noqa: BLE001 - restano i punteggi della mappa
        notes.append(f"the model could not compare the candidates: {e}")
        return
    rank = [r for r in d.get("ranking") or [] if isinstance(r.get("candidate"), int) and 1 <= r["candidate"] <= len(top)]
    rank.sort(key=lambda r: -float(r.get("agreement") or 0))
    if rank:
        tables.insert(0, {"name": "The model compared the picture with the plans (verify by eye)",
                          "head": ["Candidate", "Agreement", "Agrees", "Disagrees"],
                          "rows": [[f"#{r['candidate']} {top[r['candidate'] - 1]['name']}", f"{float(r.get('agreement') or 0):.0%}",
                                    "; ".join(map(str, r.get("agrees") or [])), "; ".join(map(str, r.get("disagrees") or []))]
                                   for r in rank]})
        out["model_pick"] = top[rank[0]["candidate"] - 1]
    if d.get("verdict"):
        notes.append(f"Model's verdict on the candidates: {d['verdict']}")


def _compare_streetview(case, job, stills, tables, signals, out) -> None:
    """Le schermate di street view aggiunte dalla persona contro la foto: la conferma finale."""
    refs = {r["name"] for r in case.meta.get("inputs", []) if r.get("role") == "streetview"}
    views = [cm.imread(p) for n, p in case.inputs("image") if n in refs]
    if not views or not stills:
        return
    h = 900
    row = [cv2.resize(x, (int(x.shape[1] * h / x.shape[0]), h)) for x in (investigator.enhance(stills[0][1]), *views[-2:])]
    out["images"].insert(0, {"file": cm.save(case, "streetview.jpg", np.hstack(row), 2400),
                             "caption": "Your picture (brightened) next to the street-level views you added"})
    if vlm.backend() is None:
        return
    job.update(0.95, "comparing with the street-level views")
    d = investigator.compare(investigator.enhance(stills[0][1]), views[-3:], job)
    score = max(0.0, min(1.0, float(d.get("same_place") or 0)))
    signals.insert(0, cm.signal("Street view comparison", f"{score:.0%} same place according to the model", score,
                                "ok" if score > 0.6 else "warn", "the final judgement is yours"))
    tables.insert(0, {"name": "Street view against your picture", "head": ["Matches", "Differences", "Verdict"],
                      "rows": [["; ".join(map(str, d.get("matches") or [])), "; ".join(map(str, d.get("differences") or [])),
                                str(d.get("verdict", ""))]]})


def _stills(files) -> list[tuple[str, np.ndarray]]:
    """(media, fotogramma): le foto e, dei video, qualche vista."""
    out = []
    for k, (_, p) in enumerate(files):
        if kind_of(p) == "image":
            out.append((f"m{k}", cm.imread(p)))
        elif kind_of(p) == "video":
            dur = cm.probe(p).get("duration") or 0
            out += [(f"m{k}", f) for _, f in cm.frames(p, every=max(1.0, dur / 4), max_side=1600)][:4]
    return out[:6]


def _skyline(case, job, opt, files, hint, radius, signals, tables, links, scenes, notes, candidates) -> list[dict]:
    if not opt.get("skyline"):
        return []
    stills = _stills(files)
    if not stills or not hint:
        notes.append("the skyline search needs a picture and a search area (latitude, longitude, radius up to 40 km)")
        return []
    img = stills[0][1]
    h, w = img.shape[:2]
    job.update(0.25, "separating the sky from the land")
    traced = opt.get("skyline_points") or []
    if len(traced) >= 3:  # il profilo segnato a mano vale più di quello trovato dal programma
        u = np.array([p["u"] * w for p in traced])
        v = np.array([p["v"] * h for p in traced])
        o = np.argsort(u)
        rows = np.full(w, np.nan, np.float32)
        span = slice(int(u.min()), int(u.max()) + 1)
        rows[span] = np.interp(np.arange(w)[span], u[o], v[o])
    else:
        seg = scene.segment(img)
        names = scene._load()["seg"].config.id2label
        sky = np.isin(seg, [i for i, n in names.items() if str(n).split(",")[0].strip() == "sky"])
        rows = skyline.profile_from_mask(sky)
    if np.isfinite(rows).sum() < w * 0.3:
        notes.append("no clear skyline in this picture: trace it by hand on the case page")
        return []
    radius_m = min(40.0, radius) * 1000
    reach = 40000.0
    try:
        terrain = skyline.load_terrain(hint[0], hint[1], radius_m + reach, job)
    except requests.RequestException as e:
        notes.append(f"terrain heights not available: {e}")
        return []
    sols = skyline.search(terrain, rows, (w, h), radius_m, reach, job)
    if not sols:
        signals.append(cm.signal("Skyline", "too flat to tell places apart", 0, "warn",
                                 "mountains or hills are needed; a horizon of buildings does not count"))
        return []
    best = sols[0]
    close = sum(s["match"] > best["match"] - 0.05 for s in sols[1:])
    signals.insert(0, cm.signal("Skyline match", f"{best['lat']}, {best['lon']} looking {best['bearing']:.0f}°", best["match"],
                                "ok" if best["match"] > 0.75 and not close else "warn",
                                f"{best['match']:.0%} of the shape explained, lens about {best['fov']:.0f}°"
                                + (f"; {close} other place(s) fit almost as well" if close else "")))
    tables.append({"name": "Places whose horizon looks like the picture",
                   "head": ["Lat", "Lon", "Looking °", "Lens °", "Error °", "Match"],
                   "rows": [[s["lat"], s["lon"], s["bearing"], s["fov"], s["error_deg"], f"{s['match']:.0%}"] for s in sols]})
    images = []
    for i, s in enumerate(sols[:3]):
        pred = skyline.predicted_rows(terrain, s, (w, h), reach)
        view = img.copy()
        for line, color in ((rows, (240, 214, 92)), (pred, (67, 159, 255))):
            pts = np.array([(x, y) for x, y in enumerate(line) if np.isfinite(y)], np.int32)
            cv2.polylines(view, [pts], False, color, max(2, w // 500), cv2.LINE_AA)
        images.append({"file": cm.save(case, f"skyline{i}.jpg", view),
                       "caption": f"#{i + 1}: skyline of the picture (blue) and the one computed from {s['lat']}, {s['lon']} (orange)"})
        links.append({"label": f"Skyline #{i + 1} on the map",
                      "url": f"https://www.openstreetmap.org/?mlat={s['lat']}&mlon={s['lon']}#map=13/{s['lat']}/{s['lon']}"})
        links += [{"label": f"Skyline #{i + 1} {l['label']}", "url": l["url"]}
                  for l in investigator.panorama_links(s["lat"], s["lon"], s["bearing"])]
        candidates.append((s["lat"], s["lon"], f"model: skyline #{i + 1}"))
    # il terreno attorno al primo candidato, in 3D
    n = 90
    axis = np.linspace(-8000, 8000, n)
    gx, gy = np.meshgrid(best["x"] + axis, best["y"] - axis)
    z = terrain.height(gx, gy)
    rel = (z - z.min()) / max(1.0, z.max() - z.min())
    tex = cv2.applyColorMap((rel * 255).astype(np.uint8), cv2.COLORMAP_OCEAN)
    b = np.radians(best["bearing"])
    cv2.circle(tex, (n // 2, n // 2), 2, (67, 159, 255), -1)
    cv2.line(tex, (n // 2, n // 2), (int(n // 2 + 20 * np.sin(b)), int(n // 2 - 20 * np.cos(b))), (67, 159, 255), 1)
    path = cm.save(case, "terrain.png", cv2.resize(tex, (720, 720), interpolation=cv2.INTER_NEAREST))
    sc = cm.scene("Terrain around the best place", "16 × 16 km, north up; the orange dot and line are the viewpoint and "
                  "direction. Drag to turn.", yaw=-best["bearing"], pitch=35, tint=False,
                  surface={"cols": 64, "rows": 64, "texture": path, "aspect": 1.0,
                           "z": [round(float(v), 3) for v in cv2.resize(rel.astype(np.float32), (64, 64)).reshape(-1)]})
    scenes.insert(0, sc)
    return images


def _lookup(case, job, opt, clues, tables, signals, links, candidates, notes) -> None:
    box = None
    try:
        if _num(opt.get("lat")) is not None and _num(opt.get("lon")) is not None:
            box = fl.bbox(_num(opt["lat"]), _num(opt["lon"]), _num(opt.get("radius_km")) or 50)
        elif opt.get("area_name"):
            box = mapsearch.geocode(opt["area_name"])
    except requests.RequestException as e:
        notes.append(f"area not found: {e}")
    res = objects.investigate(clues, box, job)
    notes += res["errors"]
    tables.append({"name": "Clues looked up on the map" + (" (in your area)" if box else " (worldwide)"),
                   "head": ["Clue", "Places found", "Some addresses"],
                   "rows": [[k, len(v), "; ".join(dict.fromkeys(p["address"] for p in v if p["address"]))[:300]]
                            for k, v in res["found"].items()]})
    if not res["places"]:
        signals.append(cm.signal("Named clues", "not found on the map", 0, "warn", "OpenStreetMap is incomplete"))
        return
    best = res["places"][0]
    n = len([v for v in res["found"].values() if v])
    signals.append(cm.signal("Where the named clues meet", best["city"] or f"{best['lat']}, {best['lon']}",
                             len(best["clues"]) / max(1, n), "ok" if len(best["clues"]) == n and n > 1 else "warn",
                             f"{len(best['clues'])} of {n} clue(s) found there"))
    tables.append({"name": "Areas with the most clues together", "head": ["City or centre", "Clues", "Examples"],
                   "rows": [[p["city"] or f"{p['lat']}, {p['lon']}", f"{len(p['clues'])} of {n}", "; ".join(p["examples"])]
                            for p in res["places"]]})
    for i, p in enumerate(res["places"][:5]):
        candidates.append((p["lat"], p["lon"], f"model: {p['city'][:30]}" if i == 0 else "shadow"))
        links.append({"label": f"Clues area #{i + 1} on the map",
                      "url": f"https://www.openstreetmap.org/?mlat={p['lat']}&mlon={p['lon']}#map=12/{p['lat']}/{p['lon']}"})


def _picture(case, job, opt, files, signals, tables, links, scenes, notes, candidates) -> dict:
    out: dict = {"images": [], "query": opt.get("query"), "places": [], "vantage": None}
    stills = _stills(files)
    investigation = None
    if opt.get("investigate") and stills and not (opt.get("query") or {}).get("features"):
        try:
            investigation = _investigate(case, job, opt, stills, tables, links, notes, out)
        except Exception as e:  # noqa: BLE001 - senza il modello resta la ricerca a mano
            notes.append(f"the model did not answer: {e}")
        if investigation and investigation["features"]:
            out["query"] = {"anchor": investigation["anchor"], "features": investigation["features"],
                            "area_name": (investigation["area_names"] or [""])[0]}
    if opt.get("scene") and stills:
        job.update(0.45, "segmenting the picture (the first time the models are downloaded from Hugging Face)")
        found = [scene.analyse(case, img, mid, k) for k, (mid, img) in enumerate(stills[:4])]
        for f in found:
            out["images"] += f["images"]
        inv = scene.inventory(found)
        signals.append(cm.signal("Seen in the picture", ", ".join(x for x, _ in inv["parts"][:5]), min(1, len(inv["parts"]) / 12), "ok"))
        if inv["objects"]:
            signals.append(cm.signal("Objects found", ", ".join(f"{n}× {x}" for x, n in inv["objects"][:8]),
                                     min(1, len(inv["objects"]) / 10), "ok"))
        tables.append({"name": "Inventory of the picture", "head": ["What", "Share of the picture or count"],
                       "rows": [[x, f"{v:.1%}"] for x, v in inv["parts"]] + [[x, f"{n}×"] for x, n in inv["objects"]]})
        if opt.get("llm") and not opt.get("investigate"):
            job.update(0.55, "asking the model what place this can be")
            context = (f"Inventory: {inv}\nInvestigator's notes: "
                       f"{[o.get('text') for o in opt.get('observations') or []]}\nArea named by the investigator: "
                       f"{opt.get('area_name') or '(none)'}")
            try:
                d = scene.ask_model([s for _, s in stills], context, list(mapsearch.KINDS), job)
                if d:
                    tables.append({"name": "What the model makes of the picture (verify it)",
                                   "head": ["Place", "Confidence", "For", "Against"],
                                   "rows": [[h.get("place"), h.get("confidence"), "; ".join(h.get("supports") or []),
                                             "; ".join(h.get("against") or [])] for h in d.get("hypotheses") or []]})
                    if not (opt.get("query") or {}).get("features") and d.get("features"):
                        out["query"] = {"anchor": d.get("anchor"), "features": d["features"],
                                        "area_name": d.get("area_name")}
                        notes.append("The map query below was proposed by the model: correct it and search again.")
                else:
                    notes.append("No LLM assigned to “Location hypotheses”: the map query must be written by hand.")
            except Exception as e:  # noqa: BLE001 - senza modello si continua con la mappa
                notes.append(f"the vision model did not answer: {e}")

    # --- gli indizi con un nome: dove esistono, e dove esistono insieme ----------
    clues = [c for c in (opt.get("clues") or []) + ((investigation or {}).get("clues") or []) if str(c.get("value", "")).strip()]
    if clues:
        _lookup(case, job, opt, clues, tables, signals, links, candidates, notes)

    q = out["query"] or {}
    anchor = q.get("anchor")
    wanted = [c for c in q.get("features") or [] if c.get("kind") in mapsearch.KINDS]
    if anchor in mapsearch.KINDS and wanted:
        box = None
        try:
            name = opt.get("area_name") or q.get("area_name")
            if _num(opt.get("lat")) is not None and _num(opt.get("lon")) is not None:
                box = fl.bbox(_num(opt["lat"]), _num(opt["lon"]), _num(opt.get("radius_km")) or 5)
            elif name:
                box = mapsearch.geocode(name)
            if box is None:
                notes.append("map search: name an area (a city, a district) or give a point and a radius")
            else:
                best, total = mapsearch.search(box, anchor, wanted, job)
                _places(case, job, best, total, anchor, stills, signals, tables, links, scenes, out, candidates)
        except (requests.RequestException, RuntimeError) as e:
            notes.append(f"map search not available: {e}")

    if investigation and out["places"]:
        _check_candidates(case, job, stills, investigation, tables, notes, out)
    for i, p in enumerate(out["places"][:3]):
        for l in investigator.panorama_links(p["lat"], p["lon"], p["bearing"]):
            links.insert(i * 2, {"label": f"#{i + 1} {l['label']}", "url": l["url"]})
    _compare_streetview(case, job, stills, tables, signals, out)

    r = opt.get("resection") or {}
    if len(r.get("points") or []) >= 4 and stills:
        job.update(0.9, "computing where the camera stood")
        img = stills[0][1]
        guess = r.get("guess") or (out["places"][0] if out["places"] else r["points"][0])
        try:
            v = mapsearch.resect(r["points"], (img.shape[1], img.shape[0]), guess)
        except ValueError as e:
            notes.append(str(e))
        else:
            v["address"] = mapsearch.address(v["lat"], v["lon"])
            out["vantage"] = v
            signals.insert(0, cm.signal("Where the camera stood", v["address"] or f"{v['lat']}, {v['lon']}",
                                        1 / (1 + v["error_px"] / 20), "ok" if v["error_px"] < 25 else "warn",
                                        f"height {v['height']} ± {v['height_sd']} m (about floor {v['floor']}), position "
                                        f"± {v['ground_sd']} m, looking {v['bearing']:.0f}°, fit {v['error_px']} px"))
            links.insert(0, {"label": "Camera position on OpenStreetMap", "url":
                             f"https://www.openstreetmap.org/?mlat={v['lat']}&mlon={v['lon']}#map=18/{v['lat']}/{v['lon']}"})
            around = mapsearch.surroundings(v["lat"], v["lon"])
            h, w = img.shape[:2]
            view = mapsearch.render_view(around, v, (900, int(900 * h / w)))
            out["images"].insert(0, {"file": cm.save(case, "vantage.jpg", np.hstack(
                [cv2.resize(img, (900, int(900 * h / w))), view])),
                "caption": "The picture and the view computed from the map at the solved camera position"})
            candidates.insert(0, (v["lat"], v["lon"], "beside the camera position"))
    return out


def _places(case, job, best, total, anchor, stills, signals, tables, links, scenes, out, candidates) -> None:
    signals.append(cm.signal("Places of the map that fit the scene",
                             f"{sum(p['score'] >= best[0]['score'] - 0.05 for p in best)} top of {total} {anchor}(s)"
                             if best else f"none of {total}", best[0]["score"] if best else 0,
                             "ok" if best and best[0]["score"] > 0.6 else "warn",
                             "a score is how many of the described features are where you said, not a proof"))
    rows = []
    shape = stills[0][1].shape if stills else (1200, 900, 3)
    for i, p in enumerate(best):
        p_id = f"{p['lat']:.6f},{p['lon']:.6f}"
        ya = f"https://yandex.com/maps/?ll={p['lon']:.6f}%2C{p['lat']:.6f}&z=17&l=sat"
        rows.append([i + 1, p["name"] or anchor, f"{p['score']:.0%}", p["bearing"],
                     ", ".join(f"{f['kind']} {f['distance']} m" if f["found"] else f"no {f['kind']}" for f in p["found"]), p_id])
        if i < 8:
            links.append({"label": f"#{i + 1} satellite view", "url": ya})
            links.append({"label": f"#{i + 1} photos of this place", "url":
                          "https://yandex.com/images/search?text=" + requests.utils.quote(p["name"] or p_id)})
        candidates.append((p["lat"], p["lon"], f"model: #{i + 1}" if i < 3 else "shadow"))
        out["places"].append({"lat": p["lat"], "lon": p["lon"], "bearing": p["bearing"], "score": round(p["score"], 3),
                              "name": p["name"]})
        if i < 4:
            job.update(0.86 + 0.01 * i, f"drawing the view from candidate {i + 1}")
            around = mapsearch.surroundings(p["lat"], p["lon"])
            fr = mapsearch.Frame(p["lat"], p["lon"])
            b = np.radians(p["bearing"])
            lat, lon = fr.geo(-np.sin(b) * 110, -np.cos(b) * 110)
            cam = {"lat": lat, "lon": lon, "height": 30, "bearing": p["bearing"], "pitch": -10, "focal": 1.1}
            h, w = shape[:2]
            view = mapsearch.render_view(around, cam, (900, int(900 * h / w)))
            if stills:
                view = np.hstack([cv2.resize(stills[0][1], (900, int(900 * h / w))), view])
            out["images"].append({"file": cm.save(case, f"view{i}.jpg", view),
                                  "caption": f"Candidate #{i + 1} ({p['score']:.0%}): your picture and the view from the map, "
                                             "from about 110 m behind, 30 m up"})
            scenes.append(mapsearch.model_scene(around, p["lat"], p["lon"], p["bearing"], f"Candidate {i + 1}"))
    tables.insert(0, {"name": f"Candidate places ({anchor})",
                      "head": ["#", "Name", "Score", "Looking °", "Features found", "Lat, lon"], "rows": rows})


def run(case, job) -> dict:
    opt = case.meta.get("options", {})
    refs = {r["name"] for r in case.meta.get("inputs", []) if r.get("role") == "streetview"}
    files = [(n, p) for n, p in case.inputs("video", "audio", "image") if n not in refs]
    tracks_file = next((p for _, p in case.inputs() if p.suffix.lower() == ".csv"), None)
    media, signals, items, links, scenes, tables, notes = [], [], [], [], [], [], []
    when = parse_when(opt.get("when"))
    time_known = bool(when) and not opt.get("time_unknown")
    hint = None
    if _num(opt.get("lat")) is not None and _num(opt.get("lon")) is not None:
        hint = (_num(opt["lat"]), _num(opt["lon"]))
    radius = _num(opt.get("radius_km")) or 300
    fit = None
    passes: list[dict] = []
    candidates: list[tuple[float, float, str]] = []
    for k, (name, p) in enumerate(files):
        media.append(case.media(f"m{k}", name, p))

    # --- suoni ---------------------------------------------------------------
    av_at = next((k for k, (_, p) in enumerate(files) if kind_of(p) in ("video", "audio")), None)
    if av_at is not None:
        mid = f"m{av_at}"
        job.update(0.05, "reading the audio")
        audio = read_audio(files[av_at][1])
        if len(audio) < 16000:
            signals.append(cm.signal("Audio", "none", 0, "warn"))
        else:
            events = []
            if opt.get("sounds", True):
                job.update(0.1, "recognising sounds (the first time the model is downloaded from Hugging Face)")
                events = case.read("events.json")
                if events is None:
                    events = sound.classify(audio, job)
                    case.write("events.json", events)
                best: dict = {}
                for e in events:
                    for label, pr in e["labels"]:
                        if sound.is_place(label) and pr > 0.1:
                            b = best.setdefault(label, {"p": 0, "t": e["t"], "t1": e["t1"], "n": 0})
                            b["n"] += 1
                            if pr > b["p"]:
                                b.update(p=pr, t=e["t"], t1=e["t1"])
                ranked = sorted(best.items(), key=lambda kv: -kv[1]["p"])
                for label, b in ranked[:10]:
                    items.append({"id": len(items), "media": mid, "t": b["t"], "t1": b["t1"], "title": f"Sound: {label}",
                                  "text": f"probability {b['p']:.0%}, in {b['n']} window(s)",
                                  "tone": "ok" if b["p"] > 0.4 else "info"})
                signals.append(cm.signal("Recognisable sounds", ", ".join(x for x, _ in ranked[:4]) or "none",
                                         min(1, len(best) / 6)))
            hz, strength = sound.mains_hum(audio)
            signals.append(cm.signal(
                "Mains hum", f"{hz} Hz grid" if hz else "not audible", strength, "ok" if hz else "info",
                "50 Hz: Europe, Africa, most of Asia, Australia, part of South America" if hz == 50 else
                "60 Hz: North and Central America, part of South America, South Korea, Taiwan, part of Japan" if hz == 60
                else ""))
            air = any(any(w in lb.lower() for w in sound.AIR) and pr > 0.15 for e in events for lb, pr in e["labels"])
            if opt.get("aircraft") or opt.get("solve") or air:
                job.update(0.3, "following the engine tones")
                passes = sound.flybys(audio)
                for n, p in enumerate(passes):
                    label = "Fly-by (Doppler)" if len(passes) == 1 else f"Fly-by {n + 1}"
                    signals.append(cm.signal(
                        label, f"≈{p['speed_kmh']:.0f} km/h, closest ≈{p['distance_m']:.0f} m", p["r2"], "ok",
                        f"closest approach heard at {cm.mmss(max(0, p['t_heard']))}, tone at rest ≈{p['f0']:.0f} Hz, "
                        f"fit {p['r2']:.0%}. A road vehicle gives the same shape: check what the sound is."))
                    items.append({"id": len(items), "media": mid, "t": round(max(0, p["t_heard"] - 3), 2),
                                  "t1": round(p["t_heard"] + 3, 2), "tone": "ok", "text": "the tone drops fastest here",
                                  "title": "Closest approach of the fly-by" + ("" if len(passes) == 1 else f" {n + 1}")})
                    scenes.append(_fit_scene(p) if len(passes) == 1 else {**_fit_scene(p), "name": f"Engine tone {n + 1}"})
                if len(passes) > 1:
                    for n, p in enumerate(passes[:6]):
                        job.update(0.33, f"isolating the sound of aircraft {n + 1}")
                        _wav(case.artifact(f"aircraft{n}.wav"), sound.separate(audio, p))
                        media.append({"id": f"air{n}", "name": f"Aircraft {n + 1} alone", "kind": "audio",
                                      "file": f"artifacts/aircraft{n}.wav"})
                        for it in items:
                            if it["title"] == f"Closest approach of the fly-by {n + 1}":
                                it["media"] = f"air{n}"
                if passes:
                    fit = max(passes, key=lambda p: p["r2"])
                else:
                    signals.append(cm.signal("Fly-by (Doppler)", "no clear falling tone", 0, "info"))
            if opt.get("language", True):
                job.update(0.7, "detecting the spoken language")
                speech = not events or any("speech" in lb.lower() for e in events for lb, _ in e["labels"])
                if speech:
                    try:
                        lang, pr = _language(audio)
                        if pr > 0.5:
                            signals.append(cm.signal("Spoken language", lang, pr, "ok"))
                    except Exception as e:  # noqa: BLE001 - la lingua è un indizio in più, non blocca
                        notes.append(f"language not detected: {e}")

    # --- posizione e ora da più sorvoli -------------------------------------------
    flight_paths: list = []
    if opt.get("solve"):
        found_at = _triangulate(case, job, opt, passes, tracks_file, when if time_known else None, hint, radius,
                                signals, tables, links, notes)
        if found_at:
            lat, lon, t0, paths = found_at
            flight_paths += paths
            candidates.insert(0, (lat, lon, "beside the solution of the fly-bys"))
            # ora e posto trovati servono anche a ombre e meteo
            when, time_known, hint, radius = t0, True, (lat, lon), 5.0

    # --- ombre -------------------------------------------------------------
    sh = opt.get("shadow") or {}
    length, height = _num(sh.get("length")), _num(sh.get("height"))
    elevation = math.degrees(math.atan2(height, length)) if length and height else None
    azimuth = _num(sh.get("azimuth"))  # direzione DEL SOLE (opposta all'ombra)
    if azimuth is None and _num(sh.get("shadow_bearing")) is not None:
        azimuth = (_num(sh["shadow_bearing"]) + 180) % 360
    if elevation is not None:
        signals.append(cm.signal("Sun height from the shadow", f"{elevation:.1f}°", elevation / 90, "ok",
                                 "measured on the picture: perspective adds some degrees of uncertainty"))
        scenes.append(_sun_scene(elevation, azimuth))
        if time_known:
            job.update(0.8, "searching the places with that sun")
            pts = sun.places(when, elevation, azimuth, hint, radius, tol_el=1.5)
            signals.append(cm.signal("Places compatible with the shadow", f"{len(pts)} grid points" if pts else "none",
                                     0.5 if pts else 0, "ok" if pts else "warn",
                                     "a band, not a point: add the sun direction or a search area to narrow it"))
            step = max(1, len(pts) // 600)
            candidates += [(a, b, "shadow") for a, b in pts[::step]]
        elif when and hint:
            found = sun.times(when.date(), hint[0], hint[1], elevation, azimuth)
            tables.append({"name": f"Times (UTC) with that shadow on {when.date()} at {hint[0]}, {hint[1]}",
                           "head": ["UTC", "Sun azimuth", "Sun"],
                           "rows": [[x["utc"], f"{x['azimuth']}°", x["side"]] for x in found]})
            signals.append(cm.signal("Time of day", " or ".join(x["utc"] for x in found) + " UTC" if found else "no time fits",
                                     0.8 if found else 0, "ok" if found else "warn"))
        else:
            notes.append("shadow: give date and time (to find the place), or date and place (to find the time)")

    # --- tracce di volo ------------------------------------------------------
    if tracks_file is not None and not opt.get("solve"):
        tracks = read_tracks(tracks_file)
        if fit is None:
            notes.append("flight tracks given, but no fly-by was measured in the audio")
        elif not time_known:
            notes.append("flight tracks need the UTC time of the first second of the recording")
        else:
            flights = observers(tracks, fit, when.replace(tzinfo=dt.timezone.utc).timestamp())
            for f in [x for x in flights if not x["below"]][:5]:
                flight_paths.append(f["path"])
                for j, (la, lo) in enumerate(f["points"]):
                    candidates.append((round(la, 5), round(lo, 5), f"beside {f['flight']}"))
                    links.append({"label": f"{f['flight']}: candidate on the {'right' if j == 0 else 'left'} of the route",
                                  "url": f"https://www.openstreetmap.org/?mlat={la:.5f}&mlon={lo:.5f}#map=14/{la:.5f}/{lo:.5f}"})
            tables.append({"name": "Flights passing at that moment",
                           "head": ["Flight", "Altitude m", "Speed km/h", "Speed fits", "Distance fits"],
                           "rows": [[f["flight"], f"{f['alt']:.0f}", f"{f['speed_kmh']:.0f}",
                                     "yes" if f["speed_match"] else "no", "no (too high)" if f["below"] else "yes"]
                                    for f in flights]})
            good = sum(not f["below"] for f in flights)
            signals.append(cm.signal("Flight tracks", f"{good} compatible flight(s)", 0.7 if good else 0,
                                     "ok" if good else "warn"))
    elif fit is not None and when and not opt.get("solve"):
        for label, u in (("ADS-B Exchange history", "https://globe.adsbexchange.com/?showTrace=" + when.date().isoformat()),
                         ("adsb.lol history", "https://adsb.lol/?showTrace=" + when.date().isoformat()),
                         ("OpenSky", "https://opensky-network.org/")):
            links.append({"label": label + " (export the tracks and add the CSV)", "url": u})

    # --- meteo ---------------------------------------------------------------
    observed = opt.get("weather") or ""
    if observed and time_known and opt.get("weather_lookup"):
        pool = [(a, b) for a, b, _ in candidates]
        if not pool and hint:
            pool = [hint] + [_offset(hint[0], hint[1], b, radius * 500) for b in range(0, 360, 60)]
        if pool:
            sel = [pool[int(i)] for i in np.linspace(0, len(pool) - 1, min(12, len(pool)))]
            job.update(0.9, "asking open-meteo.com for the recorded weather")
            try:
                rows = weather(sel, when)
                for r in rows:
                    r["match"] = weather_match(observed, r)
                rows.sort(key=lambda r: -r["match"])
                tables.append({"name": f"Recorded weather on {when:%Y-%m-%d} at {when:%H}:00 UTC (you saw: {observed})",
                               "head": ["Lat", "Lon", "Cloud %", "Rain mm", "Snow cm", "°C", "Fits"],
                               "rows": [[f"{r['lat']:.2f}", f"{r['lon']:.2f}", r["cloud_cover"], r["precipitation"],
                                         r["snowfall"], r["temperature_2m"], f"{r['match']:.0%}"] for r in rows]})
                good = sum(r["match"] >= 0.6 for r in rows)
                signals.append(cm.signal("Weather", f"{good} of {len(rows)} sampled places fit “{observed}”",
                                         good / len(rows), "ok" if good else "warn"))
                candidates += [(r["lat"], r["lon"], f"weather fits {r['match']:.0%}") for r in rows if r["match"] >= 0.6]
            except requests.RequestException as e:
                notes.append(f"weather not available: {e}")
        else:
            notes.append("weather: give a search area, or a shadow with date and time")

    # --- il profilo dell'orizzonte (montagne) contro le quote del terreno ----------
    sky_images = _skyline(case, job, opt, files, hint, radius, signals, tables, links, scenes, notes, candidates)

    # --- ogni oggetto ritagliato, da cercare per immagine ---------------------------
    cut = []
    if opt.get("segments"):
        stills = _stills(files)
        for k, (_, img) in enumerate(stills[:3]):
            job.update(0.3, "cutting out every object (SAM2; the first time it is downloaded from Hugging Face)")
            cut += segments.crops(case, investigator.enhance(img), k)
        if cut:
            signals.append(cm.signal("Objects cut out", f"{len(cut)} to search by picture", min(1, len(cut) / 12), "ok"))
            seen_web = [w for c in cut for w in (c.get("web") or {}).get("guess", []) + (c.get("web") or {}).get("entities", [])]
            if seen_web:
                signals.append(cm.signal("Google Vision sees", ", ".join(dict.fromkeys(seen_web))[:200], 0.6, "warn",
                                         "a lead to verify"))
            for c in cut:
                for lm in (c.get("web") or {}).get("landmarks", []):
                    if "latitude" in lm:
                        candidates.append((lm["latitude"], lm["longitude"], f"model: {lm['name']}"))

    # --- quello che si vede: oggetti, modello con visione, ricerca sulla mappa -----
    extra = _picture(case, job, opt, files, signals, tables, links, scenes, notes, candidates)

    # --- osservazioni della persona, scritte viste, ipotesi del modello ---------
    observations = [str(o.get("text", "")).strip() for o in opt.get("observations") or [] if str(o.get("text", "")).strip()]
    if observations:
        signals.append(cm.signal("Your observations", f"{len(observations)} taken into account", min(1, len(observations) / 5),
                                 "ok"))
    seen, stills = _writings(files, job) if opt.get("writings", True) else ([], [])
    if seen:
        signals.append(cm.signal("Writings seen", ", ".join(seen[:4]), min(1, len(seen) / 8), "ok"))
    ai = None
    if opt.get("llm"):
        if not router.configured("geolocalizzazione"):
            notes.append("No LLM assigned to “Location hypotheses” (Settings → LLM routing), or LLMs are switched off.")
        else:
            previous = (case.read("result.json") or {}).get("ai") or {}
            clues = "\n".join(
                [f"Measured clue: {s['name']}: {s['value']}" for s in signals]
                + [f"Writing seen in the frames: {w}" for w in seen[:30]]
                + [f"Investigator's observation: {o}" for o in observations]
                + ([f"Investigator's search area: {hint[0]}, {hint[1]}, radius {radius:.0f} km"] if hint else [])
                + ([f"Recording time (UTC): {when:%Y-%m-%d %H:%M}"] if when else [])
                + ([f"Your earlier hypotheses: {previous.get('hypotheses')}"] if previous.get("hypotheses") else []))
            from .reverse import blur_faces
            frames = [blur_faces(f) for f in stills[:3]] if opt.get("llm_frames") else []
            try:
                ai = geollm.investigate(clues or "(no clue yet)", frames, opt.get("web", True), job)
            except Exception as e:  # noqa: BLE001 - senza modello restano gli indizi misurati
                notes.append(f"the model did not answer: {e}")
    if ai:
        hyps = ai["hypotheses"]
        if hyps:
            signals.append(cm.signal("Model's first hypothesis", hyps[0]["place"], hyps[0]["confidence"], "warn",
                                     "a hypothesis to verify, not a finding"))
            tables.append({"name": "Hypotheses of the model (verify them)",
                           "head": ["Place", "Confidence", "For", "Against"],
                           "rows": [[h["place"], f"{h['confidence']:.0%}", "; ".join(h["supports"]),
                                     "; ".join(h["against"])] for h in hyps]})
            for h in hyps:
                if h["lat"] is not None:
                    candidates.append((h["lat"], h["lon"], f"model: {h['place']}"))
                    links.append({"label": f"{h['place']} on OpenStreetMap", "url":
                                  f"https://www.openstreetmap.org/?mlat={h['lat']}&mlon={h['lon']}#map=12/{h['lat']}/{h['lon']}"})
        for key, title in (("questions", "Questions for you"), ("checks", "What to look for in the material")):
            if ai.get(key):
                tables.append({"name": title, "head": [title], "rows": [[x] for x in ai[key]]})
        if ai["results"]:
            tables.append({"name": "Searches made by the model", "head": ["Search", "Result", "Address"],
                           "rows": [[r["query"], r["title"], r["url"]] for r in ai["results"]]})
        notes += ai.get("errors", [])

    if candidates:
        lat0 = float(np.median([c[0] for c in candidates]))
        lon0 = float(np.median([c[1] for c in candidates]))
        g = cm.globe("Candidate places", "Orange: compatible with the shadow. Green: with flights or weather. Violet: the model's hypotheses. "
                     "Drag to turn, wheel or + and − to zoom.", center=(lat0, lon0))
        for path in flight_paths:
            g["lines"].append({"pts": [cm.sphere(a, b, 1.01) for a, b in path], "color": "#F4FAFF", "width": 2})
        for la, lo, why in candidates:
            strong = why.startswith(("beside", "weather"))
            model = why.startswith("model: ")
            g["points"].append({"p": cm.sphere(la, lo, 1.008),
                                "color": "#C792EA" if model else "#3DDC97" if strong else "#FF9F43",
                                "size": 6 if model else 5 if strong else 2.5,
                                "label": why.removeprefix("model: ") if model or why.startswith("beside") else None})
        scenes.insert(0, g)
        links.append({"label": "Centre of the candidates on OpenStreetMap",
                      "url": f"https://www.openstreetmap.org/?mlat={lat0:.3f}&mlon={lon0:.3f}#map=6/{lat0:.3f}/{lon0:.3f}"})
    clues = sum(1 for s in signals if s["tone"] == "ok")
    return cm.result("where", f"{len(candidates)} CANDIDATE POINTS" if candidates else f"{clues} CLUE(S)",
                     "ok" if candidates or clues else "info",
                     "Clues narrow the search; none of them alone proves a place. Cross them with what you see.",
                     signals=signals, media=media, items=items, links=links, scenes=scenes, tables=tables, notes=notes,
                     ai=ai, crops=cut, images=sky_images + extra["images"], query=extra["query"], places=extra["places"],
                     vantage=extra["vantage"])
