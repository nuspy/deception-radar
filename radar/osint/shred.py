"""Ricomposizione di fogli passati nel distruggidocumenti, da una scansione o foto dei pezzi.

1. I pezzi si separano dallo sfondo e si raddrizzano.
2. Di ogni bordo si prende il profilo dell'inchiostro; due bordi stanno vicini se i profili continuano.
3. Strisce: l'ordine migliore è un cammino minimo (anche con strisce capovolte). Coriandoli: si
   agganciano le coppie migliori in una griglia.
4. La persona controlla: sposta, capovolge, e l'immagine si ridisegna.
"""
from __future__ import annotations

import cv2
import numpy as np

from . import common as cm


def segment(img: np.ndarray) -> list[dict]:
    """Pezzi di un'immagine: ritaglio raddrizzato, maschera, posizione nella scansione."""
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
    b = max(4, min(img.shape[:2]) // 100)
    border = np.concatenate([lab[:b].reshape(-1, 3), lab[-b:].reshape(-1, 3),
                             lab[:, :b].reshape(-1, 3), lab[:, -b:].reshape(-1, 3)])
    dist = np.linalg.norm(lab - np.median(border, axis=0), axis=2)
    d8 = np.clip(dist, 0, 255).astype(np.uint8)
    thr, _ = cv2.threshold(d8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = (dist > max(18.0, thr * 0.5)).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    for c in cnts:
        area = cv2.contourArea(c)
        if area <= img.shape[0] * img.shape[1] * 0.0008:
            continue
        rect = cv2.minAreaRect(c)
        (cx, cy), (rw, rh), ang = rect
        # l'inchiostro sul taglio può somigliare allo sfondo: un pezzo quasi rettangolare si prende intero
        if area > 0.82 * rw * rh:
            c = np.round(cv2.boxPoints(rect)).astype(np.int32).reshape(-1, 1, 2)
        if rw < rh:
            rw, rh, ang = rh, rw, ang + 90
        # ora `ang` è la direzione del lato lungo
        long_ratio = rw / max(rh, 1)
        if long_ratio > 2.5:
            turn = ((ang - 90 + 90) % 180) - 90   # strisce: lato lungo verticale
        else:
            turn = ((ang + 45) % 90) - 45         # coriandoli: il lato più vicino agli assi
        x, y, w, h = cv2.boundingRect(c)
        pad = int(max(w, h) * 0.6) + 4
        x0, y0 = max(0, int(cx) - pad), max(0, int(cy) - pad)
        x1, y1 = min(img.shape[1], int(cx) + pad), min(img.shape[0], int(cy) + pad)
        filled = np.zeros(mask.shape, np.uint8)
        cv2.drawContours(filled, [c], -1, 255, -1)
        sub, m = img[y0:y1, x0:x1], filled[y0:y1, x0:x1]
        M = cv2.getRotationMatrix2D((cx - x0, cy - y0), turn, 1.0)
        size = (x1 - x0, y1 - y0)
        rot = cv2.warpAffine(sub, M, size, flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        rm = cv2.warpAffine(m, M, size, flags=cv2.INTER_NEAREST)
        rm = cv2.erode(rm, np.ones((3, 3), np.uint8), iterations=2)  # rifilo: l'orlo è mescolato allo sfondo
        ys, xs = np.nonzero(rm)
        if not len(xs):
            continue
        out.append({"img": rot[ys.min():ys.max() + 1, xs.min():xs.max() + 1],
                    "mask": rm[ys.min():ys.max() + 1, xs.min():xs.max() + 1] > 0,
                    "at": [cx / img.shape[1], cy / img.shape[0]], "angle": float(turn),
                    "ratio": float(long_ratio)})
    return out


def flip(p: dict) -> dict:
    return {**p, "img": p["img"][::-1, ::-1], "mask": p["mask"][::-1, ::-1]}


def _edge(p: dict, side: str) -> np.ndarray:
    """Inchiostro (0 bianco, 1 nero) lungo un bordo, saltando il pixel più esterno (taglio sfrangiato)."""
    img, mask = p["img"], p["mask"]
    g = cv2.cvtColor(np.ascontiguousarray(img), cv2.COLOR_BGR2GRAY).astype(np.float32)
    paper = float(np.percentile(g[mask], 90)) or 255.0
    ink = np.clip((paper - g) / max(paper * 0.6, 1), 0, 1)
    if side in ("top", "bottom"):
        ink, mask = ink.T, mask.T
        side = "left" if side == "top" else "right"
    out = np.zeros(mask.shape[0], np.float32)
    for y in range(mask.shape[0]):
        xs = np.flatnonzero(mask[y])
        if len(xs):
            sl = xs[1:4] if side == "left" else xs[-4:-1]
            if len(sl):
                out[y] = ink[y, sl].mean()
    return out


def _cost(a: np.ndarray, b: np.ndarray, shift: int = 6) -> float:
    """0 = i due profili continuano perfettamente, 1 = per niente."""
    n = min(len(a), len(b))
    a = cv2.GaussianBlur(a[:n].reshape(-1, 1), (1, 5), 0).ravel()
    b = cv2.GaussianBlur(b[:n].reshape(-1, 1), (1, 5), 0).ravel()
    ink = float(a.sum() + b.sum())
    if ink < 4:
        return 0.55  # due bordi bianchi: non dicono nulla
    best = 1.0
    for s in range(-min(shift, n // 4), min(shift, n // 4) + 1):
        x, y = (a[s:], b[:n - s]) if s >= 0 else (a[:n + s], b[-s:])
        d = float(np.abs(x - y).sum()) / (float(x.sum() + y.sum()) + 1e-6)
        best = min(best, d + 0.004 * abs(s))
    k = min(1.0, ink / 30)  # poco inchiostro: la somiglianza pesa di meno
    return best * k + 0.55 * (1 - k)


def _text_rows(pieces: list[dict]) -> list[tuple[int, int]]:
    """Le righe di testo, dai pezzi allineati in cima."""
    H = max(p["img"].shape[0] for p in pieces)
    acc = np.zeros(H)
    for p in pieces:
        g = cv2.cvtColor(np.ascontiguousarray(p["img"]), cv2.COLOR_BGR2GRAY)
        d = ((g < 128) & p["mask"]).sum(axis=1)
        acc[:len(d)] += d
    rows, y = [], 0
    while y < H:
        if acc[y] > 3:
            a = y
            while y < H and acc[y] > 3:
                y += 1
            if 8 <= y - a <= 120:
                rows.append((max(0, a - 6), min(H, y + 6)))
        y += 1
    return rows[:12]


def _read_seam(a: dict, b: dict, rows) -> float:
    """Quanto si legge bene a cavallo del taglio tra due strisce affiancate (0..1, la riga peggiore)."""
    from .ocr import _load
    rec = _load()["text"]
    wa, wb = (np.where(p["mask"][..., None], p["img"], np.uint8(255)) for p in (a, b))
    h = min(wa.shape[0], wb.shape[0])
    pair = np.hstack([wa[:h], np.full((h, 4, 3), 255, np.uint8), wb[:h]])
    k = wa.shape[1] + 2
    scores = []
    for y0, y1 in rows:
        c = pair[y0:y1]
        if c.size == 0 or (c[:, max(0, k - 12):k + 12] < 128).sum() < 12:
            continue
        c = cv2.resize(c, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        c = cv2.copyMakeBorder(c, 12, 12, 24, 24, cv2.BORDER_CONSTANT, value=(255, 255, 255))
        res, _ = rec(c, use_det=False, use_cls=False, use_rec=True)
        scores.append(float(res[0][1]) if res and res[0][0].strip() else 0.0)
    return min(scores) if scores else 0.45


def pair_costs(pieces: list[dict], try_flip: bool = True, job=None):
    """Costo di ogni accostamento (a sinistra, a destra): bordi, e per i candidati migliori anche la lettura."""
    n = len(pieces)
    states = [(i, f) for i in range(n) for f in ((False, True) if try_flip else (False,))]
    shaped = {s: flip(pieces[s[0]]) if s[1] else pieces[s[0]] for s in states}
    L = {s: _edge(shaped[s], "left") for s in states}
    R = {s: _edge(shaped[s], "right") for s in states}
    C = {(a, b): _cost(R[a], L[b]) for a in states for b in states if a[0] != b[0]}
    rows = _text_rows(pieces)
    keep = len(states) if n <= 20 else 8
    for k, a in enumerate(states):
        if job is not None:
            job.update(0.2 + 0.55 * k / len(states), "reading across the possible seams")
        best = sorted((b for b in states if b[0] != a[0]), key=lambda b: C[(a, b)])[:keep]
        for b in best:
            C[(a, b)] = 0.4 * C[(a, b)] + 0.6 * (1 - _read_seam(shaped[a], shaped[b], rows))
    # il margine del foglio è bianco: costa poco cominciare o finire con un bordo senza inchiostro
    start = {s: min(1.0, float(L[s].mean()) * 8) for s in states}
    end = {s: min(1.0, float(R[s].mean()) * 8) for s in states}
    return states, C, start, end


def order_strips(costs, locks=()) -> list[tuple[int, bool]]:
    """Ordine da sinistra a destra, ciascuna striscia con il suo verso. `locks`: accostamenti confermati
    dalla persona, [((i, capovolta), (j, capovolta))]."""
    states, C, start, end = costs
    C = dict(C)
    try_flip = any(f for _, f in states)
    for a, b in locks:
        for x, y in [(a, b)] + ([((b[0], not b[1]), (a[0], not a[1]))] if try_flip else []):
            for s in states:
                if s[0] != x[0] and s[0] != y[0]:
                    C[(x, s)] = C.get((x, s), 1) + 4
                    C[(s, y)] = C.get((s, y), 1) + 4
            C[(x, y)] = -4.0
    n = len({s[0] for s in states})

    def total(path):
        return start[path[0]] + end[path[-1]] + sum(C[(a, b)] for a, b in zip(path, path[1:]))

    best_path = None
    for seed in sorted(states, key=lambda s: start[s])[:16]:
        path, used = [seed], {seed[0]}
        while len(path) < n:
            nxt = min((s for s in states if s[0] not in used), key=lambda s: C[(path[-1], s)])
            path.append(nxt)
            used.add(nxt[0])
        if best_path is None or total(path) < total(best_path):
            best_path = path
    path, score = best_path, total(best_path)

    def better():
        for size in (1, 2, 3, 4, 6, 8, 12):
            for i in range(0, n - size + 1):
                block = path[i:i + size]
                rest = path[:i] + path[i + size:]
                variants = [block] + ([[(x, not f) for x, f in block[::-1]]] if try_flip else [])
                for v in variants:
                    for j in range(len(rest) + 1):
                        cand = rest[:j] + v + rest[j:]
                        sc = total(cand)
                        if sc < score - 1e-6:
                            return cand, sc
        return None

    for _ in range(min(120, 3 * n)):
        found = better()  # spostamento di blocchi (e capovolgimento del blocco)
        if found is None:
            break
        path, score = found
    return path


def order_grid(pieces: list[dict]) -> list[tuple[int, int, int]]:
    """Coriandoli dritti: (pezzo, colonna, riga). Si uniscono i gruppi dalle coppie più sicure."""
    n = len(pieces)
    E = {s: [_edge(p, s) for p in pieces] for s in ("left", "right", "top", "bottom")}
    links = []
    for i in range(n):
        for j in range(n):
            if i != j:
                links.append((_cost(E["right"][i], E["left"][j], 4), i, j, 1, 0))
                links.append((_cost(E["bottom"][i], E["top"][j], 4), i, j, 0, 1))
    links.sort()
    group = list(range(n))
    cells = {i: {i: (0, 0)} for i in range(n)}
    cols_max = max(2, int(round(np.sqrt(n) * 2)))
    for _, i, j, dx, dy in links:
        a, b = group[i], group[j]
        if a == b:
            continue
        ax, ay = cells[a][i]
        bx, by = cells[b][j]
        off = (ax + dx - bx, ay + dy - by)
        moved = {k: (x + off[0], y + off[1]) for k, (x, y) in cells[b].items()}
        taken = set(cells[a].values())
        if taken & set(moved.values()):
            continue
        every = [*taken, *moved.values()]
        if max(c[0] for c in every) - min(c[0] for c in every) >= cols_max \
                or max(c[1] for c in every) - min(c[1] for c in every) >= cols_max:
            continue
        cells[a].update(moved)
        for k in cells[b]:
            group[k] = a
        del cells[b]
    out, row0 = [], 0
    for g in sorted(cells.values(), key=lambda g: -len(g)):
        mx, my = min(x for x, _ in g.values()), min(y for _, y in g.values())
        out += [(k, x - mx, y - my + row0) for k, (x, y) in g.items()]
        row0 = max(r for _, _, r in out) + 1
    return out


def _width(p: dict) -> int:
    rows = p["mask"].sum(axis=1)
    return int(round(float(np.median(rows[rows > 0]))))


def compose(pieces: list[dict], layout: list[dict]) -> tuple[np.ndarray, dict]:
    """`layout`: [{i, flip, col, row}] → pagina ricomposta su bianco e il centro di ogni pezzo."""
    ps = {x["i"]: (flip(pieces[x["i"]]) if x.get("flip") else pieces[x["i"]]) for x in layout}
    cols = sorted({x.get("col", 0) for x in layout})
    rows = sorted({x.get("row", 0) for x in layout})
    cw = {c: max(_width(ps[x["i"]]) for x in layout if x.get("col", 0) == c) for c in cols}
    rh = {r: max(ps[x["i"]]["img"].shape[0] for x in layout if x.get("row", 0) == r) for r in rows}
    W, H = sum(cw.values()), sum(rh.values())
    page = np.full((H + 20, W + 60, 3), 255, np.uint8)
    centres = {}
    for x in layout:
        p = ps[x["i"]]
        ox = 30 + sum(cw[c] for c in cols if c < x.get("col", 0))
        oy = 10 + sum(rh[r] for r in rows if r < x.get("row", 0))
        h, w = p["mask"].shape
        ox -= (w - cw[x.get("col", 0)]) // 2
        x0, y0 = max(0, ox), max(0, oy)
        x1, y1 = min(page.shape[1], ox + w), min(page.shape[0], oy + h)
        m = p["mask"][y0 - oy:y1 - oy, x0 - ox:x1 - ox]
        page[y0:y1, x0:x1][m] = p["img"][y0 - oy:y1 - oy, x0 - ox:x1 - ox][m]
        centres[x["i"]] = (ox + w / 2, oy + h / 2)
    return page, centres


def _ocr(img: np.ndarray) -> tuple[list[str], float]:
    from .ocr import texts_in
    found = texts_in(img)
    found.sort(key=lambda h: (round(h["box"][1] / 20), h["box"][0]))
    return [h["text"] for h in found], sum(len(h["text"]) * h["conf"] ** 4 for h in found)


def _pieces(case) -> list[dict]:
    out = []
    for name, p in case.inputs("image"):
        out += [{**x, "source": name} for x in segment(cm.imread(p))]
    return out


def render(case, pieces: list[dict], layout: list[dict], mode: str, media: list[dict], version: int = 0) -> dict:
    """Il risultato per un ordine dato (quello trovato, o quello corretto a mano)."""
    page, centres = compose(pieces, layout)
    lines, _ = _ocr(page)
    out = cm.save(case, f"assembled{version}.png", page, 2400)
    ims = [cm.save(case, f"piece{i:03d}.png", np.where(p["mask"][..., None], p["img"], np.uint8(255)), 1600)
           for i, p in enumerate(pieces)]
    seams = []
    if mode == "strips":
        prep = [flip(pieces[x["i"]]) if x["flip"] else pieces[x["i"]] for x in layout]
        seams = [1 - _cost(_edge(a, "right"), _edge(b, "left")) for a, b in zip(prep, prep[1:])]
    conf = float(np.mean(seams)) if seams else None
    items = [{"id": k, "title": f"Seam {k + 1} → {k + 2}", "text": f"edge continuity {s:.0%} · check it", "tone": "warn"}
             for k, s in enumerate(seams) if s < 0.45]
    signals = [cm.signal("Pieces found", str(len(pieces)), min(1, len(pieces) / 40), "info"),
               cm.signal("Cut type", "strips" if mode == "strips" else "cross-cut", 0, "info"),
               cm.signal("Text lines read", str(len(lines)), min(1, len(lines) / 30), "ok" if lines else "warn")]
    if conf is not None:
        signals.append(cm.signal("Average seam continuity", f"{conf:.0%}", conf, "ok" if conf > 0.6 else "warn",
                                 f"{len(items)} doubtful seam(s)"))
    res = cm.result("shred", "PAGE REASSEMBLED" if lines else "ASSEMBLED, NOT READABLE", "ok" if lines else "warn",
                    "Proposed order: check it by eye and move or flip the pieces where the text does not flow.",
                    conf, signals=signals, items=items, media=media, mode=mode, layout=layout, pieces=ims,
                    images=[{"file": out, "caption": "Reassembled page"}],
                    texts=[{"name": "Text read on the reassembled page", "text": "\n".join(lines)}])
    # 3D: i pezzi da come erano sparsi a dove vanno (il cursore muove da una disposizione all'altra)
    sc = cm.scene("From the heap to the page", "Move the slider: pieces travel from the scan to their place. Drag to turn.",
                  yaw=0, pitch=20, morph=True)
    H, W = page.shape[:2]
    scale = 2.4 / max(H, W)
    for x in layout:
        p = pieces[x["i"]]
        h, w = p["mask"].shape

        def quad(cx, cy, z, turn=0.0):
            c, s = np.cos(turn), np.sin(turn)
            return [[float(cx + (dx * c - dy * s) * scale), float(cy - (dx * s + dy * c) * scale), float(z)]
                    for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]

        px, py = centres[x["i"]]
        end = quad((px - W / 2) * scale, (H / 2 - py) * scale, 0.0, np.pi if x.get("flip") else 0.0)
        start = quad((p["at"][0] - 0.5) * 2.8, (0.5 - p["at"][1]) * 2.0, 0.35 * ((x["i"] % 5) / 4), np.radians(p["angle"]))
        sc["quads"].append({"pts": end, "from": start, "image": ims[x["i"]], "label": str(x["i"] + 1)})
    res["scenes"].append(sc)
    return res


def run(case, job) -> dict:
    files = case.inputs("image")
    if not files:
        raise RuntimeError("add a scan or a photo of the pieces on a plain, contrasting background")
    opt = case.meta.get("options", {})
    media = [case.media(f"m{k}", name, p) for k, (name, p) in enumerate(files)]
    job.update(0.05, "separating the pieces from the background")
    pieces = _pieces(case)
    if len(pieces) < 2:
        raise RuntimeError("fewer than two pieces found: use a plain background that contrasts with the paper")
    mode = opt.get("mode") or "auto"
    if mode == "auto":
        mode = "strips" if np.median([p["ratio"] for p in pieces]) > 3.5 else "crosscut"
    if len(pieces) > (200 if mode == "strips" else 400):
        raise RuntimeError(f"{len(pieces)} pieces: too many for one run, split the scans by page")
    job.update(0.2, f"matching the edges of {len(pieces)} pieces")
    if mode == "strips":
        flips = bool(opt.get("flips", True))
        costs = pair_costs(pieces, flips, job)
        path = order_strips(costs)
        # il foglio intero potrebbe essere capovolto: decide quale dei due si legge meglio
        a = [{"i": i, "flip": f, "col": k, "row": 0} for k, (i, f) in enumerate(path)]
        layout = a
        if flips:
            b = [{"i": i, "flip": not f, "col": k, "row": 0} for k, (i, f) in enumerate(path[::-1])]
            job.update(0.8, "reading the page to choose which way is up")
            if _ocr(compose(pieces, b)[0])[1] > _ocr(compose(pieces, a)[0])[1]:
                layout = b
    else:
        layout = [{"i": i, "flip": False, "col": c, "row": r} for i, c, r in order_grid(pieces)]
    job.update(0.9, "composing the page")
    res = render(case, pieces, layout, mode, media)
    if mode == "strips":
        res["neighbours"] = _neighbours(costs)
    return res


def _neighbours(costs, k: int = 4) -> dict:
    """Per ogni striscia (diritta o capovolta) le vicine di destra più probabili."""
    states, C, _, _ = costs
    return {f"{a[0]}:{int(a[1])}": [[b[0], int(b[1])] for b in
                                    sorted((b for b in states if b[0] != a[0]), key=lambda b: C[(a, b)])[:k]]
            for a in states}


def reorder(case, layout: list[dict], locks: list | None = None, solve: bool = False) -> dict:
    """Correzione a mano dalla GUI: un ordine dato, oppure «blocca queste coppie e risolvi il resto»."""
    res = case.read("result.json", {}) or {}
    pieces = _pieces(case)
    if sorted(x["i"] for x in layout) != list(range(len(pieces))):
        raise ValueError("the order must contain every piece exactly once")
    clean = [{"i": int(x["i"]), "flip": bool(x.get("flip")), "col": int(x.get("col", 0)), "row": int(x.get("row", 0))}
             for x in layout]
    mode = res.get("mode") or "strips"
    locks = [[int(v) for v in pair] for pair in locks or []]
    neighbours = res.get("neighbours")
    if solve and mode == "strips":
        by = {x["i"]: x["flip"] for x in clean}
        flips = bool(case.meta.get("options", {}).get("flips", True)) or any(by.values())
        costs = pair_costs(pieces, flips)
        path = order_strips(costs, [((a, by[a]), (b, by[b])) for a, b in locks])
        clean = [{"i": i, "flip": f, "col": k, "row": 0} for k, (i, f) in enumerate(path)]
        neighbours = _neighbours(costs)
    version = int(res.get("version") or 0) + 1
    out = render(case, pieces, clean, mode, res.get("media") or [], version)
    out.update(manual=True, version=version, locks=locks, neighbours=neighbours)
    return out
