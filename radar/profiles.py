"""Profili delle persone: la linea di base e, quando le etichette bastano, i pesi personali.

Livello 1 — linea di base da più video. Ogni sessione collegata a un profilo porta i valori dei
segnali delle frasi della persona che nessuno ha giudicato false: la sessione nuova parte con
la base già fatta invece che dai primi 60 secondi.

Livello 2 — pesi personali, solo con etichette affidabili:
- prima la percezione di chi rivede (cursori 0-100): menzogna/inventata ≥ 60 = frase falsa,
  veritiera ≥ 60 = vera;
- poi il riscontro in rete, solo quando è netto: contradicted / appears invented = falsa,
  confirmed (con fonti indipendenti) = vera.
Per ogni segnale si confronta l'evidenza media sulle frasi false e su quelle vere; il peso si
sposta da 1 in proporzione, ristretto verso 1 quando gli esempi sono pochi. I pesi si usano solo
se ci sono abbastanza esempi (MIN_FALSE, MIN_TRUE) e se, lasciando fuori una sessione alla volta,
separano le frasi false dalle vere meglio dei pesi generali (AUC). I numeri si vedono nella pagina
del profilo.
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from pathlib import Path

import numpy as np

from .config import DATA_DIR
from .session import Session

MIN_FALSE = 10
MIN_TRUE = 30
SHRINK = 20.0
FACE_MATCH = 0.45
VOICE_MATCH = 0.80
_lock = threading.Lock()


def _dir() -> Path:
    d = DATA_DIR / "_profiles"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _path(pid: str) -> Path:
    return _dir() / f"{re.sub(r'[^A-Za-z0-9_-]', '', pid)}.json"


def load(pid: str) -> dict | None:
    p = _path(pid)
    if not p.is_file():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def save(p: dict) -> dict:
    with _lock:
        p["updated"] = time.time()
        _path(p["id"]).write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
    return p


def list_profiles() -> list[dict]:
    out = []
    for f in sorted(_dir().glob("*.json")):
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        out.append(summary(p))
    return sorted(out, key=lambda x: x["name"].lower())


def summary(p: dict) -> dict:
    lab = p.get("labels_count") or {}
    return {"id": p["id"], "name": p["name"], "sessions": len(p.get("sessions", [])),
            "baseline_claims": p.get("baseline_claims", 0), "false": lab.get("false", 0), "true": lab.get("true", 0),
            "weights_active": bool((p.get("weights") or {}).get("active")), "metrics": (p.get("weights") or {}).get("metrics"),
            "updated": p.get("updated"), "has_face": p.get("face") is not None, "has_voice": p.get("voice") is not None}


def create(name: str, session: str | None = None) -> dict:
    p = {"id": uuid.uuid4().hex[:10], "name": name.strip()[:80] or "Person", "created": time.time(),
         "sessions": [], "face": None, "voice": None, "baseline": {}, "weights": {}}
    save(p)
    if session:
        link(p["id"], session)
    return load(p["id"])


def delete(pid: str) -> None:
    _path(pid).unlink(missing_ok=True)
    for f in DATA_DIR.glob("*/session.json"):
        s = Session(f.parent.name)
        if s.meta.get("profile") == pid:
            s.set(profile=None)


def link(pid: str, sid: str) -> dict:
    p = load(pid)
    if p is None:
        raise KeyError(pid)
    s = Session(sid)
    if not s.exists():
        raise KeyError(sid)
    if sid not in p["sessions"]:
        p["sessions"].append(sid)
    s.set(profile=pid)
    save(p)
    return recompute(pid)


def unlink(pid: str, sid: str) -> dict:
    p = load(pid)
    if p is None:
        raise KeyError(pid)
    p["sessions"] = [x for x in p["sessions"] if x != sid]
    s = Session(sid)
    if s.exists() and s.meta.get("profile") == pid:
        s.set(profile=None)
    save(p)
    return recompute(pid)


# --- etichette ------------------------------------------------------------------

def label_of(c: dict) -> tuple[str | None, str]:
    """("false" | "true" | None, da dove viene l'etichetta)."""
    h = c.get("human") or {}
    lie = max(h.get("lie") or 0, h.get("invented") or 0)
    tru = h.get("truthful") or 0
    if lie >= 60 and lie > tru:
        return "false", "human"
    if tru >= 60 and tru > lie:
        return "true", "human"
    j = c.get("judgement")
    if j == "dismiss":
        return "true", "human"
    x = c.get("external_check") or {}
    out = x.get("outcome")
    if out in ("contradicted", "appears invented"):
        return "false", "sources"
    if out == "confirmed" and any((s.get("alignment") or "") == "independent" for s in x.get("sources") or []):
        return "true", "sources"
    return None, ""


def _subject_claims(s: Session) -> list[dict]:
    ev = s.read_json("evidence.json", {}) or {}
    return [c for c in ev.get("claims", []) if c.get("role") == "subject" and c.get("features")]


# --- linea di base e pesi -----------------------------------------------------------

def recompute(pid: str) -> dict:
    p = load(pid)
    if p is None:
        raise KeyError(pid)
    base: dict[str, list[float]] = {}
    faces, voices = [], []
    examples = []   # (sessione, etichetta, contributi)
    n_base = 0
    counts = {"false": 0, "true": 0, "human": 0, "sources": 0}
    for sid in p["sessions"]:
        s = Session(sid)
        if not s.exists():
            continue
        ev = s.read_json("evidence.json", {}) or {}
        ident = ev.get("identity") or {}
        if ident.get("face"):
            faces.append(np.array(ident["face"], np.float32))
        if ident.get("voice"):
            voices.append(np.array(ident["voice"], np.float32))
        for c in [c for c in ev.get("claims", []) if c.get("role") == "subject" and c.get("features")]:
            lab, src = label_of(c)
            if lab != "false":
                for k, v in c["features"].items():
                    if k in ("llm_language", "contradiction"):
                        continue
                    base.setdefault(k, []).append(float(v))
                n_base += 1
            if lab:
                counts[lab] += 1
                counts[src] += 1
                examples.append((sid, lab, {x["id"]: x["e"] for x in c.get("contribs") or []},
                                 (c.get("verdict") or {}).get("p", 0.0)))
    # tetto per non far pesare troppo un solo segnale lungo: al più 400 valori per segnale
    p["baseline"] = {k: v[-400:] for k, v in base.items()}
    p["baseline_claims"] = n_base
    p["labels_count"] = counts
    if faces:
        f = np.mean(faces, axis=0)
        p["face"] = (f / (np.linalg.norm(f) + 1e-9)).round(5).tolist()
    if voices:
        v = np.mean(voices, axis=0)
        p["voice"] = (v / (np.linalg.norm(v) + 1e-9)).round(5).tolist()
    p["weights"] = _weights(examples, counts)
    return save(p)


def _mult(examples: list) -> dict[str, float]:
    fal = [e for _, lab, e, _ in examples if lab == "false"]
    tru = [e for _, lab, e, _ in examples if lab == "true"]
    ids = sorted({k for _, _, e, _ in examples for k in e})
    out = {}
    n = min(len(fal), len(tru))
    shrink = n / (n + SHRINK)
    for k in ids:
        mf = np.mean([e.get(k, 0.0) for e in fal]) if fal else 0.0
        mt = np.mean([e.get(k, 0.0) for e in tru]) if tru else 0.0
        out[k] = round(float(np.clip(1.0 + shrink * 2.0 * (mf - mt), 0.5, 2.0)), 3)
    return out


def _auc(pos: list[float], neg: list[float]) -> float | None:
    if not pos or not neg:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return round(wins / (len(pos) * len(neg)), 3)


def _weights(examples: list, counts: dict) -> dict:
    enough = counts["false"] >= MIN_FALSE and counts["true"] >= MIN_TRUE
    mult = _mult(examples) if examples else {}
    res = {"active": False, "mult": mult, "enough": enough,
           "needed": {"false": MIN_FALSE, "true": MIN_TRUE}, "metrics": None}
    sessions = sorted({sid for sid, *_ in examples})
    if not enough or len(sessions) < 2:
        return res
    # validazione lasciando fuori una sessione alla volta: punteggio = somma pesata delle evidenze
    gen_pos, gen_neg, per_pos, per_neg = [], [], [], []
    for out_sid in sessions:
        train = [x for x in examples if x[0] != out_sid]
        test = [x for x in examples if x[0] == out_sid]
        m = _mult(train)
        for _, lab, e, p_general in test:
            s_per = sum(v * m.get(k, 1.0) for k, v in e.items())
            s_gen = sum(e.values())
            (gen_pos if lab == "false" else gen_neg).append(s_gen)
            (per_pos if lab == "false" else per_neg).append(s_per)
    a_gen, a_per = _auc(gen_pos, gen_neg), _auc(per_pos, per_neg)
    res["metrics"] = {"auc_general": a_gen, "auc_personal": a_per, "sessions": len(sessions)}
    res["active"] = a_gen is not None and a_per is not None and a_per > a_gen + 0.02
    return res


def seed_baseline(p: dict, baseline, exclude_session: str | None = None) -> None:
    """Mette nella linea di base della sessione i valori del profilo (escluse le frasi della sessione stessa)."""
    if exclude_session and exclude_session in p.get("sessions", []) and len(p["sessions"]) > 1:
        # la sessione in rianalisi non deve contare due volte: si rifà la base senza di lei
        vals: dict[str, list[float]] = {}
        for sid in p["sessions"]:
            if sid == exclude_session:
                continue
            for c in _subject_claims(Session(sid)):
                if label_of(c)[0] == "false":
                    continue
                for k, v in c["features"].items():
                    vals.setdefault(k, []).append(float(v))
        src = vals
    elif exclude_session and exclude_session in p.get("sessions", []):
        src = {}
    else:
        src = p.get("baseline") or {}
    for k, v in src.items():
        baseline.values[k].extend(v[-400:])


def match(identity: dict) -> dict | None:
    """Il profilo più somigliante al soggetto (volto, poi voce), se supera la soglia."""
    best, best_s = None, 0.0
    f = np.array(identity.get("face") or [], np.float32)
    v = np.array(identity.get("voice") or [], np.float32)
    for prof in [load(x["id"]) for x in list_profiles()]:
        if prof is None:
            continue
        score, ok = 0.0, False
        if f.size and prof.get("face"):
            sf = float(np.dot(f, np.array(prof["face"], np.float32)))
            ok = ok or sf >= FACE_MATCH
            score = max(score, sf)
        if v.size and prof.get("voice"):
            sv = float(np.dot(v, np.array(prof["voice"], np.float32)))
            ok = ok or sv >= VOICE_MATCH
            score = max(score, sv)
        if ok and score > best_s:
            best, best_s = prof, score
    return {"id": best["id"], "name": best["name"], "score": round(best_s, 3)} if best else None
