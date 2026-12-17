"""Harness esterni: agenti fuori dall'app a cui si affida una richiesta.

- A2A (Agent2Agent 1.0, HTTP+JSON): si manda il compito con `message:send` (parte di testo e
  parte di dati con la capacità da usare), si rilegge `tasks/{id}` fino a uno stato finale, la
  risposta sta negli `artifacts`. Un `contextId` per sessione del radar, così l'agente tiene il
  filo tra un'affermazione e l'altra. Annullabile.
- API in stile OpenAI (`/chat/completions`, oppure `/responses` o `/messages`): un'intestazione
  di sessione tiene separata la conversazione del radar da quelle degli altri programmi.

La chiave è facoltativa: se c'è, viaggia come `Authorization: Bearer`.
"""
from __future__ import annotations

import threading
import time
import uuid

import requests

from . import routing

FINAL = {"TASK_STATE_COMPLETED", "TASK_STATE_FAILED", "TASK_STATE_CANCELED", "TASK_STATE_REJECTED",
         "TASK_STATE_INPUT_REQUIRED", "TASK_STATE_AUTH_REQUIRED", "completed", "failed", "canceled",
         "rejected", "input-required"}
_sem: dict[str, threading.Semaphore] = {}
_sem_lock = threading.Lock()


class HarnessError(RuntimeError):
    pass


def _headers(h: dict) -> dict:
    key = routing.secret(f"harness:{h['id']}")
    hd = {"Content-Type": "application/json", "User-Agent": "deception-radar/1.0"}
    if key:
        hd["Authorization"] = f"Bearer {key}"
    return hd


def _slot(h: dict) -> threading.Semaphore:
    with _sem_lock:
        s = _sem.get(h["id"])
        if s is None:
            s = _sem[h["id"]] = threading.Semaphore(max(1, int(h.get("concurrency") or 1)))
        return s


def context_id(context: str | None) -> str:
    """Un contextId valido per A2A: 1-64 lettere, cifre, punti, trattini, trattini bassi."""
    import hashlib
    import re as _re
    c = context or "deception-radar"
    if len(c) <= 64 and _re.fullmatch(r"[A-Za-z0-9._-]+", c):
        return c
    return "dr-" + hashlib.sha1(c.encode("utf-8")).hexdigest()[:24]


def _a2a_base(h: dict) -> str:
    url = h["url"].rstrip("/")
    return url if url.endswith("/a2a") else url + "/a2a"


def card(h: dict, timeout: float = 5.0) -> dict:
    base = h["url"].rstrip("/")
    if base.endswith("/a2a"):
        base = base[:-4]
    r = requests.get(base + "/.well-known/agent-card.json", timeout=timeout)
    r.raise_for_status()
    return r.json()


def _task_text(task: dict) -> str:
    out = []
    for a in task.get("artifacts") or []:
        for p in a.get("parts") or []:
            if p.get("text"):
                out.append(p["text"])
    if not out:
        msg = (task.get("status") or {}).get("message") or {}
        for p in msg.get("parts") or []:
            if p.get("text"):
                out.append(p["text"])
    return "\n".join(out).strip()


def a2a(h: dict, text: str, data: dict | None = None, context: str | None = None,
        cancel: threading.Event | None = None, on_state=None) -> dict:
    base = _a2a_base(h)
    parts = [{"text": text}]
    payload = dict(data or {})
    if h.get("skill") and "skill" not in payload:
        payload["skill"] = h["skill"]
    if payload:
        parts.append({"data": payload})
    body = {"message": {"role": "ROLE_USER", "messageId": uuid.uuid4().hex,
                        "contextId": context_id(context), "parts": parts},
            "configuration": {"blocking": False}}
    timeout = float(h.get("timeout") or 600)
    poll = float(h.get("poll") or 10)
    with _slot(h):
        r = requests.post(base + "/message:send", json=body, headers=_headers(h), timeout=30)
        if r.status_code >= 400:
            raise HarnessError(f"A2A {r.status_code}: {r.text[:300]}")
        res = r.json()
        task = res.get("task") or res
        if "message" in res and "task" not in res:
            return {"text": " ".join(p.get("text", "") for p in res["message"].get("parts", [])),
                    "state": "TASK_STATE_COMPLETED", "task_id": None}
        tid = task.get("id")
        deadline = time.monotonic() + timeout
        while (task.get("status") or {}).get("state") not in FINAL:
            if cancel is not None and cancel.wait(poll):
                requests.post(f"{base}/tasks/{tid}:cancel", headers=_headers(h), timeout=10)
                raise HarnessError("annullato")
            if cancel is None:
                time.sleep(poll)
            if time.monotonic() > deadline:
                requests.post(f"{base}/tasks/{tid}:cancel", headers=_headers(h), timeout=10)
                raise HarnessError(f"nessuna risposta entro {timeout:.0f} s")
            rr = requests.get(f"{base}/tasks/{tid}", headers=_headers(h), timeout=30)
            if rr.status_code == 404:
                raise HarnessError("il compito non esiste più (l'harness si è riavviato?)")
            rr.raise_for_status()
            task = rr.json().get("task") or rr.json()
            if on_state:
                on_state((task.get("status") or {}).get("state"))
    state = (task.get("status") or {}).get("state")
    if state != "TASK_STATE_COMPLETED" and state != "completed":
        raise HarnessError(f"compito finito in {state}: {_task_text(task)[:300]}")
    return {"text": _task_text(task), "state": state, "task_id": tid}


def openai_chat(h: dict, messages: list[dict], context: str | None = None,
                max_tokens: int | None = None) -> str:
    url = h["url"].rstrip("/")
    hd = _headers(h)
    sess = context_id(context)
    if h.get("session_header"):
        hd[h["session_header"]] = sess
    api = h.get("api") or "chat"
    timeout = float(h.get("timeout") or 600)
    with _slot(h):
        if api == "responses":
            body = {"model": h.get("model") or None, "input": messages, "user": sess}
            r = requests.post(url + "/responses", json=body, headers=hd, timeout=timeout)
            r.raise_for_status()
            d = r.json()
            if d.get("output_text"):
                return d["output_text"]
            out = []
            for item in d.get("output") or []:
                for c in item.get("content") or []:
                    if c.get("text"):
                        out.append(c["text"])
            return "\n".join(out)
        if api == "messages":
            system = "\n".join(m["content"] for m in messages if m["role"] == "system")
            body = {"model": h.get("model") or None, "max_tokens": max_tokens or 2000,
                    "messages": [m for m in messages if m["role"] != "system"],
                    "metadata": {"user_id": sess}}
            if system:
                body["system"] = system
            hd["anthropic-version"] = "2023-06-01"
            r = requests.post(url + "/messages", json=body, headers=hd, timeout=timeout)
            r.raise_for_status()
            return "".join(c.get("text", "") for c in r.json().get("content", []))
        body = {"messages": messages, "stream": False, "user": sess}
        if h.get("model"):
            body["model"] = h["model"]
        if max_tokens:
            body["max_tokens"] = max_tokens
        r = requests.post(url + "/chat/completions", json=body, headers=hd, timeout=timeout)
        if r.status_code >= 400:
            raise HarnessError(f"{r.status_code}: {r.text[:300]}")
        return r.json()["choices"][0]["message"]["content"] or ""


def ask(hid: str, system: str, prompt: str, context: str | None = None, data: dict | None = None,
        cancel: threading.Event | None = None, max_tokens: int | None = None) -> str:
    h = routing.harness(hid)
    if h is None:
        raise HarnessError(f"harness «{hid}» non configurato")
    if h.get("protocol") == "a2a":
        text = (system + "\n\n" + prompt) if system else prompt
        return a2a(h, text, data=data, context=context, cancel=cancel)["text"]
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    return openai_chat(h, msgs, context=context, max_tokens=max_tokens)


def test(hid: str) -> dict:
    h = routing.harness(hid)
    if h is None:
        return {"ok": False, "error": "not configured"}
    t0 = time.monotonic()
    try:
        if h.get("protocol") == "a2a":
            c = card(h)
            return {"ok": True, "name": c.get("name"), "skills": [s.get("id") for s in c.get("skills", [])],
                    "ms": round((time.monotonic() - t0) * 1000)}
        r = requests.get(h["url"].rstrip("/") + "/models", headers=_headers(h), timeout=10)
        r.raise_for_status()
        return {"ok": True, "models": [m.get("id") for m in r.json().get("data", [])][:10],
                "ms": round((time.monotonic() - t0) * 1000)}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)[:300]}
