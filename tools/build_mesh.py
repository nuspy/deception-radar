"""Costruisce `radar/assets/mesh.json`: la rete ridotta del volto e le zone.

- zona di ognuno dei 478 punti (sopracciglia, occhi, naso, guance, bocca, mandibola, fronte);
- un sottoinsieme di circa 125 punti scelti in modo uniforme sulla superficie del volto
  (campionamento del punto più lontano, con la distanza misurata in passi sulla tesselazione);
- i tratti tra i punti del sottoinsieme: due punti sono collegati se le loro regioni di
  Voronoi sulla tesselazione si toccano. Nessuna immagine serve: basta la topologia.

Si esegue una volta: `python tools/build_mesh.py`. Il file risultante lo leggono il motore e la GUI.
"""
from __future__ import annotations

import json
from collections import deque
from pathlib import Path

from mediapipe.tasks.python.vision.face_landmarker import FaceLandmarksConnections as C

OUT = Path(__file__).resolve().parent.parent / "radar" / "assets" / "mesh.json"
N_MESH = 468  # i 10 punti delle iridi non sono nella tesselazione
TARGET = 125


def pairs(conns):
    return [(c.start, c.end) for c in conns]


def vertices(conns):
    s = set()
    for a, b in pairs(conns):
        s.add(a)
        s.add(b)
    return s


def bfs_owner(adj, seeds: dict[int, int]) -> tuple[dict[int, int], dict[int, int]]:
    """Ogni vertice prende il proprietario del seme più vicino (in passi)."""
    owner = dict(seeds)
    dist = {v: 0 for v in seeds}
    q = deque(seeds)
    while q:
        u = q.popleft()
        for w in adj[u]:
            if w not in owner:
                owner[w] = owner[u]
                dist[w] = dist[u] + 1
                q.append(w)
    return owner, dist


def main() -> None:
    tess = pairs(C.FACE_LANDMARKS_TESSELATION)
    adj: dict[int, set[int]] = {i: set() for i in range(N_MESH)}
    for a, b in tess:
        adj[a].add(b)
        adj[b].add(a)

    # --- zone --------------------------------------------------------------
    zone_seeds: dict[str, set[int]] = {
        "brows": vertices(C.FACE_LANDMARKS_LEFT_EYEBROW) | vertices(C.FACE_LANDMARKS_RIGHT_EYEBROW),
        "eyes": vertices(C.FACE_LANDMARKS_LEFT_EYE) | vertices(C.FACE_LANDMARKS_RIGHT_EYE),
        "mouth": vertices(C.FACE_LANDMARKS_LIPS),
        "nose": vertices(C.FACE_LANDMARKS_NOSE),
        # le guance non sono un gruppo di MediaPipe: semi scelti a mano al centro degli zigomi
        "cheeks": {50, 280, 205, 425, 187, 411, 123, 352, 117, 346},
        "forehead": {10, 151, 9, 108, 337, 67, 297, 109, 338, 69, 299},
        "jaw": {152, 175, 199, 148, 377, 176, 400, 149, 378, 136, 365},
    }
    seeds = {}
    for z, vs in zone_seeds.items():
        for v in vs:
            if v < N_MESH:
                seeds[v] = z
    owner, _ = bfs_owner(adj, seeds)
    zone_of = [owner.get(i, "cheeks") for i in range(N_MESH)]
    # iridi: occhi
    zone_of += ["eyes"] * 10

    # --- sottoinsieme uniforme --------------------------------------------
    oval = [c.start for c in C.FACE_LANDMARKS_FACE_OVAL]
    key = [
        33, 133, 159, 145, 362, 263, 386, 374,          # occhi: angoli e palpebre
        70, 105, 107, 336, 334, 300,                    # sopracciglia
        61, 291, 0, 17, 13, 14, 37, 267, 84, 314,       # bocca
        1, 4, 98, 327, 168, 6, 195,                     # naso
        152, 10,                                        # mento, fronte
    ] + oval[::2]
    chosen = list(dict.fromkeys(key))
    while len(chosen) < TARGET:
        _, dist = bfs_owner(adj, {v: v for v in chosen})
        far = max(range(N_MESH), key=lambda v: dist.get(v, 0))
        chosen.append(far)

    owner, _ = bfs_owner(adj, {v: v for v in chosen})
    edges = set()
    for a, b in tess:
        oa, ob = owner[a], owner[b]
        if oa != ob:
            edges.add((min(oa, ob), max(oa, ob)))
    pos = {v: i for i, v in enumerate(chosen)}
    edge_list = sorted((pos[a], pos[b]) for a, b in edges)

    # iridi: due punti in più, collegati agli angoli dell'occhio
    iris = [468, 473]
    for v in iris:
        pos[v] = len(chosen)
        chosen.append(v)
    for iv, corners in ((468, (33, 133, 159, 145)), (473, (362, 263, 386, 374))):
        for c in corners:
            edge_list.append((pos[c], pos[iv]))

    data = {
        "subset": chosen,
        "edges": edge_list,
        "zones": ["brows", "eyes", "nose", "cheeks", "mouth", "jaw", "forehead"],
        "zone_of": zone_of,
        # punti per il mirino e per l'allineamento della vista nel cerchio
        "anchors": {"eye_r": 33, "eye_l": 263, "eye_r_in": 133, "eye_l_in": 362,
                    "nose": 1, "chin": 152, "forehead": 10, "mouth_r": 61, "mouth_l": 291},
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print(f"{OUT}: {len(chosen)} punti, {len(edge_list)} tratti")


if __name__ == "__main__":
    main()
