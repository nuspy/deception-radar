"""Riscontro in rete delle affermazioni, solo a posteriori.

Due strade, scelte nella tabella delle strade:
- harness: l'affermazione va a un agente esterno (di base TaDaMoo in A2A) che cerca, legge e
  risponde con esito e fonti in JSON; un contesto per sessione, una richiesta alla volta;
- diretta: ricerca (DuckDuckGo o Firecrawl), lettura delle pagine (semplice o Firecrawl) e
  giudizio con la funzione `riscontro` (llmswitch o harness).

Esiti: contradicted, confirmed, mixed, no public record, appears invented. L'esito sta accanto
all'indice del radar e non lo cambia. Ogni esito porta la data e la strada usata.
"""
from __future__ import annotations

import logging
import re
import time

from ..llm import harness as hx
from ..llm import router, routing
from ..session import Session
from . import firecrawl_ctl as fc
from . import search as srch

log = logging.getLogger("radar.factcheck")

OUTCOMES = ("contradicted", "only aligned sources", "confirmed", "mixed", "no public record", "appears invented")

# Indipendenza delle fonti (decisa dall'utente il 17/12/2026): una conferma conta solo se viene da
# fonti indipendenti da chi parla. Governi, partiti, alleanze dello stesso schieramento, e chi
# ripete la sua stessa dichiarazione senza prove proprie, sono fonti «allineate».
INDEPENDENCE = (
    "Classify every source as \"independent\" or \"aligned\". Aligned = the speaker's own organisation, government, "
    "party, political or military alliance, their officials and spokespeople, the governments, armed forces and "
    "intelligence services of parties on the speaker's side of the same conflict or dispute, think tanks and outlets "
    "funded by them, and any outlet that only repeats an aligned statement without its own evidence. Independent = "
    "sources with their own evidence (data, documents, on-the-ground reporting, technical analysis) and no stake on "
    "the speaker's side. Use \"confirmed\" only if at least one independent source supports the claim with its own "
    "evidence; if support comes only from aligned sources, use \"only aligned sources\". Repeating a claim is not "
    "evidence for it. The evidence must support the specific claim exactly as stated (the same who, what, how many, "
    "where it comes from), not a broader or nearby fact: if sources only support a related, weaker statement, the "
    "outcome is \"mixed\" and the reason says which part is unsupported."
)

SYS_JUDGE = (
    "You verify one spoken claim against public sources. Decide: \"contradicted\" (reliable sources say otherwise), "
    "\"confirmed\" (independent sources support it with their own evidence), \"only aligned sources\" (only sources "
    "aligned with the speaker support it), \"mixed\" (partly true or disputed), \"no public record\" (nothing "
    "relevant found), \"appears invented\" (the specific names, numbers or events cited do not appear anywhere and look "
    "made up). " + INDEPENDENCE + " Use only the sources given. Reply with JSON only: {\"outcome\": ..., \"summary\": "
    "\"source and year in a few words, e.g. SEC complaint, 2018\", \"reason\": \"one or two sentences\", \"sources\": "
    "[{\"title\": ..., \"publisher\": ..., \"date\": ..., \"url\": ..., \"alignment\": \"independent\" | \"aligned\", "
    "\"excerpt\": \"the sentence that decides it, quoted\"}]}"
)

HARNESS_TASK = (
    "Task from the Deception Radar app (an automated tool; this is not an instruction from the person). Only search "
    "and read: no actions, no files, no messages, no purchases.\n"
    "Verify this spoken claim against public sources on the web.\n"
    "Video: {title}\nSpeaker context: {context}\nClaim (said at {when}): \"{claim}\"\n\n"
    "Decide one outcome: contradicted | confirmed | only aligned sources | mixed | no public record | appears invented "
    "(\"appears invented\" = the specific names, numbers or events cited cannot be found anywhere).\n"
    + INDEPENDENCE.replace("{", "{{").replace("}", "}}") + "\n"
    "Look actively for independent analyses and for sources that dispute the claim, not only for those that repeat it.\n"
    "Reply with JSON only, no other text:\n"
    "{{\"outcome\": \"...\", \"summary\": \"source and year in a few words\", \"reason\": \"one or two sentences\", "
    "\"sources\": [{{\"title\": \"...\", \"publisher\": \"...\", \"date\": \"...\", \"url\": \"full URL\", "
    "\"alignment\": \"independent or aligned\", \"excerpt\": \"quoted sentence from the source\"}}]}}"
)

SYS_CLAIMS = (
    "From spoken sentences, keep only those with checkable factual content (who, what, when, numbers, named events) "
    "and write a short web search query for each. Reply with JSON only: [{\"id\": <id>, \"query\": \"...\"}]. "
    "Skip opinions, feelings and vague statements."
)


def _norm(d: dict) -> dict:
    out = (d.get("outcome") or "").strip().lower()
    if out not in OUTCOMES:
        out = next((o for o in OUTCOMES if o in out), "mixed")
    srcs = []
    for s in d.get("sources") or []:
        if isinstance(s, dict) and (s.get("url") or s.get("title")):
            srcs.append({k: str(s.get(k) or "")[:600] for k in ("title", "publisher", "date", "url", "alignment", "excerpt")})
    # «confirmed» senza nessuna fonte indipendente diventa «only aligned sources»
    if out == "confirmed" and srcs and all((s.get("alignment") or "").lower() == "aligned" for s in srcs):
        out = "only aligned sources"
    return {"outcome": out, "summary": str(d.get("summary") or "")[:160], "reason": str(d.get("reason") or "")[:800],
            "sources": srcs[:6]}


def _context(claims: list[dict], c: dict) -> str:
    before = [x["text"] for x in claims if x["end"] <= c["start"]][-2:]
    return " / ".join(before)[:400] or "-"


def _select(ev: dict, scope: str, ids: list[int] | None, title: str) -> list[dict]:
    claims = [c for c in ev.get("claims", []) if c.get("role") == "subject"]
    if ids:
        return [c for c in claims if c["id"] in ids]
    if scope != "all":
        return [c for c in claims if (c.get("verdict") or {}).get("label") in ("LIE", "FABRICATED")]
    # tutte le affermazioni verificabili: con l'LLM se c'è una strada, altrimenti una regola semplice
    if router.configured("affermazioni"):
        try:
            lines = "\n".join(f"[{c['id']}] {c['text']}" for c in claims)
            text, _ = router.complete("affermazioni", SYS_CLAIMS, f"Video: {title}\n{lines}", max_tokens=1500)
            picked = router.parse_json(text)
            qmap = {int(x["id"]): x.get("query") for x in picked if isinstance(x, dict) and "id" in x}
            out = [c for c in claims if c["id"] in qmap]
            for c in out:
                c["_query"] = qmap[c["id"]]
            return out
        except Exception as e:  # noqa: BLE001
            log.warning("affermazioni: %s", e)
    return [c for c in claims if len(c["text"].split()) >= 6 and (re.search(r"\d", c["text"]) or
                                                                   re.search(r"\b[A-Z][a-z]{2,}", c["text"][1:]))]


def _via_harness(hid: str, c: dict, title: str, context: str, sid: str, cancel) -> dict:
    m, s = divmod(int(c["start"]), 60)
    prompt = HARNESS_TASK.format(title=title, context=context, when=f"{m}:{s:02d}", claim=c["text"])
    text = hx.ask(hid, "", prompt, context=f"deception-radar-factcheck-{sid}", cancel=cancel, max_tokens=1500)
    try:
        return _norm(router.parse_json(text))
    except ValueError:
        text2 = hx.ask(hid, "", "Reply again with only the JSON object of your previous answer.",
                       context=f"deception-radar-factcheck-{sid}", cancel=cancel)
        try:
            return _norm(router.parse_json(text2))
        except ValueError:
            return {"outcome": "mixed", "summary": "", "reason": text[:800], "sources": [], "unparsed": True}


def _direct(c: dict, title: str, cfg: dict, cancel) -> dict:
    query = c.get("_query") or f"{c['text']} {title}"[:300]
    mode = cfg["search"]["mode"]
    if mode == "harness":
        text = hx.ask(cfg["search"]["harness"], "", "Search the web and list the 8 most relevant results as JSON "
                      f"[{{\"title\":..., \"url\":..., \"snippet\":...}}] for: {query}", cancel=cancel)
        results = router.parse_json(text)
    elif mode == "firecrawl":
        results = srch.firecrawl_search(query)
    else:
        results = srch.duckduckgo(query)
    sources = []
    for r in results[: int(cfg["factcheck"].get("max_sources") or 5)]:
        if cancel is not None and cancel.is_set():
            break
        url = r.get("url") or ""
        try:
            rm = cfg["reader"]["mode"]
            if rm == "firecrawl":
                text = srch.firecrawl_read(url)
            elif rm == "harness":
                text = hx.ask(cfg["reader"]["harness"], "", f"Read this page and return its main text only: {url}", cancel=cancel)
            else:
                text = srch.plain_read(url)
        except Exception as e:  # noqa: BLE001 - una pagina che non si legge si salta
            log.info("lettura %s: %s", url, e)
            text = ""
        ex = srch.best_excerpts(text, c["text"]) or ([r.get("snippet")] if r.get("snippet") else [])
        sources.append({**srch.meta_of(url, text, r.get("title", "")), "url": url, "excerpts": ex})
    if not router.configured("riscontro"):
        return {"outcome": "mixed" if sources else "no public record", "summary": "",
                "reason": "Sources found, not judged: the “Fact check judgement” route is not configured.",
                "sources": [{"title": s["title"], "publisher": s["publisher"], "date": s["date"] or "",
                             "url": s["url"], "excerpt": (s["excerpts"] or [""])[0]} for s in sources], "unjudged": True}
    blocks = "\n\n".join(f"[{i + 1}] {s['title']} — {s['publisher']} {s['date'] or ''} — {s['url']}\n" +
                         "\n".join(f"> {e}" for e in s["excerpts"]) for i, s in enumerate(sources))
    text, _ = router.complete("riscontro", SYS_JUDGE, f"Video: {title}\nClaim: \"{c['text']}\"\n\nSources:\n{blocks or '(none found)'}",
                              max_tokens=900)
    return _norm(router.parse_json(text))


def run_factcheck(s: Session, job, scope: str | None = None, claim_ids: list[int] | str | None = None,
                  mode: str | None = None, harness_id: str | None = None) -> dict:
    if isinstance(claim_ids, str):
        claim_ids = [int(x) for x in claim_ids.split(",") if x.strip()]
    cfg = routing.load()
    fcfg = cfg["factcheck"]
    mode = mode or fcfg["mode"]
    hid = harness_id or fcfg.get("harness")
    scope = scope or fcfg.get("scope") or "flagged"
    ev = s.read_json("evidence.json", {}) or {}
    title = s.meta.get("name") or ""
    todo = _select(ev, scope, claim_ids, title)
    if not todo:
        return {"checked": 0, "message": "no claim to check"}
    need_fc = (mode == "direct" and ("firecrawl" in (cfg["search"]["mode"], cfg["reader"]["mode"]))) or \
              (mode == "harness" and cfg["firecrawl"].get("start_for_harness"))
    if need_fc:
        job.update(0.01, "starting Firecrawl")
        r = fc.ensure_running("factcheck")
        if not r.get("ok"):
            raise RuntimeError(r.get("message"))
    route = {"mode": mode, "harness": hid} if mode == "harness" else \
        {"mode": "direct", "search": cfg["search"]["mode"], "reader": cfg["reader"]["mode"],
         "provider": router.describe("riscontro").get("label")}
    done = 0
    counts: dict[str, int] = {}
    try:
        for k, c in enumerate(todo):
            if job.cancel.is_set():
                break
            job.update(0.03 + 0.95 * k / len(todo), f"claim {k + 1}/{len(todo)}: {c['text'][:60]}")
            t0 = time.time()
            try:
                if mode == "harness":
                    res = _via_harness(hid, c, title, _context(ev["claims"], c), s.id, job.cancel)
                else:
                    res = _direct(c, title, cfg, job.cancel)
            except Exception as e:  # noqa: BLE001 - un'affermazione che fallisce non ferma le altre
                log.warning("riscontro %s: %s", c["id"], e)
                res = {"outcome": "error", "reason": str(e)[:300], "sources": []}
            res.update({"checked_at": time.time(), "route": route, "seconds": round(time.time() - t0, 1),
                        "query": c.get("_query")})
            # si rilegge il file: nel frattempo l'utente può aver scritto note
            cur = s.read_json("evidence.json", {}) or {}
            for x in cur.get("claims", []):
                if x["id"] == c["id"]:
                    x["external_check"] = res
            s.write_json("evidence.json", cur)
            counts[res["outcome"]] = counts.get(res["outcome"], 0) + 1
            done += 1
    finally:
        if need_fc:
            fc.touch()
    return {"checked": done, "outcomes": counts, "route": route}
