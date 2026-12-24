"""Il modello con visione del kit: quello assegnato a «Location hypotheses» in Impostazioni."""
from __future__ import annotations

import base64

import cv2
import numpy as np

from ..llm import router

FUNC = "geolocalizzazione"


def backend() -> str | None:
    """Il modello assegnato a «Location hypotheses» in Impostazioni (un modello piccolo sul PC non basta a
    riconoscere i luoghi: per quello servono la ricerca per immagini e la mappa)."""
    return "route" if router.configured(FUNC) else None


def _jpeg(img: np.ndarray, side: int) -> bytes:
    s = min(1.0, side / max(img.shape[:2]))
    if s < 1:
        img = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()


def ask(system: str, prompt: str, images: list[np.ndarray], job=None, max_tokens: int = 2000) -> dict:
    """Risposta JSON del modello. `images` BGR."""
    if backend() is None:
        raise RuntimeError("no vision model: assign one to “Location hypotheses” in Settings")
    b64 = [base64.b64encode(_jpeg(i, 1280)).decode("ascii") for i in images]
    text, _ = router.complete_vision(FUNC, system, prompt, b64, max_tokens=max_tokens)
    return router.parse_json(text)


def name() -> str:
    return router.describe(FUNC).get("label", "?")
