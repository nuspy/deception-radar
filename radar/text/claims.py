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


def split(words: list[dict]) -> list[list[dict]]:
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
    for c in out:
        if merged and len(merged[-1]) < MIN_WORDS and merged[-1][-1].get("spk") == c[0].get("spk") \
                and c[0]["s"] - merged[-1][-1]["e"] < PAUSE_SPLIT:
            merged[-1] = merged[-1] + c
        else:
            merged.append(c)
    return merged


def text_of(words: list[dict]) -> str:
    t = " ".join(w["w"] for w in words)
    return re.sub(r"\s+([,.;:?!])", r"\1", t).strip()
