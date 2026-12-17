"""I compiti LLM sulle affermazioni: linguaggio, contraddizioni, spiegazioni, giudizi tipizzati.

Ogni compito parte solo se la sua funzione ha una strada configurata; se il fornitore non
risponde il radar va avanti con i conteggi senza LLM e la spiegazione a modello fisso.
"""
from __future__ import annotations

import logging

from . import router

log = logging.getLogger("radar.llm.tasks")

SYS_LANGUAGE = (
    "You analyse the wording of one spoken claim, transcribed by speech-to-text, for linguistic cues that "
    "research associates with deception: evasive or non-answers, distancing (avoiding 'I', referring to people "
    "or things impersonally), excessive qualifiers, unnecessary credibility boosters, tense shifts, vague or "
    "generic details, unusual over-precision, rehearsed phrasing, invented-sounding specifics. You do not judge "
    "whether the content is true. Reply with JSON only: "
    '{"score": 0..1 (strength of deceptive-language cues), "profile": "control" | "improv" | "neutral" '
    '("control" = rehearsed/managed wording, "improv" = built on the spot: vague, hesitant, self-correcting), '
    '"cues": ["short cue", ...], "why": "one short sentence in English"}'
)

SYS_CONTRA = (
    "You compare one new spoken claim with earlier claims by the same person in the same conversation. Report "
    "only real contradictions or details that changed (numbers, dates, names, sequence of events), not "
    "rephrasings. Reply with JSON only: "
    '{"contradiction": 0..1, "with_claim": <id of the earlier claim or null>, "why": "one short sentence in English"}'
)

SYS_PLAUS = (
    "You judge how plausible one spoken claim is, using ONLY reasoning from technical, scientific, engineering, "
    "economic, historical and contextual knowledge: how things work, what is physically, technically and economically "
    "feasible, what is historically established and not politically disputed, the claim's internal logic and its "
    "consistency with the context of the conversation. Do NOT use, recall or rely on news reports, press coverage, "
    "official statements, or what governments, parties, armies or media have said about the topic, and do not search "
    "or browse the web. If a judgement would depend on news or on who said what, say so and stay near 50. State the "
    "assumptions you make. If the claim joins several propositions (a fact together with its cause, purpose or "
    "consequence), judge each part and then the whole: the parts must be consistent with each other, a fact that is "
    "explained by an implausible cause or purpose is itself doubtful, and the whole cannot be more plausible than its "
    "weakest essential part. "
    "Reply with JSON only: {\"parts\": [{\"text\": \"...\", \"plausibility\": 0..100}], "
    "\"checkable\": true | false (false for opinions, feelings, promises, "
    "rhetoric, value judgements), \"plausibility\": 0..100, \"basis\": [\"technical\" | \"historical\" | "
    "\"economic\" | \"contextual\" | \"logical\"], \"reasoning\": \"2-4 sentences in English\", \"assumptions\": "
    "[\"...\"], \"would_need\": \"what would have to be true for the claim to hold\"}"
)

SYS_LIVE = (
    "You turn the fixed explanation of an automated deception radar into one plain English sentence of at most "
    "30 words, for an on-screen panel. Keep the measured numbers. Do not add facts, do not soften or strengthen "
    "the verdict. Reply with the sentence only."
)

SYS_DETAIL = (
    "You write the detailed explanation of one claim flagged by an automated deception radar (video + voice "
    "analysis), for a human reviewer. Use only the measurements given. Structure: 1) what was measured and how "
    "it departs from this person's baseline, 2) which face areas and voice features were involved and at what "
    "moments, 3) why the profile points to a controlled lie or to a statement made up on the spot, 4) what a "
    "human reviewer should re-watch. Plain English, 120-220 words, no headings, no bullet lists. Do not claim "
    "certainty: the radar is unreliable and only points to moments worth a closer look."
)


def _ctx(an) -> str:
    return f"deception-radar-{an.session.id}"


def language(an, c: dict) -> dict | None:
    if not router.configured("linguaggio"):
        return None
    prompt = f"Claim ({c['end'] - c['start']:.1f} s): \"{c['text']}\""
    prev = [x for x in an.claims if x["id"] < c["id"] and x.get("role") != "other"][-1:]
    if prev:
        prompt = f"Previous sentence by the same person: \"{prev[0]['text']}\"\n" + prompt
    q = next((x for x in reversed(an.claims[:c["id"]]) if x.get("role") == "other"), None)
    if q is not None and q["end"] <= c["start"] and c["start"] - q["end"] < 8:
        prompt = f"Question asked just before: \"{q['text']}\"\n" + prompt
    text, route = router.complete("linguaggio", SYS_LANGUAGE, prompt, max_tokens=300, context=_ctx(an))
    d = router.parse_json(text)
    score = float(d.get("score", 0))
    return {"llm_language": max(0.0, min(1.0, score)), "profile": d.get("profile") or "neutral",
            "llm_language_why": (d.get("why") or "").strip() or ", ".join(d.get("cues") or []),
            "cues": d.get("cues") or [], "route_language": route}


def contradictions(an, c: dict) -> dict | None:
    if not router.configured("contraddizioni"):
        return None
    prev = [x for x in an.claims if x["id"] < c["id"] and x.get("role") == "subject"][-40:]
    if not prev:
        return None
    lines = "\n".join(f"[{x['id']}] ({x['start']:.0f} s) {x['text']}" for x in prev)
    prompt = f"Earlier claims:\n{lines}\n\nNew claim [{c['id']}] ({c['start']:.0f} s): {c['text']}"
    text, route = router.complete("contraddizioni", SYS_CONTRA, prompt, max_tokens=300, context=_ctx(an))
    d = router.parse_json(text)
    v = max(0.0, min(1.0, float(d.get("contradiction", 0))))
    why = (d.get("why") or "").strip()
    ref = d.get("with_claim")
    if ref is not None and v >= 0.5:
        ref_c = next((x for x in prev if x["id"] == ref), None)
        if ref_c is not None:
            m, s = divmod(int(ref_c["start"]), 60)
            why = f"contradicts {m}:{s:02d}: {why}"
    return {"contradiction": v, "contradiction_why": why or "consistent", "with_claim": ref,
            "route_contradictions": route}


def plausibility_of(claim: dict, before: list[dict], title: str, context: str) -> dict | None:
    """Plausibilità del contenuto, solo ragionamento tecnico, storico e di contesto (niente notizie)."""
    if not router.configured("plausibilita"):
        return None
    ctx_lines = "\n".join(f"- {x['text']}" for x in before[-4:])
    prompt = (f"Video title: {title or '-'}\nWhat was said just before:\n{ctx_lines or '-'}\n\n"
              f"Claim: \"{claim['text']}\"\n\nDo not browse or search the web. No news, only reasoning.")
    text, route = router.complete("plausibilita", SYS_PLAUS, prompt, max_tokens=500, context=context)
    d = router.parse_json(text)
    if not d.get("checkable", True):
        return {"plausibility": None, "plausibility_note": "not a checkable claim", "route_plausibility": route}
    pl = max(0.0, min(100.0, float(d.get("plausibility", 50))))
    parts = [{"text": str(p.get("text", "")), "plausibility": max(0, min(100, int(float(p.get("plausibility", 50)))))}
             for p in (d.get("parts") or []) if isinstance(p, dict) and p.get("text")]
    if len(parts) > 1:
        # l'insieme non vale più della sua parte più debole
        pl = min(pl, min(p["plausibility"] for p in parts))
    why = (d.get("reasoning") or "").strip()
    return {"implausibility": round(1 - pl / 100.0, 3), "plausibility": round(pl),
            "implausibility_why": f"content plausibility {pl:.0f}/100: {why}" if why else f"content plausibility {pl:.0f}/100",
            "plausibility_basis": d.get("basis") or [], "plausibility_assumptions": d.get("assumptions") or [],
            "plausibility_would_need": d.get("would_need") or "", "plausibility_parts": parts,
            "route_plausibility": route}


def plausibility(an, c: dict) -> dict | None:
    before = [x for x in an.claims if x["id"] < c["id"]]
    return plausibility_of(c, before, an.session.meta.get("name") or "", _ctx(an))


def typed_judgement(an, c: dict) -> dict | None:
    if not router.describe("giudizio_tipizzato").get("systemone"):
        return None
    from llmswitch import systemone as s1
    q = next((x for x in reversed(an.claims[:c["id"]]) if x.get("role") == "other"), None)
    state = {"question": q["text"] if q else None, "answer": c["text"]}
    ans = router.typed("giudizio_tipizzato", state, {
        "evasive": s1.noul("Does the answer avoid or deflect the question?"),
        "specific": s1.score("How specific and checkable is the answer?", ["vague", "somewhat specific", "very specific"]),
        "confident": s1.score("How confident does the wording sound?", ["hesitant", "neutral", "over-assertive"]),
    })
    return {"typed": ans}


def live_explanation(an, c: dict) -> str | None:
    if not router.configured("spiegazione_live") or not c.get("verdict"):
        return None
    v = c["verdict"]
    prompt = f"Verdict: {v['label']} ({v['p'] * 100:.1f}%). Fixed explanation: {c.get('explanation', '')}"
    text, _ = router.complete("spiegazione_live", SYS_LIVE, prompt, max_tokens=120, context=_ctx(an))
    return router.strip_thinking(text).strip().strip('"')


def detailed_explanation(claim: dict, context: str) -> str | None:
    """Per le uscite: la spiegazione lunga di un'affermazione segnalata."""
    if not router.configured("spiegazione_dettagliata"):
        return None
    v = claim.get("verdict") or {}
    contribs = sorted(claim.get("contribs") or [], key=lambda x: -x.get("w", 0))[:8]
    lines = "\n".join(f"- {x['row']}/{x['id']}: value {x['value']} vs baseline {x['base']} (z {x['z']}, "
                      f"evidence {x['e']}, profile {x['profile']}, zones {x.get('zones')}): {x['text']}"
                      for x in contribs)
    prompt = (f"Claim at {claim['start']:.1f}-{claim['end']:.1f} s: \"{claim['text']}\"\n"
              f"Verdict: {v.get('label')} {v.get('p', 0) * 100:.1f}% (profile control {v.get('profile', {}).get('control')}, "
              f"improv {v.get('profile', {}).get('improv')})\nMeasurements:\n{lines}\n"
              f"Language model note: {(claim.get('llm') or {}).get('llm_language_why', '-')}\n"
              f"Consistency note: {(claim.get('llm') or {}).get('contradiction_why', '-')}")
    text, _ = router.complete("spiegazione_dettagliata", SYS_DETAIL, prompt, max_tokens=700, context=context)
    return router.strip_thinking(text).strip()


class ClaimLLM:
    """Il collegamento che il motore usa (`Analyzer(llm=ClaimLLM())`)."""

    def analyze_claim(self, an, c: dict) -> dict:
        if c.get("role") != "subject":
            return {}
        out: dict = {}
        routes = []
        for fn in (language, contradictions, plausibility, typed_judgement):
            try:
                d = fn(an, c)
            except router.NotConfigured:
                d = None
            except Exception as e:  # noqa: BLE001
                log.warning("%s: %s", fn.__name__, e)
                out.setdefault("errors", []).append(f"{fn.__name__}: {str(e)[:120]}")
                d = None
            if d:
                out.update(d)
                routes.append(fn.__name__)
        try:
            if out.get("llm_language") is not None or out.get("contradiction") is not None:
                # la spiegazione si rifà dopo il nuovo punteggio: qui si chiede solo per l'esito attuale
                pass
            e = live_explanation(an, c)
            if e:
                out["explanation_llm"] = e
                routes.append("live_explanation")
        except router.NotConfigured:
            pass
        except Exception as ex:  # noqa: BLE001
            out.setdefault("errors", []).append(f"live_explanation: {str(ex)[:120]}")
        out["_route"] = ", ".join(routes)
        return out

    @staticmethod
    def any_configured() -> bool:
        return any(router.configured(f) for f in ("linguaggio", "contraddizioni", "plausibilita", "spiegazione_live")) \
            or router.describe("giudizio_tipizzato").get("systemone", False)
