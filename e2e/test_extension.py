"""Prova dell'estensione: caricata in Chromium, su una chiamata finta servita dal radar.

Verifica il percorso del video: lo script nella pagina trova le miniature, quella scelta va ad
Argus via WebRTC (tramite il service worker, come dal pannello laterale), il motore riceve i
fotogrammi e la sessione si chiude. L'audio della scheda (tabCapture) vuole un clic dell'utente
sull'icona dell'estensione e qui non si può automatizzare.

    python e2e/test_extension.py
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "connectors" / "extension"
BASE = "http://127.0.0.1:7340"


def main() -> int:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as prof:
        ctx = pw.chromium.launch_persistent_context(prof, headless=False, args=[
            f"--disable-extensions-except={EXT}", f"--load-extension={EXT}", "--autoplay-policy=no-user-gesture-required"])
        sw = ctx.service_workers[0] if ctx.service_workers else ctx.wait_for_event("serviceworker", timeout=15000)
        page = ctx.new_page()
        page.goto(BASE + "/fakecall/")
        page.wait_for_timeout(3000)
        marker = page.evaluate("() => document.documentElement.dataset.argusExtension || null")
        print("script dell'estensione nella pagina:", marker)
        if not marker:
            ext_id = sw.url.split("/")[2]
            print("estensione", ext_id, "pagina", page.url)
        tab = sw.evaluate("async () => (await chrome.tabs.query({url: 'http://127.0.0.1/fakecall/*'}))[0].id")
        tiles = sw.evaluate(f"async () => await chrome.tabs.sendMessage({tab}, {{type: 'tiles'}})")
        print("miniature:", [(t["name"], t["w"], t["h"]) for t in tiles["tiles"]])
        assert len(tiles["tiles"]) == 2, "due miniature attese"
        first = tiles["tiles"][0]
        res = sw.evaluate(f"async () => await chrome.tabs.sendMessage({tab}, {{type: 'start', id: {first['id']!r}, name: {first['name']!r}}})")
        assert "session" in res, res
        sid = res["session"]
        print("sessione:", sid)
        time.sleep(20)
        page.screenshot(path=str(ROOT / "e2e" / "results" / "extension_fakecall.png"))
        tl = requests.get(f"{BASE}/api/sessions/{sid}/timeline", timeout=60).json()
        n = len(tl["frames"]["t"])
        print("fotogrammi con volto ricevuti:", n)
        # come il bottone Stop del pannello: si chiude il video nella pagina e la sessione nel motore
        sw.evaluate(f"async () => await chrome.tabs.sendMessage({tab}, {{type: 'stop'}})")
        requests.post(f"{BASE}/api/sessions/{sid}/stop", timeout=10)
        ctx.close()
    assert n > 100, "troppi pochi fotogrammi dall'estensione"
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
