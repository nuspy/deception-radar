"""Lettura labiale su una sessione chiusa: i quattro usi decisi dall'utente, tutti fuori indice.

- «voice»:   per ogni frase del soggetto, il testo letto dalle labbra e quanto coincide con la voce;
             dove non coincide (molto meno del solito per quel video) una nota: doppiaggio, montaggio,
             un'altra persona che parla?
- «speaker»: con più volti nell'immagine, chi pronuncia davvero le parole sentite; il volto della
             frase vale solo se è il soggetto (il resto della frase si giudica dalla voce).
- «offmic»:  le altre persone inquadrate che muovono le labbra fuori microfono: il loro testo,
             come sottotitolo sopra il volto.
- «silent»:  dove le labbra del soggetto si muovono ma non c'è audio (o non è stato trascritto), il
             testo letto diventa un'affermazione segnata «lip-read», giudicata dal volto.
"""
from __future__ import annotations

import difflib
import re
from collections import Counter

import numpy as np

from ..video.face import BS
from . import MODELS, model_for
from .client import LipReader, grid, points_for

USES = ("voice", "speaker", "offmic", "silent")
# movimento delle labbra (dispersione in 1 s di apertura della bocca) oltre il quale la bocca parla
ACTIVE = 0.03
MIN_STRETCH = 1.2
MAX_STRETCH = 12.0


def norm(text: str) -> list[str]:
    return re.sub(r"[^\w\s']", " ", (text or "").lower()).split()


def similarity(a: str, b: str) -> float:
    """Somiglianza tra due trascrizioni, 0..1, parola per parola (ordine compreso)."""
    wa, wb = norm(a), norm(b)
    if not wa or not wb:
        return 0.0
    return difflib.SequenceMatcher(None, wa, wb, autojunk=False).ratio()


def mouth_activity(S: dict) -> np.ndarray:
    t = S["t"]
    bs = S["bs"]
    m = bs[:, BS["jawOpen"]] + bs[:, BS["mouthLowerDownLeft"]] + bs[:, BS["mouthLowerDownRight"]]
    out = np.zeros(len(t))
    j0 = 0
    for i in range(len(t)):
        while t[j0] < t[i] - 0.5:
            j0 += 1
        j1 = i
        while j1 + 1 < len(t) and t[j1 + 1] <= t[i] + 0.5:
            j1 += 1
        w = m[j0:j1 + 1]
        out[i] = float(w.std()) if len(w) > 3 else 0.0
    return out


def active_stretches(S: dict, skip: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Tratti in cui la bocca della persona si muove come quando si parla, fuori dagli intervalli `skip`."""
    t = S["t"]
    if len(t) < 10:
        return []
    act = mouth_activity(S) > ACTIVE
    for a, b in skip:
        act &= ~((t >= a) & (t <= b))
    out: list[tuple[float, float]] = []
    i = 0
    while i < len(t):
        if not act[i]:
            i += 1
            continue
        j = i
        # buchi sotto 0,4 s restano dentro lo stesso tratto
        while j + 1 < len(t) and (act[j + 1] or (t[j + 1] - t[j] < 0.4 and j + 2 < len(t) and act[j + 2])):
            j += 1
        a, b = float(t[i]), float(t[j])
        while b - a > MAX_STRETCH:
            out.append((a, a + MAX_STRETCH))
            a += MAX_STRETCH
        if b - a >= MIN_STRETCH:
            out.append((a, b))
        i = j + 1
    return out


def runs(points: list, max_gap: int = 3, min_len: int = 25) -> list[tuple[int, int]]:
    """Tratti continui in cui il volto c'è (buchi fino a `max_gap` fotogrammi), lunghi almeno `min_len`
    fotogrammi (1 s a 25 fps). Fuori da questi tratti il modello leggerebbe un'altra inquadratura."""
    out, i, n = [], 0, len(points)
    while i < n:
        if points[i] is None:
            i += 1
            continue
        j, gap = i, 0
        k = i + 1
        while k < n:
            if points[k] is None:
                gap += 1
                if gap > max_gap:
                    break
            else:
                j, gap = k, 0
            k += 1
        if j - i + 1 >= min_len:
            out.append((i, j + 1))
        i = k
    return out


class _Run:
    def __init__(self, an, reader: LipReader, video: str, width: int, height: int) -> None:
        self.an, self.reader, self.video, self.w, self.h = an, reader, video, width, height

    def read(self, person: int, a: float, b: float, min_cov: float = 0.5) -> dict | None:
        """Le labbra della persona tra a e b, solo nei tratti in cui è inquadrata. `spans` dice quali."""
        times = grid(a, b)
        pts, cov = points_for(self.an.log, person, times, self.w, self.h)
        spans = runs(pts)
        used = sum(j - i for i, j in spans) / max(1, len(times))
        if cov < min_cov or not spans:
            return None
        texts, secs = [], 0.0
        for i, j in spans:
            r = self.reader.read(self.video, times[i:j], pts[i:j])
            if r.get("error"):
                return {"text": "", "error": r["error"], "coverage": round(used, 2)}
            texts.append((r.get("text") or "").strip())
            secs += r.get("seconds") or 0.0
        return {"text": " ".join(t for t in texts if t), "coverage": round(used, 2), "seconds": round(secs, 2),
                "spans": [(times[i], times[j - 1]) for i, j in spans]}


def words_in(words: list[dict], spans: list[tuple[float, float]]) -> str:
    """Le parole sentite il cui centro cade nei tratti letti."""
    return " ".join(w["w"] for w in words if any(a - 0.1 <= (w["s"] + w["e"]) / 2 <= b + 0.1 for a, b in spans))


def run_person(s, job, person: int, start: float | None = None, end: float | None = None,
               lang: str | None = None) -> dict:
    """Pagina «Lip reading»: tutto ciò che dicono le labbra di una persona, tratto per tratto, con i tempi.
    Il risultato sta in `lipread_p<persona>.json` nella sessione."""
    from ..reanalyze import load_analyzer
    an = load_analyzer(s)
    lang = lang or model_for(an.language)
    if not lang:
        raise RuntimeError(f"no lip reading model for language «{an.language or '?'}»")
    video = s.path("original.mp4")
    v = s.meta.get("video") or {}
    if not video.is_file() or not v.get("width"):
        raise RuntimeError("this session has no video to read lips from")
    S = an.log.series(person, start, end)
    if len(S["t"]) < 25:
        raise RuntimeError("this person is not in view long enough in the chosen range")
    stretches = active_stretches(S, [])
    job.update(0.03, f"loading the {MODELS[lang]['label']} model")
    segments = []
    with LipReader(lang) as reader:
        run = _Run(an, reader, str(video), int(v["width"]), int(v["height"]))
        for k, (a, b) in enumerate(stretches):
            if job.cancel.is_set():
                break
            job.update(0.05 + 0.9 * k / max(1, len(stretches)), f"stretch {k + 1}/{len(stretches)}")
            r = run.read(person, a, b, min_cov=0.6)
            if not r or not r["text"]:
                continue
            heard = words_in(an.words, r["spans"])
            segments.append({"start": round(a, 2), "end": round(b, 2), "text": r["text"], "heard": heard,
                             "match": round(similarity(r["text"], heard), 3) if heard else None})
    out = {"person": person, "lang": lang, "model": MODELS[lang]["label"], "wer": MODELS[lang]["wer"],
           "start": start, "end": end, "segments": segments}
    s.write_json(f"lipread_p{person}.json", out)
    return {"segments": len(segments), "lang": lang}


def run_lipreading(s, job, uses: list[str] | None = None, lang: str | None = None) -> dict:
    from ..reanalyze import load_analyzer
    uses = [u for u in (uses or USES) if u in USES]
    an = load_analyzer(s)
    lang = lang or model_for(an.language)
    if not lang:
        raise RuntimeError(f"no lip reading model for language «{an.language or '?'}»: install one with "
                           "tools/install_lipreading.py")
    video = s.path("original.mp4")
    v = s.meta.get("video") or {}
    if not video.is_file() or not v.get("width"):
        raise RuntimeError("this session has no video to read lips from")
    subj = an.subject()
    claims = [c for c in an.claims if c.get("role") == "subject" or c.get("lipread_only")]
    job.update(0.02, f"loading the {MODELS[lang]['label']} model")
    stats = Counter()
    with LipReader(lang) as reader:
        run = _Run(an, reader, str(video), int(v["width"]), int(v["height"]))
        total = max(1, len(claims))
        # 1) frasi del soggetto: testo dalle labbra, coincidenza con la voce, chi parla
        for k, c in enumerate([c for c in an.claims if not c.get("lipread_only")]):
            if job.cancel.is_set():
                break
            job.update(0.05 + 0.6 * k / total, f"claim {k + 1}/{total}")
            seen = an.log.persons_between(c["start"], c["end"])
            frames = an.log.frames_between(c["start"], c["end"]) or 1
            cands = [p for p, n in seen.items() if n / frames >= 0.3]
            reads = {}
            if "voice" in uses and subj in cands:
                reads[subj] = run.read(subj, c["start"], c["end"])
            if "speaker" in uses and len(cands) > 1:
                for p in cands:
                    if p not in reads:
                        reads[p] = run.read(p, c["start"], c["end"])
            reads = {p: r for p, r in reads.items() if r and r.get("text")}
            if not reads:
                continue
            # ogni lettura si confronta con le parole sentite negli stessi tratti
            scores = {p: round(similarity(r["text"], words_in(c["words"], r["spans"]) or c["text"]), 3)
                      for p, r in reads.items()}
            if subj in reads:
                c["lipread"] = {"text": reads[subj]["text"], "lang": lang, "wer": MODELS[lang]["wer"],
                                "coverage": reads[subj]["coverage"], "spans": reads[subj]["spans"],
                                "heard": words_in(c["words"], reads[subj]["spans"])}
                c["lip_match"] = {"score": scores[subj]}
                stats["read"] += 1
            if "speaker" in uses and len(scores) > 1:
                best = max(scores, key=scores.get)
                rest = max((v_ for p, v_ in scores.items() if p != best), default=0.0)
                c["lip_speaker"] = {"person": best, "scores": {str(p): v_ for p, v_ in scores.items()},
                                    "margin": round(scores[best] - rest, 3)}
                stats["speaker"] += 1
        # labbra e voce: dove coincidono molto meno del solito in questo video
        sc = [c["lip_match"]["score"] for c in an.claims if c.get("lip_match")]
        if sc:
            usual = float(np.median(sc))
            for c in an.claims:
                m = c.get("lip_match")
                if not m:
                    continue
                m["usual"] = round(usual, 3)
                lr_ = c.get("lipread") or {}
                long_enough = sum(b - a for a, b in lr_.get("spans") or []) >= 2.5 and len(norm(lr_.get("heard"))) >= 6
                # su tratti brevi il modello legge male da sé: un doppiaggio o un montaggio danno quasi zero
                # su tratti lunghi, mentre il video di solito coincide
                m["mismatch"] = bool(long_enough and usual >= 0.35 and m["score"] < min(0.15, usual - 0.35))
                stats["mismatch"] += int(m["mismatch"])
        # 2) fuori microfono e senza audio: tratti in cui le labbra si muovono senza parole sentite
        spoken = [(w["s"] - 0.2, w["e"] + 0.2) for w in an.words]
        offmic, silent = [], []
        if "offmic" in uses or "silent" in uses:
            for p in sorted(an.log.by_person):
                S = an.log.series(p)
                if p == subj:
                    if "silent" not in uses:
                        continue
                    skip = spoken
                else:
                    if "offmic" not in uses:
                        continue
                    # chi parla per le frasi sentite lo dice la lettura labiale; il resto è fuori microfono
                    skip = [(c["start"], c["end"]) for c in an.claims
                            if (c.get("lip_speaker") or {}).get("person") == p]
                for a, b in active_stretches(S, skip):
                    if job.cancel.is_set():
                        break
                    r = run.read(p, a, b, min_cov=0.6)
                    if not r or len(norm(r["text"])) < 2:
                        continue
                    if p == subj:
                        silent.append((a, b, r))
                    else:
                        i = int(np.argmin(np.abs(S["t"] - (a + b) / 2)))
                        bb = np.clip(S["bbox"][i] * 10000, -32000, 32000).astype(int).tolist()
                        offmic.append({"p": int(p), "start": round(a, 2), "end": round(b, 2),
                                       "text": r["text"], "bbox": bb, "lang": lang})
        job.update(0.75, "rescoring")
    # le frasi lette dalle labbra senza audio diventano affermazioni del soggetto
    an.claims = [c for c in an.claims if not c.get("lipread_only")]
    if silent:
        spk = Counter(c["spk"] for c in an.claims if c.get("role") == "subject").most_common(1)
        spk_id = spk[0][0] if spk else 0
        for a, b, r in silent:
            text = r["text"][:1].upper() + r["text"][1:].lower()
            an.claims.append({"id": 0, "seg": -1, "spk": spk_id, "start": round(a, 2), "end": round(b, 2),
                              "text": text, "words": [], "latency": None, "status": "pending", "role": "subject",
                              "verdict": None, "lipread_only": True,
                              "lipread": {"text": r["text"], "lang": lang, "wer": MODELS[lang]["wer"],
                                          "coverage": r["coverage"]}})
        an.claims.sort(key=lambda c: c["start"])
        for i, c in enumerate(an.claims):
            c["id"] = i
    stats["silent"] = len(silent)
    stats["offmic"] = len(offmic)
    an.offmic = offmic
    an.lip_speakers = [(c["start"], c["end"], c["lip_speaker"]["person"], c["lip_speaker"]["margin"])
                       for c in an.claims if c.get("lip_speaker")]
    an.rescore_all()
    an.save(frames=False)
    s.set(lipreading={"lang": lang, "uses": uses, **stats})
    job.update(1.0, f"{stats['read']} claims read, {stats['mismatch']} mismatches, {stats['offmic']} off-mic, "
                    f"{stats['silent']} silent")
    return dict(stats, lang=lang)
