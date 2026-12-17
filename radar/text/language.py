"""Segnali nelle parole, senza LLM (inglese e italiano).

Conta per parola: esitazioni, attenuazioni («I think», «forse»), rafforzativi di sincerità
(«honestly», «te lo giuro»), espressioni vaghe, autocorrezioni, assoluti, negazioni e quanto
la persona parla in prima persona. L'LLM (funzione `linguaggio`) aggiunge il suo giudizio
sopra questi conteggi; senza LLM restano questi.
"""
from __future__ import annotations

import re

LEX = {
    "fillers": {
        "en": ["um", "uh", "uhm", "umm", "er", "erm", "ah", "hmm", "mm", "eh", "you know", "i mean"],
        "it": ["ehm", "eh", "uhm", "mmh", "cioè", "tipo", "diciamo", "insomma", "ecco", "boh"],
    },
    "hedges": {
        "en": ["i think", "i believe", "maybe", "perhaps", "probably", "kind of", "sort of", "i guess",
               "as far as i know", "to my knowledge", "i don't recall", "i don't remember",
               "not that i know", "i suppose", "somewhat", "basically", "more or less"],
        "it": ["penso", "credo", "forse", "probabilmente", "per quanto ne so", "non ricordo",
               "mi sembra", "suppongo", "più o meno", "in pratica"],
    },
    "boosters": {
        "en": ["honestly", "to be honest", "frankly", "believe me", "trust me", "i swear",
               "to tell you the truth", "truthfully", "to be fair", "i promise", "genuinely"],
        "it": ["sinceramente", "onestamente", "te lo giuro", "giuro", "credimi", "a dire il vero",
               "in tutta onestà", "francamente", "fidati"],
    },
    "vague": {
        "en": ["something", "stuff", "things", "somewhere", "somehow", "whatever", "etc", "and so on",
               "a lot of", "some kind of", "or something", "a bunch of", "all that"],
        "it": ["qualcosa", "cose", "roba", "eccetera", "in qualche modo", "da qualche parte",
               "una specie di", "e così via", "tutto quanto"],
    },
    "corrections": {
        "en": ["i mean", "sorry", "rather", "no wait", "let me rephrase", "actually", "or rather"],
        "it": ["cioè", "volevo dire", "anzi", "scusa", "o meglio", "meglio dire"],
    },
    "absolutes": {
        "en": ["never", "always", "every", "all", "nothing", "nobody", "everything", "absolutely",
               "completely", "totally", "entirely", "none"],
        "it": ["mai", "sempre", "ogni", "tutto", "tutti", "niente", "nessuno", "assolutamente",
               "completamente", "totalmente"],
    },
    "negations": {
        "en": ["no", "not", "never", "n't", "nothing", "nobody", "neither", "nor"],
        "it": ["non", "mai", "no", "niente", "nessuno", "né"],
    },
    "first_person": {
        "en": ["i", "me", "my", "mine", "myself", "i'm", "i've", "i'd", "i'll"],
        "it": ["io", "me", "mi", "mio", "mia", "miei", "mie", "ho", "sono"],
    },
    "affirm": {
        "en": ["yes", "yeah", "yep", "sure", "absolutely", "definitely", "of course", "correct", "right"],
        "it": ["sì", "certo", "certamente", "assolutamente", "esatto", "giusto"],
    },
}

_WORD = re.compile(r"[\w']+", re.UNICODE)


def tokens(text: str) -> list[str]:
    return [t.lower() for t in _WORD.findall(text)]


def _count(toks: list[str], phrases: list[str]) -> int:
    joined = " " + " ".join(toks) + " "
    n = 0
    for p in phrases:
        if " " in p or "'" in p:
            n += joined.count(" " + p + " ")
        elif p == "n't":
            n += sum(1 for t in toks if t.endswith("n't"))
        else:
            n += sum(1 for t in toks if t == p)
    return n


def _lang(language: str | None) -> list[str]:
    if language and language.startswith("it"):
        return ["it", "en"]
    return ["en", "it"] if not language else (["en"] if language.startswith("en") else ["en", "it"])


def features(text: str, language: str | None = None) -> dict:
    toks = tokens(text)
    n = max(1, len(toks))
    out = {"n_words": len(toks)}
    langs = _lang(language)
    for key in ("fillers", "hedges", "boosters", "vague", "corrections", "absolutes", "negations",
                "first_person"):
        c = sum(_count(toks, LEX[key][lg]) for lg in langs)
        out[key] = c / n
        out[key + "_n"] = c
    # parole ripetute di seguito («I I», «the the»): autocorrezioni non dette
    reps = sum(1 for a, b in zip(toks, toks[1:]) if a == b and a not in ("very", "no", "molto"))
    out["corrections"] += reps / n
    out["corrections_n"] += reps
    return out


def is_negation(word: str, language: str | None = None) -> bool:
    w = word.lower().strip(".,!?;:")
    return any(w == x or (x == "n't" and w.endswith("n't")) for lg in _lang(language)
               for x in LEX["negations"][lg])


def is_affirmation(word: str, language: str | None = None) -> bool:
    w = word.lower().strip(".,!?;:")
    return any(w == x for lg in _lang(language) for x in LEX["affirm"][lg] if " " not in x)


def found(text: str, key: str, language: str | None = None) -> list[str]:
    """Le espressioni di una categoria trovate nel testo (per le spiegazioni)."""
    toks = tokens(text)
    joined = " " + " ".join(toks) + " "
    hits = []
    for lg in _lang(language):
        for p in LEX[key][lg]:
            if (" " in p and " " + p + " " in joined) or (" " not in p and p in toks):
                hits.append(p)
    return list(dict.fromkeys(hits))
