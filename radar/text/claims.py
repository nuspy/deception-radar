"""Divisione della trascrizione in affermazioni.

Un'affermazione è una frase (o una proposizione lunga) di un solo parlante: si taglia alla
punteggiatura forte, a una pausa lunga, al cambio di parlante, e le frasi troppo lunghe si
spezzano alla virgola più vicina a metà.
"""
from __future__ import annotations

import re

END_PUNCT = re.compile(r"[.?!…。？！]$")
SOFT_PUNCT = re.compile(r"[,;:]$")
MAX_WORDS = 32
MIN_WORDS = 3
PAUSE_SPLIT = 0.9
# un'affermazione unita dai frammenti non supera questi limiti
MAX_JOINED_WORDS = 48
MAX_JOINED_SECONDS = 20.0
JOIN_GAP = 1.2
# parole con cui un frammento continua la frase prima anche se Whisper ci ha messo un punto:
# scopo, causa, relativa, complemento («… dai frigoriferi. Per riparare …» è una frase sola)
CONTINUES = {
    "en": {"to", "because", "which", "who", "whom", "whose", "for", "with", "without", "in", "of",
           "from", "than", "as", "since", "while", "whereas", "by", "through", "after", "before", "until",
           "unless", "although", "though", "so", "therefore", "thus", "including", "like", "despite", "against"},
    "it": {"per", "perché", "poiché", "che", "cui", "il", "con", "senza", "di", "da", "in", "su", "come",
           "mentre", "dopo", "prima", "finché", "anche", "quindi", "dunque", "contro", "nonostante"},
}

# congiunzioni con cui comincia un frammento corto che si regge sulla frase dopo
LEADS = {"and", "but", "or", "e", "ma", "o"}


def _first(words: list[dict]) -> str:
    return re.sub(r"[^\w']", "", words[0]["w"]).lower() if words else ""


def continues(prev: list[dict], nxt: list[dict], language: str | None = None) -> bool:
    """`nxt` è il seguito della stessa frase di `prev` (stesso parlante, pausa breve)?"""
    if not prev or not nxt or prev[-1].get("spk") != nxt[0].get("spk"):
        return False
    if nxt[0]["s"] - prev[-1]["e"] > JOIN_GAP:
        return False
    if len(prev) + len(nxt) > MAX_JOINED_WORDS or nxt[-1]["e"] - prev[0]["s"] > MAX_JOINED_SECONDS:
        return False
    if not END_PUNCT.search(prev[-1]["w"]):
        return True
    words = CONTINUES.get((language or "en")[:2], CONTINUES["en"])
    # un frammento corto che comincia da complemento o congiunzione («From day one on.», «And it is
    # the Kremlin.») non sta in piedi da solo: si unisce a quello che segue
    if len(prev) <= 5 and _first(prev) in words | LEADS:
        return True
    if len(nxt) <= 5 and END_PUNCT.search(nxt[-1]["w"]):
        return False
    return _first(nxt) in words


def split(words: list[dict], language: str | None = None) -> list[list[dict]]:
    """`words`: parole in ordine di tempo, ognuna con "w", "s", "e" e "spk"."""
    out: list[list[dict]] = []
    cur: list[dict] = []
    for i, w in enumerate(words):
        if cur:
            gap = w["s"] - cur[-1]["e"]
            if gap > PAUSE_SPLIT or w.get("spk") != cur[-1].get("spk"):
                out.append(cur)
                cur = []
        cur.append(w)
        if END_PUNCT.search(w["w"]):
            out.append(cur)
            cur = []
        elif len(cur) >= MAX_WORDS:
            # si spezza alla virgola più vicina alla metà, altrimenti qui
            soft = [k for k, x in enumerate(cur[:-1]) if SOFT_PUNCT.search(x["w"])]
            if soft:
                k = min(soft, key=lambda k: abs(k - len(cur) / 2))
                out.append(cur[:k + 1])
                cur = cur[k + 1:]
            else:
                out.append(cur)
                cur = []
    if cur:
        out.append(cur)
    # frasi troppo corte («Yes.», «Okay.») si attaccano alla successiva dello stesso parlante
    merged: list[list[dict]] = []
    # e i frammenti che continuano la frase prima (scopo, causa, complemento) si riuniscono
    for c in out:
        short = merged and len(merged[-1]) < MIN_WORDS and merged[-1][-1].get("spk") == c[0].get("spk") \
            and c[0]["s"] - merged[-1][-1]["e"] < PAUSE_SPLIT
        if short or (merged and continues(merged[-1], c, language)):
            merged[-1] = merged[-1] + c
        else:
            merged.append(c)
    return merged


def text_of(words: list[dict]) -> str:
    t = " ".join(w["w"] for w in words)
    return re.sub(r"\s+([,.;:?!])", r"\1", t).strip()
