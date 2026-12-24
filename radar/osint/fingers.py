"""Dita su una tastiera cellulare: dai video in cui si vede la mano premere i tasti, riconosce
quali dita premono, dove cade ogni pressione e prova a indovinare lettere e numeri.

Nessun addestramento: la mano segue MediaPipe Hand Landmarker, ogni «battuta» è il punto più
basso della punta dell'indice prima che risalgo; le posizioni dei battiti si raggruppano in una
griglia (le righe e le colonne della tastiera si vedono dai punti stessa) e ogni cella è
confrontata con il layout QWERTY standard. La griglia viene riconosciuta da sola: se i punti
formano colonne regolari, la tastiera è un QWERTY; se no, escono solo le posizioni.
"""
from __future__ import annotations

import math
import threading
from pathlib import Path

import cv2
import numpy as np

from ..config import MODELS_DIR
from . import common as cm
from .pen_recon import HAND_EDGES, _observe, _load_hands

# layout di riferimento: righe dal basso, come una tastiera cellulare in landscape
LAYOUT = [
    "1234567890",
    "qwertyuiop",
    "asdfghjkl",
    "zxcvbnm",
    "     space    ",
]
ROWS = len(LAYOUT)


def _taps(points, ts, min_prom: float = 0.35) -> list[dict]:
    """Le battute: minimi locali di y (il punto più basso) con una prominenza sufficiente."""
    if len(points) < 8:
        return []
    ys = np.array([p[1] for p in points])
    # smoothing: media mobile di 5
    k = 5
    ker = np.ones(k) / k
    sm = np.convolve(ys, ker, mode="same")
    sm[:k], sm[-k:] = ys[:k], ys[-k:]
    span = float(np.std(ys)) or 1.0
    thr = min_prom * span
    out: list[dict] = []
    for i in range(2, len(sm) - 2):
        if sm[i] <= sm[i - 1] and sm[i] <= sm[i + 1] and sm[i] <= sm[i - 2] and sm[i] <= sm[i + 2]:
            # prominenza rispetto ai massimi intorno
            left = ys[max(0, i - 12):i].max() if i > 0 else ys[i]
            right = ys[i + 1:min(len(ys), i + 13)].max() if i < len(ys) - 1 else ys[i]
            prom = sm[i] - max(left, right)
            if prom >= thr and (not out or ts[i] - out[-1]["t"] > 0.12):
                out.append({"t": ts[i], "x": points[i][0], "y": points[i][1],
                            "prom": float(prom), "size": points[i][2]})
    return out


def _cluster(values: np.ndarray, gap: float) -> list[int]:
    """Indici in cui la sequenza ordinata si spezza (gap > `gap`)."""
    out = []
    for i in range(1, len(values)):
        if values[i] - values[i - 1] > gap:
            out.append(i)
    return out


def infer_grid(taps: list[dict]) -> dict | None:
    """Riconosce la griglia della tastiera dai punti dei battiti.

    Ritorna {rows: [n_col per riga], centers: [[(cx, cy) per cella]], fit: qualità 0..1} oppure None.
    Le righe si trovano dagli y (gap grande fra i cluster), le colonne dagli x dentro ogni riga.
    """
    if len(taps) < 12:
        return None
    xs = np.array([t["x"] for t in taps])
    ys = np.array([t["y"] for t in taps])
    # righe: cluster sugli y
    order = np.argsort(ys)
    cuts = _cluster(ys[order], gap=float(np.std(ys)) * 0.45)
    if not 2 <= len(cuts) + 1 <= ROWS + 1:
        return None
    row_ids = np.zeros(len(ys), int)
    for c, cut in enumerate(cuts):
        row_ids[order[cut:]] = c + 1
    n_rows = len(cuts) + 1
    centers: list[list[tuple[float, float]]] = []
    sizes: list[float] = []
    for r in range(n_rows):
        sel = xs[row_ids == r]
        if len(sel) < 3:
            return None
        o = np.sort(sel)
        ccuts = _cluster(o, gap=float(np.std(sel)) * 0.30)
        col_ids = np.zeros(len(sel), int)
        for c, cut in enumerate(ccuts):
            col_ids[cut:] = c + 1
        n_cols = len(ccuts) + 1
        if not 3 <= n_cols <= 12:
            return None
        # centro di ogni colonna
        cs = []
        for c in range(n_cols):
            m = sel[col_ids == c]
            cs.append((float(m.mean()), float(np.median(ys[row_ids == r]))))
        centers.append(cs)
        sizes.append(float(np.median(np.diff(o)) if len(o) > 2 else 0.0))
    # qualità: ogni battito è vicino al centro della sua cella
    dists = []
    for t in taps:
        r = row_ids[np.argmin(np.abs(ys - t["y"]))]
        # cella più vicina
        best = min(((math.hypot(t["x"] - cx, t["y"] - cy), (ci, ri))
                    for ri, row in enumerate(centers) for ci, (cx, cy) in enumerate(row)),
                   default=(9e9, (0, 0)))
        dists.append(best[0])
    med_dist = float(np.median(dists))
    cell = float(np.median([s for s in sizes if s > 0] or [1.0]))
    fit = max(0.0, min(1.0, 1 - med_dist / (cell * 2 + 1e-9)))
    return {"rows": [len(c) for c in centers], "centers": centers, "fit": round(fit, 3),
            "row_ids": row_ids.tolist(), "n_rows": n_rows}


def _map_chars(taps: list[dict], grid: dict) -> list[dict]:
    """Ogni battito → il tasto più vicino e il letter guessed."""
    out = []
    centers = grid["centers"]
    n_rows = grid["n_rows"]
    # la riga più bassa è quella dei numeri (in alto) o dello spazio (in basso)?
    # i cluster y sono ordinati dall'alto: la prima riga è la più in alto nello schermo
    for t in taps:
        # trova la cella più vicina
        best = None
        for ri, row in enumerate(centers):
            for ci, (cx, cy) in enumerate(row):
                d = math.hypot(t["x"] - cx, t["y"] - cy)
                if best is None or d < best[0]:
                    best = (d, ri, ci)
        d, ri, ci = best
        row = centers[ri]
        # i cluster y sono ordinati dall'alto: la prima riga è la più in alto, come LAYOUT[0]
        li = ri
        chars = LAYOUT[min(li, ROWS - 1)]
        ch = chars[min(ci, len(chars) - 1)]
        conf = max(0.0, min(1.0, 1 - d / (max(1.0, t.get("size", 10)) * 1.5)))
        out.append({"t": t["t"], "char": ch, "conf": round(conf, 2),
                    "col": ci, "row": li, "dist": round(d, 1)})
    return out


def _overlay(src: Path, taps: list[dict], mapped: list[dict], case, name: str) -> str | None:
    """Video con la punta segnata e, alla battuta, la lettera indovinata."""
    try:
        from ..export.video import _Writer
        from ..ingest.file import iter_video
        import mediapipe as mp
        hands = _load_hands()
        out = case.artifact(name)
        writer = None
        next_tap = 0
        shown: list[tuple[float, int, str]] = []  # (t fino a, x, y, char)
        n = 0
        for t, rgb in iter_video(src, max_side=640):
            h, w = rgb.shape[:2]
            img = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
            if n % 2 == 0:
                mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
                try:
                    res = hands.detect_for_video(mp_img, int(t * 1000))
                except Exception:
                    res = None
                if res and res.hand_landmarks:
                    o = _observe(res.hand_landmarks, w, h, "tip")
                    if o:
                        x, y = o["tip"]
                        cv2.circle(img, (int(x), int(y)), 8, (240, 214, 92), 2, cv2.LINE_AA)
            # lettere alle battute
            while next_tap < len(taps) and taps[next_tap]["t"] <= t:
                shown.append((taps[next_tap]["t"] + 1.2, taps[next_tap]["x"] * w, taps[next_tap]["y"] * h,
                              mapped[next_tap]["char"]))
                next_tap += 1
            shown = [s for s in shown if s[0] > t]
            for _, x, y, ch in shown:
                cv2.putText(img, ch, (int(x), int(y) - 12), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (92, 214, 240), 2, cv2.LINE_AA)
            if writer is None:
                writer = _Writer(out, w, h, 25, silent=True)
            writer.write(img)
            n += 1
        if writer is not None:
            writer.close()
            return str(out)
    except Exception:
        return None
    return None


def run(case, job) -> dict:
    opts = case.meta.get("options") or {}
    files = case.inputs("video")
    if not files:
        raise RuntimeError("add a video of the hand over the phone keyboard")
    signals: list[dict] = []
    media: list[dict] = []
    images: list[dict] = []
    items: list[dict] = []
    scenes: list[dict] = []
    texts: list[dict] = []
    notes = ["The letters are a guess: the grid is recognised from the tap points, not from the "
             "keyboard you can see. Check the recording before using the text.",
             "A sideways view works best: the finger must go down toward the keys and come back up."]
    iid = 0
    for k, (name, p) in enumerate(files):
        job.update(0.0, f"reading {name}")
        from ..ingest.file import iter_video, probe
        import mediapipe as mp
        dur = probe(p).get("duration") or 0
        hands = _load_hands()
        points: list[tuple[float, float, float]] = []
        ts: list[float] = []
        frames_with = frames_tot = 0
        last_obs = None
        for t, rgb in iter_video(p, max_side=640):
            if job.cancel.is_set():
                break
            h, w = rgb.shape[:2]
            frames_tot += 1
            if frames_tot % 2:
                continue
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb))
            try:
                res = hands.detect_for_video(mp_img, int(t * 1000))
            except Exception:
                continue
            if res.hand_landmarks:
                o = _observe(res.hand_landmarks, w, h, "tip")
                if o:
                    frames_with += 1
                    points.append((o["tip"][0], o["tip"][1], o["size"]))
                    ts.append(t)
                    last_obs = o
            if dur and frames_tot % 20 == 0:
                job.update(0.05 + 0.7 * min(1.0, t / dur), f"following the hand in {name}")
        cov = frames_with / max(1, frames_tot // 2)
        if len(points) < 10:
            signals.append(cm.signal(name, "hand not followed", 0, "warn",
                                     "the hand over the keyboard was not visible: film from the side"))
            media.append(case.media(f"v{k}", name, p))
            continue
        media.append(case.media(f"v{k}", name, p))
        job.update(0.8, f"looking for taps in {name}")
        taps = _taps(points, ts)
        if len(taps) < 4:
            signals.append(cm.signal(name, "few taps found", 0, "warn",
                                     "the finger did not come down on the keys clearly"))
            continue
        grid = infer_grid(taps)
        if grid is None:
            # griglia non riconosciuta: esce comunque la sequenza delle posizioni
            mapped = [{"t": tp["t"], "char": "?", "conf": 0.0, "col": 0, "row": 0, "dist": 0.0}
                      for tp in taps]
            signals.append(cm.signal(name, "grid not recognised", 0, "warn",
                                     "the tap points do not form regular rows and columns"))
        else:
            mapped = _map_chars(taps, grid)
            signals.append(cm.signal(f"{name}: keyboard grid", f"{grid['n_rows']} rows · fit {grid['fit']}",
                                     grid["fit"], "ok" if grid["fit"] > 0.5 else "warn",
                                     "rows and columns recognised from the tap points alone"))
        confs = [m["conf"] for m in mapped]
        mean_conf = float(np.mean(confs))
        signals.append(cm.signal(f"{name}: taps", f"{len(taps)}", min(1, len(taps) / 40), "info"))
        signals.append(cm.signal(f"{name}: guess quality", f"{round(100 * mean_conf)}%", mean_conf,
                                 "ok" if mean_conf > 0.6 else ("warn" if mean_conf > 0.35 else "info")))
        dur_t = taps[-1]["t"] - taps[0]["t"] if len(taps) > 1 else 0
        cpm = len(taps) / dur_t * 60 if dur_t > 0 else 0
        signals.append(cm.signal(f"{name}: speed", f"{cpm:.0f} taps/min", min(1, cpm / 120), "info"))
        # scena 3D: la tastiera virtuale con i punti dei battiti
        if grid:
            sc = cm.scene(f"Keyboard · {name}", "The tap points on the recognised grid: drag to rotate.",
                          yaw=0, pitch=40)
            # ogni riga è uno strato in profondità
            for ri, row in enumerate(grid["centers"]):
                z = (ri - grid["n_rows"] / 2) * 0.5
                for ci, (cx, cy) in enumerate(row):
                    x = (cx / max(1.0, max(t["x"] for t in taps))) * 2 - 1
                    # riquadro della cella
                    half = 0.08
                    sc["quads"].append({"pts": [[x - half, 0, z - half * 0.4], [x + half, 0, z - half * 0.4],
                                                 [x + half, 0, z + half * 0.4], [x - half, 0, z + half * 0.4]],
                                        "label": (LAYOUT[ri][ci] if ri < len(LAYOUT) and ci < len(LAYOUT[ri]) else "")})
            for m in mapped:
                tp = next((tp for tp in taps if abs(tp["t"] - m["t"]) < 1e-6), None)
                if tp is None:
                    continue
                x = (tp["x"] / max(1.0, max(t2["x"] for t2 in taps))) * 2 - 1
                z = (m["row"] - ROWS / 2) * 0.5
                col = "#5CD6F0" if m["conf"] > 0.6 else ("#FF9F43" if m["conf"] > 0.35 else "#86A0B6")
                sc["points"].append({"p": [x, 0.05, z], "color": col, "size": 4, "label": m["char"]})
            scenes.append(sc)
        # scena 3D della mano
        if last_obs is not None:
            o = last_obs
            hand_sc = cm.scene(f"Hand · {name}", "The hand in 3D: the index finger is the one that taps.",
                               yaw=0, pitch=0)
            pts3 = [[float((o["lm"][i, 0] - o["lm"][9, 0]) / o["size"] * 1.6),
                     float(-(o["lm"][i, 1] - o["lm"][9, 1]) / o["size"] * 1.6),
                     float(o["lz"][i] / o["size"] * 1.6)] for i in range(21)]
            for a, b in HAND_EDGES:
                hand_sc["lines"].append({"pts": [pts3[a], pts3[b]], "color": "#86A0B6", "width": 2})
            for i, pt in enumerate(pts3):
                hand_sc["points"].append({"p": pt, "color": "#FF9F43" if i == 8 else "#5CD6F0",
                                          "size": 4 if i == 8 else 2.5,
                                          "label": "index" if i == 8 else None})
            scenes.append(hand_sc)
        # immagine: i punti dei battiti su una griglia
        try:
            w_img, h_img = 1000, 600
            img = np.full((h_img, w_img, 3), 12, np.uint8)
            x_max = max(t["x"] for t in taps) or 1
            y_max = max(t["y"] for t in taps) or 1
            for m, tp in zip(mapped, taps):
                x = int(tp["x"] / x_max * (w_img - 40)) + 20
                y = int(tp["y"] / y_max * (h_img - 40)) + 20
                col = (240, 214, 92) if m["conf"] > 0.6 else ((67, 159, 255) if m["conf"] > 0.35 else (134, 160, 182))
                cv2.circle(img, (x, y), 6, col, 2)
                cv2.putText(img, m["char"], (x + 8, y - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.7, col, 2)
            images.append({"file": cm.save(case, f"taps_{k}.png", img, 1200),
                           "caption": f"{name}: tap positions with the guessed letter"})
        except Exception:
            pass
        # video con le lettere
        ov = _overlay(p, taps, mapped, case, f"fingov_{k}.mp4")
        if ov:
            media.append(case.media(f"fingov{k}", f"{name} (taps)", Path(ov)))
        # testo indovinato
        text = "".join(m["char"] for m in mapped)
        texts.append({"name": f"Letters guessed in {name}",
                      "text": f"{text}\n\n{len(mapped)} taps, mean confidence {round(100 * mean_conf)}%. "
                              "Every letter is a guess from the tap position."})
        # le battute come punti
        for m in mapped[:40]:
            iid += 1
            items.append({"id": iid, "media": f"v{k}", "t": m["t"],
                          "title": f"Tap at {m['t']:.1f}s · «{m['char']}» ({round(100 * m['conf'])}%)",
                          "text": f"column {m['col'] + 1}, row {m['row'] + 1}, distance {m['dist']} px",
                          "tone": "ok" if m["conf"] > 0.6 else ("warn" if m["conf"] > 0.35 else "info")})
        job.update(1.0)
    if not items:
        return cm.result("fingers", "NO TAPS FOUND", "warn", "No clear taps on the keyboard.",
                         signals=signals, media=media, images=images, scenes=scenes,
                         texts=texts, notes=notes)
    label = "TYPING REBUILT"
    tone = "ok"
    return cm.result("fingers", label, tone,
                     f"{len(items)} taps, letters guessed from the tap grid.",
                     signals=signals, media=media, images=images, items=items,
                     scenes=scenes, texts=texts, notes=notes)
