"""Confronto di volti di riferimento con più video.

I riferimenti sono quelli caricati dall'utente (una o più foto, anche con più volti: i volti uguali
tra le foto si riconoscono e diventano una sola identità). I video si guardano solo per cercare quelle
identità: gli altri volti si contano e basta, non vengono catalogati né confrontati tra loro.
"""
from __future__ import annotations

import string

import numpy as np

from . import common as cm
from .cases import kind_of

SAME = 0.363      # soglia di OpenCV per SFace (coseno)
POSSIBLE = 0.30   # sotto la soglia ma da guardare
COLORS = ["#5CD6F0", "#FF9F43", "#3DDC97", "#C792EA", "#FF4D6A", "#F4FAFF"]


def identities(photos: list[tuple[str, object]]) -> list[dict]:
    """Volti di tutte le foto di riferimento, raggruppati per persona."""
    found = []
    for name, img in photos:
        for f in cm.faces_in(img):
            found.append({"photo": name, "emb": f["emb"], "crop": cm.crop(img, f["box"]),
                          "size": (f["box"][2] - f["box"][0]) * (f["box"][3] - f["box"][1])})
    groups: list[list[dict]] = []
    for f in sorted(found, key=lambda x: -x["size"]):
        best, score = None, SAME
        for g in groups:
            # due volti della stessa foto sono due persone
            if any(x["photo"] == f["photo"] for x in g):
                continue
            s = max(float(np.dot(x["emb"], f["emb"])) for x in g)
            if s >= score:
                best, score = g, s
        if best is None:
            groups.append([f])
        else:
            best.append(f)
    return [{"id": i, "faces": g} for i, g in enumerate(groups)]


def run(case, job) -> dict:
    opt = case.meta.get("options", {})
    every = float(opt.get("every") or 0.5)
    roles = {r.get("name"): r.get("role") for r in case.meta.get("inputs", [])}
    files = case.inputs("video", "image")
    refs = [(n, p) for n, p in files if roles.get(n) == "reference" and kind_of(p) == "image"]
    targets = [(n, p) for n, p in files if roles.get(n) != "reference"]
    if not refs:
        raise RuntimeError("add at least one reference photo")
    if not targets:
        raise RuntimeError("add at least one video or photo to search")
    job.update(0.02, "finding the faces in the reference photos")
    ids = identities([(n, cm.imread(p)) for n, p in refs])
    if not ids:
        raise RuntimeError("no face found in the reference photos")
    names = opt.get("names") or {}
    for x in ids:
        i = x["id"]
        x["name"] = names.get(str(i)) or f"Person {string.ascii_uppercase[i % 26]}{'' if i < 26 else i // 26}"
        x["image"] = cm.save(case, f"ref{i}.jpg", x["faces"][0]["crop"], 240)
    media, items, overlays, hits = [], [], {}, {}
    others = 0
    for k, (name, p) in enumerate(targets):
        mid = f"m{k}"
        media.append(case.media(mid, name, p))
        overlays[mid] = []
        source = [(0.0, cm.imread(p))] if kind_of(p) == "image" else \
            cm.frames(p, every=every, job=job, span=(0.05 + 0.9 * k / len(targets), 0.05 + 0.9 * (k + 1) / len(targets)))
        for t, img in source:
            job.update(message=f"searching {name} at {cm.mmss(t)}")
            for f in cm.faces_in(img):
                scores = [max(float(np.dot(x["emb"], f["emb"])) for x in i["faces"]) for i in ids]
                best = int(np.argmax(scores))
                s = scores[best]
                if s < POSSIBLE:
                    others += 1
                    continue
                nb = cm.norm_box(f["box"], img)
                sure = s >= SAME
                hits.setdefault((best, mid), []).append({"t": t, "s": s, "box": nb, "crop": cm.crop(img, f["box"])})
                overlays[mid].append({"t": round(t, 2), "t1": round(t + every, 2), "box": nb, "tone": "ok" if sure else "warn",
                                      "label": f"{ids[best]['name']} {s:.2f}" + ("" if sure else " ?")})
    for (i, mid), h in sorted(hits.items(), key=lambda kv: (kv[0][1], kv[0][0])):
        h.sort(key=lambda x: x["t"])
        spans = [[h[0]]]
        for x in h[1:]:
            if x["t"] - spans[-1][-1]["t"] <= max(2.0, 3 * every):
                spans[-1].append(x)
            else:
                spans.append([x])
        for sp in spans:
            best = max(sp, key=lambda x: x["s"])
            n = len(items)
            sure = best["s"] >= SAME
            vname = next(m["name"] for m in media if m["id"] == mid)
            items.append({"id": n, "media": mid, "t": round(sp[0]["t"], 2), "t1": round(sp[-1]["t"] + every, 2),
                          "title": f"{ids[i]['name']} in {vname}" + ("" if sure else " (possible)"), "person": i,
                          "text": f"best similarity {best['s']:.2f} (threshold {SAME}), {len(sp)} frame(s)",
                          "tone": "ok" if sure else "warn", "box": best["box"],
                          "image": cm.save(case, f"match{n:03d}.jpg", best["crop"], 240)})
    matrix = {"name": "Who appears where (seconds)", "head": ["Identity"] + [m["name"] for m in media],
              "rows": [[i["name"]] + [f"{sum(x['t1'] - x['t'] for x in items if x['person'] == i['id'] and x['media'] == m['id'] and x['tone'] == 'ok'):.1f}"
                                      for m in media] for i in ids]}
    signals = []
    for i in ids:
        sure_in = {x["media"] for x in items if x["person"] == i["id"] and x["tone"] == "ok"}
        signals.append(cm.signal(i["name"], f"in {len(sure_in)} of {len(media)} file(s)",
                                 len(sure_in) / max(1, len(media)), "ok" if sure_in else "info",
                                 f"{len(i['faces'])} reference face(s)"))
    signals.append(cm.signal("Other faces seen", str(others), 0, "info", "counted only, not catalogued"))
    found = sum(x["tone"] == "ok" for x in items)
    res = cm.result("faces", f"{found} APPEARANCES" if found else "NO MATCH", "ok" if found else "info",
                    f"{len(ids)} reference identit{'y' if len(ids) == 1 else 'ies'} searched in {len(media)} file(s). "
                    "A similarity is a lead: confirm it by eye.",
                    signals=signals, media=media, items=items, overlays=overlays, tables=[matrix],
                    identities=[{"id": i["id"], "name": i["name"], "image": i["image"],
                                 "photos": sorted({f["photo"] for f in i["faces"]})} for i in ids])
    sc = cm.scene("Cross-reference graph",
                  "References in the middle, files around them; a line means the face was found there.", yaw=20, pitch=35)

    def ring(n, i, r, y):
        a = 2 * np.pi * i / max(1, n)
        return [float(r * np.cos(a)), y, float(r * np.sin(a))]

    ipos = [ring(len(ids), i, 0.55 if len(ids) > 1 else 0, 0.45) for i in range(len(ids))]
    mpos = {m["id"]: ring(len(media), k, 1.5, -0.45) for k, m in enumerate(media)}
    for x in items:
        sc["lines"].append({"pts": [ipos[x["person"]], mpos[x["media"]]], "color": COLORS[x["person"] % len(COLORS)],
                            "width": 3 if x["tone"] == "ok" else 1})
    for i in ids:
        cx, cy, cz = ipos[i["id"]]
        s = 0.17
        sc["quads"].append({"pts": [[cx - s, cy + s, cz], [cx + s, cy + s, cz], [cx + s, cy - s, cz], [cx - s, cy - s, cz]],
                            "image": i["image"], "label": i["name"]})
    for m in media:
        sc["points"].append({"p": mpos[m["id"]], "color": "#86A0B6", "size": 8, "label": m["name"]})
    res["scenes"].append(sc)
    return res
