"""Ricerca e lettura delle pagine per la strada diretta del riscontro."""
from __future__ import annotations

import logging
import re

import requests
from lxml import html as lhtml

from . import firecrawl_ctl as fc

log = logging.getLogger("radar.search")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


def duckduckgo(query: str, n: int = 8) -> list[dict]:
    from ddgs import DDGS
    out = []
    for r in DDGS().text(query, max_results=n) or []:
        out.append({"title": r.get("title", ""), "url": r.get("href") or r.get("url", ""),
                    "snippet": r.get("body", "")})
    return out


def firecrawl_search(query: str, n: int = 8) -> list[dict]:
    url = fc._cfg()["url"].rstrip("/")
    fc.touch()
    r = requests.post(url + "/v1/search", json={"query": query, "limit": n}, timeout=120)
    r.raise_for_status()
    data = r.json().get("data") or []
    return [{"title": d.get("title", ""), "url": d.get("url", ""), "snippet": d.get("description", "")} for d in data]


def plain_read(url: str, timeout: float = 20) -> str:
    r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "en,it;q=0.8"}, timeout=timeout)
    r.raise_for_status()
    ct = r.headers.get("content-type", "")
    if "html" not in ct and "text" not in ct:
        return ""
    doc = lhtml.fromstring(r.content)
    for bad in doc.xpath("//script|//style|//nav|//footer|//header|//aside|//form|//noscript"):
        bad.drop_tree()
    paras = [re.sub(r"\s+", " ", p.text_content()).strip() for p in doc.xpath("//p|//li|//h1|//h2|//h3|//td")]
    return "\n".join(p for p in paras if len(p) > 40)


def firecrawl_read(url: str) -> str:
    base = fc._cfg()["url"].rstrip("/")
    fc.touch()
    r = requests.post(base + "/v1/scrape", json={"url": url, "formats": ["markdown"], "onlyMainContent": True},
                      timeout=180)
    r.raise_for_status()
    return ((r.json().get("data") or {}).get("markdown") or "")


def meta_of(url: str, text: str, title: str) -> dict:
    """Editore e data, quando si riesce a capirli."""
    m = re.match(r"https?://(?:www\.)?([^/]+)", url or "")
    date = None
    d = re.search(r"\b(19|20)\d{2}-\d{2}-\d{2}\b", text[:4000])
    if d:
        date = d.group(0)
    else:
        d = re.search(r"\b(January|February|March|April|May|June|July|August|September|October|November|December)"
                      r" \d{1,2}, (19|20)\d{2}\b", text[:4000])
        if d:
            date = d.group(0)
    return {"publisher": m.group(1) if m else "", "date": date, "title": title}


def best_excerpts(text: str, claim: str, k: int = 3, width: int = 420) -> list[str]:
    """I paragrafi che condividono più parole con l'affermazione."""
    words = {w for w in re.findall(r"[a-zA-Zàèéìòù0-9]{4,}", claim.lower())}
    if not words or not text:
        return []
    scored = []
    for para in re.split(r"\n+", text):
        p = para.strip()
        if len(p) < 50:
            continue
        pw = set(re.findall(r"[a-zA-Zàèéìòù0-9]{4,}", p.lower()))
        s = len(words & pw)
        if s:
            scored.append((s, p[:width]))
    scored.sort(key=lambda x: -x[0])
    return [p for _, p in scored[:k]]
