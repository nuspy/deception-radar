"""Fusione di livello 1: punteggio trasparente a pesi, sulla linea di base della persona.

Per ogni segnale: scostamento dalla linea di base (z robusto: mediana e MAD dei valori della
persona, mescolati con valori a priori finché sono pochi) nella direzione sospetta. Lo
scostamento oltre `z_start` diventa evidenza 0..1. Dentro una riga (Voice, Gaze…) conta il
segnale più forte più una parte degli altri; le righe si sommano con il loro peso e una curva
logistica dà l'indice mostrato come «deception probability».

Il profilo dei segnali che hanno pesato distingue la menzogna controllata (LIE) dall'invenzione
sul momento (FABRICATED).
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from ..config import asset, settings

ABSOLUTE = {"llm_language", "contradiction", "implausibility"}
# conteggi di eventi (per frase o per finestra)
COUNTS = {"micro_count", "tail_blinks", "head_incongruent"}
# valori che arrivano dagli LLM dopo il verdetto (tutti fuori indice)
LLM_FEATURES = ("llm_language", "contradiction", "implausibility")


class _Fmt(dict):
    def __missing__(self, key):
        raise KeyError(key)


@dataclass
class Baseline:
    """I valori «normali» della persona: i segnali delle frasi nel periodo di base."""
    values: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    frozen: bool = False

    def add(self, feat: dict, context: str | None = None) -> None:
        """Ogni valore va nella base generale e in quella del suo contesto («contesto|segnale»)."""
        if self.frozen:
            return
        for k, v in feat.items():
            if v is not None and np.isfinite(v):
                self.values[k].append(float(v))
                if context:
                    self.values[f"{context}|{k}"].append(float(v))

    def stats(self, feature: str, prior: list[float], k: float, min_n: int,
              context: str | None = None) -> tuple[float, float, int]:
        """Centro e dispersione abituali. Con abbastanza frasi dello stesso contesto si usa la base
        di quel contesto (chi legge si confronta con quando legge), con la base generale come a priori."""
        g = self._stats(self.values.get(feature) or [], prior, k, min_n)
        if context:
            vals = self.values.get(f"{context}|{feature}") or []
            if len(vals) >= min_n:
                c, s, _ = self._stats(vals, [g[0], g[1]], k, min_n)
                # la dispersione minima resta quella del segnale (non si riduce una seconda volta)
                return c, max(s, prior[1] * 0.35), len(vals)
        return g

    @staticmethod
    def _stats(vals: list[float], prior: list[float], k: float, min_n: int) -> tuple[float, float, int]:
        n = len(vals)
        pm, ps = prior
        if n == 0:
            return pm, ps, 0
        arr = np.array(vals)
        med = float(np.median(arr))
        mad = float(np.median(np.abs(arr - med))) * 1.4826
        w = n if n >= min_n else n * 0.5
        center = (w * med + k * pm) / (w + k)
        scale = (w * max(mad, ps * 0.35) + k * ps) / (w + k)
        return center, max(scale, ps * 0.35, 1e-6), n

    def to_json(self) -> dict:
        return {"values": dict(self.values), "frozen": self.frozen}

    @classmethod
    def from_json(cls, d: dict) -> "Baseline":
        b = cls()
        for k, v in (d.get("values") or {}).items():
            b.values[k] = list(v)
        b.frozen = bool(d.get("frozen"))
        return b


class Scorer:
    def __init__(self, cfg: dict | None = None, thresholds: tuple[float, float] | None = None) -> None:
        self.cfg = cfg or asset("signals.json")
        self.cal = self.cfg["calibration"]
        self.rows = self.cfg["rows"]
        self.row_w = {r["id"]: r["weight"] for r in self.rows}
        self.in_index = {r["id"]: r.get("in_index", True) for r in self.rows}
        self.signals = self.cfg["signals"]
        # (attenzione, menzogna); None = quelle delle impostazioni
        self.thresholds = thresholds
        # pesi personali di un profilo: moltiplicatore dell'evidenza per segnale (radar/profiles.py)
        self.signal_mult: dict[str, float] = {}

    def probability(self, s: float) -> float:
        return 1.0 / (1.0 + math.exp(-(self.cal["a"] * s - self.cal["b"])))

    def context(self, cid: str | None) -> dict:
        """Parametri del contesto della frase (letto, comizio, risposta…): pesi per riga e affidabilità."""
        ctxs = self.cfg.get("contexts") or {}
        c = ctxs.get(cid or "") or {}
        return {"id": cid if c else None, "label": c.get("label", ""), "gain": float(c.get("gain", 1.0)),
                "row_mult": dict(c.get("row_mult") or {})}

    def center(self, base: Baseline, cid: str | None) -> float | None:
        """Punteggio tipico delle frasi della persona nel contesto (o in generale): il centro attorno
        a cui si allarga la scala appiattita dalla recitazione."""
        for key in ((f"{cid}|_S",) if cid else ()) + ("_S",):
            vals = base.values.get(key) or []
            if len(vals) >= self.cal["min_baseline"]:
                return float(np.median(vals))
        return None

    def score(self, feat: dict, det: dict, base: Baseline, prev: dict | None = None,
              llm: dict | None = None, context: str | None = None) -> dict:
        cal = self.cal
        ctx = self.context(context)
        row_w = {r: w * ctx["row_mult"].get(r, 1.0) for r, w in self.row_w.items()}
        contribs = []
        for sig in self.signals:
            v = feat.get(sig["feature"])
            if v is None or not np.isfinite(v):
                continue
            if sig["feature"] in ABSOLUTE:
                center, scale, n = sig["prior"][0], 1.0, 0
                e = float(np.clip((v - 0.3) / 0.6, 0, 1)) if sig["feature"] == "llm_language" \
                    else float(np.clip(v, 0, 1))
                z = v
            else:
                center, scale, n = base.stats(sig["feature"], sig["prior"], cal["prior_weight"], cal["min_baseline"],
                                              ctx["id"])
                if sig["feature"] in COUNTS:
                    # un conteggio varia per natura di circa la radice della sua frequenza: con una base
                    # quasi sempre a zero, un solo evento non deve sembrare enorme
                    scale = max(scale, math.sqrt(max(center, sig["prior"][0], 0.1)))
                z = (v - center) / scale
                dz = z if sig["dir"] == "up" else -z
                e = float(np.clip((dz - cal["z_start"]) / cal["z_span"], 0, 1))
            m = self.signal_mult.get(sig["id"])
            if m is not None:
                e = float(np.clip(e * m, 0, 1))
            profile = sig["profile"]
            if profile == "$llm":
                profile = (llm or {}).get("profile") or "neutral"
            zones = list(sig["zones"])
            if "$micro" in zones:
                zones = det.get("micro_zones") or []
            contribs.append({"id": sig["id"], "row": sig["row"], "feature": sig["feature"],
                             "value": round(float(v), 4), "base": round(float(center), 4),
                             "z": round(float(z), 2), "e": round(e, 3), "n_base": n,
                             "profile": profile, "zones": zones, "text": self._text(sig, v, center, det)})

        by_row = defaultdict(list)
        for c in contribs:
            by_row[c["row"]].append(c)
            # le righe fuori indice (parole) restano come note: peso zero
            c["info"] = not self.in_index.get(c["row"], True)
        row_e = {}
        for rid, cs in by_row.items():
            es = sorted((c["e"] for c in cs), reverse=True)
            row_e[rid] = min(1.0, es[0] + cal["rest_share"] * sum(es[1:])) if es else 0.0
        # l'indice viene solo da voce ed espressioni (regola dell'utente, 17/12/2026)
        S = sum(row_w[r] * e for r, e in row_e.items() if self.in_index.get(r, True))
        # la recitazione (testo letto, discorso preparato) appiattisce la scala al centro da entrambi i
        # lati: soffoca le fughe e copre anche le emozioni sincere. La scala si allarga attorno al
        # punteggio tipico della persona in quel contesto: sopra sale, sotto scende (regola dell'utente)
        S_raw = S
        mid = self.center(base, ctx["id"]) if ctx["gain"] != 1.0 else None
        if mid is not None:
            S = max(0.0, mid + ctx["gain"] * (S - mid))
        elif ctx["gain"] != 1.0:
            S = S * ctx["gain"]
        p = self.probability(S)

        # profilo: quanto pesa il controllo e quanto l'improvvisazione (solo segnali dell'indice)
        prof = {"control": 0.0, "improv": 0.0, "neutral": 0.0}
        for c in contribs:
            if not c["info"]:
                prof[c["profile"] if c["profile"] in prof else "neutral"] += row_w[c["row"]] * c["e"]
        for c in contribs:
            c["w"] = 0.0 if c["info"] else round(row_w[c["row"]] * c["e"], 3)

        attn, lie = self.thresholds or (settings().attention_threshold, settings().lie_threshold)
        total = sum(prof.values()) or 1e-9
        if p >= lie:
            label = "FABRICATED" if prof["improv"] > 1.2 * prof["control"] and prof["improv"] >= 0.35 * total \
                else "LIE"
        elif p >= attn:
            label = "UNCERTAIN"
        else:
            label = "GENUINE"

        top = sorted((c for c in contribs if c["e"] > 0 and not c["info"]), key=lambda c: -c["w"])
        zones = sorted({z for c in top if c["e"] >= 0.25 for z in c["zones"]})
        rows = self.rows_display(by_row, row_e, feat, det, prev)
        return {
            "p": round(p, 4), "S": round(S, 3), "label": label,
            "profile": {k: round(v, 3) for k, v in prof.items()},
            "contribs": contribs, "row_e": {k: round(v, 3) for k, v in row_e.items()},
            "rows": rows, "zones": zones,
            "explanation": self.explain(label, top),
            "context": {**{k: ctx[k] for k in ("id", "label", "gain")}, "center": None if mid is None else round(mid, 3)},
            "S_raw": round(S_raw, 3),
        }

    # --- testi -------------------------------------------------------------

    @staticmethod
    def _text(sig: dict, v: float, base: float, det: dict) -> str:
        vals = _Fmt(det)
        vals.update({
            "value": v, "base": base, "delta": v - base,
            "pct": (v / base - 1) * 100 if abs(base) > 1e-6 else 0.0,
            "pct_abs": v * 100, "base_pct": base * 100,
            "ratio": v / base if abs(base) > 1e-6 else 1.0,
            "dur": det.get("dur", 0.0),
            "expected": base / 60.0 * det.get("dur", 0.0),
        })
        if "pct" in det:
            vals["pct"] = det["pct"]
        try:
            return sig["text"].format_map(vals)
        except (KeyError, ValueError, TypeError):
            return sig["id"].replace("_", " ")

    def explain(self, label: str, top: list[dict]) -> str:
        if not top:
            return "No signal departs from this person's baseline."
        head = {"LIE": "Possible lie", "FABRICATED": "Possibly invented on the spot",
                "UNCERTAIN": "Some attention points", "GENUINE": "Mostly consistent with baseline"}[label]
        parts = [c["text"] for c in top[:3]]
        return f"{head}: " + "; ".join(parts) + "."

    def rows_display(self, by_row: dict, row_e: dict, feat: dict, det: dict, prev: dict | None) -> list[dict]:
        out = []
        prev_rows = {r["id"]: r for r in (prev or {}).get("rows", [])}
        for r in self.rows:
            rid = r["id"]
            cs = sorted(by_row.get(rid, []), key=lambda c: -c["e"])
            e = row_e.get(rid)
            info = not self.in_index.get(rid, True)
            if not cs:
                out.append({"id": rid, "label": r["label"], "value": "n/a", "level": "na", "info": info})
                continue
            lvl = "lie" if e >= 0.5 else "warn" if e >= 0.2 else "ok"
            value = self._row_value(rid, cs, lvl, feat, det, prev_rows.get(rid))
            # le parole si mostrano come nota neutra: non colorano e non contano
            out.append({"id": rid, "label": r["label"], "value": value, "level": "note" if info else lvl,
                        "e": round(e, 3), "info": info})
        return out

    @staticmethod
    def _row_value(rid: str, cs: list[dict], lvl: str, feat: dict, det: dict, prev: dict | None) -> str:
        top = cs[0]
        if rid == "voice":
            if lvl == "lie":
                return "STILL LIE" if prev and prev.get("level") == "lie" else "LIE"
            pct = det.get("pct")
            return f"{pct:+.0f}% pitch" if pct is not None and abs(pct) >= 4 else "steady"
        if rid == "gaze":
            if top["id"] == "avert" and top["e"] > 0:
                return f"averted {det.get('avert_s', 0):.1f} s"
            if top["id"] == "stare" and top["e"] > 0:
                return "fixed stare"
            return "steady"
        if rid == "blink":
            n = det.get("blinks", 0)
            if top["id"] == "blink_rebound" and top["e"] > 0:
                return f"rebound ({det.get('tail_blinks_n', 0)})"
            return f"{n} blink" + ("" if n == 1 else "s")
        if rid == "micro":
            lst = det.get("micro_list") or "none"
            return "none found" if lst == "none" else lst.split(",")[0]
        if rid == "rhythm":
            if top["e"] <= 0:
                return "normal"
            if top["id"] == "latency_long":
                return f"answered after {feat.get('latency', 0):.1f} s"
            if top["id"] == "fillers":
                return f"{det.get('fillers_n', 0)} hesitations"
            if top["id"] == "pauses":
                return f"{feat.get('pause_ratio', 0) * 100:.0f}% pauses"
            return "slowed" if top["id"] == "rate_slow" else "rushed"
        if rid == "face":
            if top["e"] <= 0:
                return "genuine"
            return {"lip_press": "lips pressed", "brow_furrow": "brows lowered", "brow_raise": "brows raised",
                    "asym": "asymmetric", "fake_smile": "masking smile", "nose_wrinkle": "nose wrinkle"}.get(top["id"], top["id"])
        if rid == "head":
            if top["id"] == "head_incongruent" and top["e"] > 0:
                return "incongruent"
            return "rigid" if top["id"] == "head_rigid" and top["e"] > 0 else "natural"
        if rid == "hands":
            return "hand to face" if top["e"] > 0 else "—"
        if rid == "pulse":
            return f"{feat['hr']:.0f} bpm" if "hr" in feat else "n/a"
        if rid == "language":
            if top["e"] <= 0:
                return "clear"
            return {"hedges": "hedging", "boosters": "over-assuring", "distancing": "distancing",
                    "vague": "vague", "self_correct": "self-correcting", "llm_language": "evasive"}.get(top["id"], "flagged")
        if rid == "consistency":
            return "contradiction" if top["e"] >= 0.5 else "consistent"
        if rid == "content":
            return f"{(1 - top['value']) * 100:.0f}/100"
        return "—"
