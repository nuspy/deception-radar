"""Ricerca del luogo guidata da un LLM (scelto con llmswitch): ipotesi dagli indizi e dalle osservazioni
della persona, ricerche in rete per controllarle, ipotesi aggiornate. Il modello propone, la persona verifica."""
from __future__ import annotations

import base64

import cv2

from ..factcheck import search as srch
from ..llm import harness, router, routing

FUNC = "geolocalizzazione"
SYS = (
    "You help an open-source investigator find where (and when) a recording was made. You get measured clues, "
    "writings seen in the frames, the investigator's own observations and hints (trust them over your guesses, but say "
    "when a clue contradicts them), and optionally web search results. Propose places, never certainties. For each "
    "hypothesis say which clues support it and which speak against it. Propose web searches that would confirm or rule "
    "out each one, what the investigator should look for in the material, and questions only they can answer. "
    "Never identify or locate a private person: the subject is the place. Reply with JSON only: "
    '{"hypotheses":[{"place":"","lat":0,"lon":0,"radius_km":0,"confidence":0.0,"supports":[""],"against":[""]}],'
    '"searches":[""],"checks":[""],"questions":[""]}'
)


def _ask(prompt: str, frames: list, job) -> tuple[dict, dict]:
    if frames and routing.route(FUNC).get("mode") != "harness":
        imgs = []
        for f in frames:
            s = min(1.0, 768 / max(f.shape[:2]))
            _, buf = cv2.imencode(".jpg", cv2.resize(f, None, fx=s, fy=s), [cv2.IMWRITE_JPEG_QUALITY, 80])
            imgs.append(base64.b64encode(buf.tobytes()).decode("ascii"))
        text, route = router.complete_vision(FUNC, SYS, prompt, imgs, max_tokens=1800)
    else:
        text, route = router.complete(FUNC, SYS, prompt, max_tokens=1800, cancel=job.cancel)
    return router.parse_json(text), route


def _search(query: str) -> list[dict]:
    cfg = routing.load()
    mode = cfg["search"]["mode"]
    if mode == "harness":
        text = harness.ask(cfg["search"]["harness"], "", "Search the web and list the 5 most relevant results as JSON "
                           f'[{{"title":..., "url":..., "snippet":...}}] for: {query}')
        return router.parse_json(text)[:5]
    if mode == "firecrawl":
        return srch.firecrawl_search(query, 5)
    try:
        return srch.duckduckgo(query, 5)
    except Exception:  # noqa: BLE001 - i motori di ddgs a volte vanno in timeout: un secondo tentativo
        return srch.duckduckgo(query, 5)


def _clean(d: dict) -> dict:
    hyps = []
    for h in (d.get("hypotheses") or [])[:8]:
        try:
            lat, lon = float(h.get("lat")), float(h.get("lon"))
        except (TypeError, ValueError):
            lat = lon = None
        if lat is not None and not (-90 <= lat <= 90 and -180 <= lon <= 180):
            lat = lon = None
        hyps.append({"place": str(h.get("place", ""))[:120], "lat": lat, "lon": lon,
                     "radius_km": h.get("radius_km"), "confidence": max(0.0, min(1.0, float(h.get("confidence") or 0))),
                     "supports": [str(x)[:200] for x in h.get("supports") or []][:6],
                     "against": [str(x)[:200] for x in h.get("against") or []][:6]})
    return {"hypotheses": sorted(hyps, key=lambda h: -h["confidence"]),
            **{k: [str(x)[:250] for x in d.get(k) or []][:8] for k in ("searches", "checks", "questions")}}


def investigate(clues: str, frames: list, web: bool, job) -> dict:
    """Un primo giro di ipotesi, le ricerche che il modello chiede, un secondo giro con i risultati."""
    job.update(0.92, "asking the model for hypotheses")
    first, route = _ask(clues, frames, job)
    out = _clean(first)
    out["route"], out["results"] = route, []
    if not web or not out["searches"]:
        return out
    for k, q in enumerate(out["searches"][:5]):
        if job.cancel.is_set():
            return out
        job.update(0.93 + 0.01 * k, f"searching: {q[:70]}")
        try:
            out["results"] += [{"query": q, "title": r.get("title", ""), "url": r.get("url", ""),
                                "snippet": str(r.get("snippet", ""))[:300]} for r in _search(q)]
        except Exception as e:  # noqa: BLE001 - una ricerca che fallisce non ferma le altre
            out.setdefault("errors", []).append(f"search “{q}”: {e}")
    if out["results"]:
        job.update(0.98, "updating the hypotheses with the search results")
        found = "\n".join(f"- [{r['query']}] {r['title']} ({r['url']}): {r['snippet']}" for r in out["results"])
        second, _ = _ask(f"{clues}\n\nYour first hypotheses: {out['hypotheses']}\n\nWeb results:\n{found[:9000]}", frames, job)
        new = _clean(second)
        if new["hypotheses"]:
            out.update(new)
    return out
