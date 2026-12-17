"""La rete ridotta del volto (costruita da `tools/build_mesh.py`) e la sua codifica compatta."""
from __future__ import annotations

import base64
from functools import lru_cache

import numpy as np

from ..config import asset


@lru_cache(maxsize=1)
def mesh() -> dict:
    return asset("mesh.json")


@lru_cache(maxsize=1)
def subset() -> np.ndarray:
    return np.array(mesh()["subset"], np.int32)


def encode_pts(lm: np.ndarray) -> str:
    """I punti del sottoinsieme, x e y × 10000 in int16, in base64 (circa 680 caratteri)."""
    xy = np.clip(lm[subset(), :2] * 10000, -32000, 32000).astype("<i2")
    return base64.b64encode(xy.tobytes()).decode("ascii")


def encode_many(lms: np.ndarray) -> str:
    """Molti fotogrammi insieme: (N, 478, 3) → base64 di N × punti × 2 int16."""
    if len(lms) == 0:
        return ""
    xy = np.clip(lms[:, subset(), :2] * 10000, -32000, 32000).astype("<i2")
    return base64.b64encode(xy.tobytes()).decode("ascii")
