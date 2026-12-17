"""Una richiesta a un LLM per una funzione del radar, per la strada scelta nella tabella.

- strada diretta: il fornitore che llmswitch assegna a quella funzione (consumer), senza mai
  caricare un modello locale di iniziativa propria (`carica=False`);
- strada tramite agente: l'harness scelto (A2A o API in stile OpenAI).

Dialetti diretti: OpenAI-compatibile (la maggior parte, LM Studio, vLLM, Gemini compatibile…),
Anthropic (`/messages`), CLI ad abbonamento (`llmswitch.genera`). Jev (System One) non
conversa: si usa solo con `typed()`.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading

import requests

from . import harness, routing

log = logging.getLogger("radar.llm")


class NotConfigured(RuntimeError):
    pass


_registry = None
_reg_lock = threading.Lock()


def registry():
    global _registry
    with _reg_lock:
        if _registry is None:
            from llmswitch import Registry
            _registry = Registry(app_name="deception-radar", consumers=tuple(routing.FUNCTIONS))
        return _registry


def describe(func: str) -> dict:
    """Che strada prende una funzione, per la GUI e per il registro della sessione."""
    r = routing.route(func)
    if r.get("mode") == "harness":
        h = routing.harness(r.get("harness"))
        return {"mode": "harness", "harness": r.get("harness"), "label": h["name"] if h else "?",
                "configured": h is not None}
    prov = registry().provider_for(func)
    if not prov:
        return {"mode": "direct", "configured": False, "label": "not assigned"}
    from llmswitch import TYPES
    spec = TYPES.get(prov.get("type") or "", {})
    return {"mode": "direct", "configured": True, "provider": prov.get("id"), "type": prov.get("type"),
            "label": f"{prov.get('name')} · {prov.get('model') or 'default'}",
            "slow": spec.get("api") == "cli", "systemone": spec.get("api") == "systemone"}


def configured(func: str) -> bool:
    # RADAR_NO_LLM=1: nessuna chiamata a LLM o agenti (prove senza LLM, macchina con poca memoria)
    if os.environ.get("RADAR_NO_LLM"):
        return False
    return describe(func).get("configured", False)


def complete(func: str, system: str, prompt: str, *, max_tokens: int = 600, context: str | None = None,
             cancel: threading.Event | None = None) -> tuple[str, dict]:
    """Testo della risposta e la strada usata."""
    r = routing.route(func)
    if r.get("mode") == "harness":
        hid = r.get("harness")
        if not routing.harness(hid):
            raise NotConfigured(f"{func}: harness non configurato")
        return harness.ask(hid, system, prompt, context=context, cancel=cancel, max_tokens=max_tokens), \
            {"mode": "harness", "harness": hid}
    reg = registry()
    prov = reg.provider_for(func)
    if prov is None:
        raise NotConfigured(f"{func}: nessun fornitore assegnato")
    from llmswitch import TYPES, genera
    spec = TYPES.get(prov.get("type") or "", {})
    api = spec.get("api")
    route_info = {"mode": "direct", "provider": prov.get("id"), "type": prov.get("type"), "model": prov.get("model")}
    if api == "cli":
        text = genera(prov["type"], (system + "\n\n" + prompt) if system else prompt, model=prov.get("model") or "")
        return text, route_info
    if api == "systemone":
        raise NotConfigured(f"{func}: Jev risponde solo a domande tipizzate")
    ep = reg.endpoint_for(func, carica=False)
    if not ep:
        raise NotConfigured(f"{func}: nessun endpoint")
    base, key, model = ep
    route_info["model"] = model
    level = r.get("level") or "inherit"
    rs = reg.reasoning_for(func, level, max_tokens=max_tokens)
    headers = reg.headers_for(func) or ({"Authorization": f"Bearer {key}"} if key else {})
    if api == "anthropic":
        body = {"model": model, "max_tokens": rs["max_tokens"] or max_tokens, "system": system,
                "messages": [{"role": "user", "content": prompt}], **rs["params"]}
        hd = {"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        resp = requests.post(base.rstrip("/") + "/messages", json=body, headers=hd, timeout=300)
        if resp.status_code >= 400:
            raise RuntimeError(f"{resp.status_code}: {resp.text[:300]}")
        text = "".join(c.get("text", "") for c in resp.json().get("content", []) if c.get("type") == "text")
        return text, route_info
    body = {"model": model, "messages": ([{"role": "system", "content": system}] if system else [])
            + [{"role": "user", "content": prompt}], "max_tokens": rs["max_tokens"] or max_tokens,
            "temperature": 0.2, **rs["params"]}
    resp = requests.post(base.rstrip("/") + "/chat/completions", json=body,
                         headers={"Content-Type": "application/json", **headers}, timeout=300)
    if resp.status_code >= 400:
        raise RuntimeError(f"{resp.status_code}: {resp.text[:300]}")
    msg = resp.json()["choices"][0]["message"]
    text = msg.get("content") or ""
    return strip_thinking(text), route_info


def complete_vision(func: str, system: str, prompt: str, images_b64: list[str], *, max_tokens: int = 600,
                    context: str | None = None) -> tuple[str, dict]:
    """Come `complete`, con immagini JPEG (base64). Strade: fornitore diretto OpenAI-compatibile o
    Anthropic, oppure harness con API in stile OpenAI. Un harness A2A riceve solo il testo."""
    r = routing.route(func)
    imgs_oa = [{"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b}"}} for b in images_b64]
    if r.get("mode") == "harness":
        h = routing.harness(r.get("harness"))
        if h is None:
            raise NotConfigured(f"{func}: harness non configurato")
        if h.get("protocol") != "openai":
            return harness.ask(h["id"], system, prompt + "\n(Frames not available through this route.)",
                               context=context), {"mode": "harness", "harness": h["id"], "images": 0}
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": [{"type": "text", "text": prompt}, *imgs_oa]}]
        return harness.openai_chat(h, msgs, context=context, max_tokens=max_tokens), {"mode": "harness", "harness": h["id"]}
    reg = registry()
    prov = reg.provider_for(func)
    if prov is None:
        raise NotConfigured(f"{func}: nessun fornitore assegnato")
    from llmswitch import TYPES
    api = TYPES.get(prov.get("type") or "", {}).get("api")
    ep = reg.endpoint_for(func, carica=False)
    if not ep or api in ("cli", "systemone"):
        raise NotConfigured(f"{func}: serve un fornitore con API che accetti immagini")
    base, key, model = ep
    info = {"mode": "direct", "provider": prov.get("id"), "model": model}
    if api == "anthropic":
        content = [*({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b}} for b in images_b64),
                   {"type": "text", "text": prompt}]
        resp = requests.post(base.rstrip("/") + "/messages", timeout=300, headers={
            "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": model, "max_tokens": max_tokens, "system": system, "messages": [{"role": "user", "content": content}]})
        if resp.status_code >= 400:
            raise RuntimeError(f"{resp.status_code}: {resp.text[:300]}")
        return "".join(c.get("text", "") for c in resp.json().get("content", [])), info
    headers = reg.headers_for(func) or ({"Authorization": f"Bearer {key}"} if key else {})
    body = {"model": model, "max_tokens": max_tokens, "temperature": 0.2,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": [{"type": "text", "text": prompt}, *imgs_oa]}]}
    resp = requests.post(base.rstrip("/") + "/chat/completions", json=body, timeout=300,
                         headers={"Content-Type": "application/json", **headers})
    if resp.status_code >= 400:
        raise RuntimeError(f"{resp.status_code}: {resp.text[:300]}")
    return strip_thinking(resp.json()["choices"][0]["message"].get("content") or ""), info


def typed(func: str, state, questions: dict) -> dict:
    """Domande tipizzate (Jev): {id: risposta}."""
    from llmswitch import systemone
    reg = registry()
    if not systemone.is_systemone(reg, func):
        raise NotConfigured(f"{func}: serve un fornitore Jev")
    return systemone.judge(reg, func, state, questions)


def strip_thinking(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


def parse_json(text: str):
    """Il primo oggetto o elenco JSON dentro il testo (anche in un blocco ```json)."""
    text = strip_thinking(text)
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    for opener, closer in (("{", "}"), ("[", "]")):
        i = text.find(opener)
        while i >= 0:
            depth = 0
            for j in range(i, len(text)):
                if text[j] == opener:
                    depth += 1
                elif text[j] == closer:
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(text[i:j + 1])
                        except ValueError:
                            break
            i = text.find(opener, i + 1)
    raise ValueError("nessun JSON nella risposta")
