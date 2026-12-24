"""Prove di Deception Radar dalla GUI, sull'applicazione realmente avviata.

    python e2e/run_gui_tests.py [--only T03,T07] [--skip-slow]

- Usa il radar acceso su 127.0.0.1:7340 (se è spento lo avvia e lo lascia acceso: serve anche
  alla pagina di revisione).
- Ogni prova agisce sui comandi veri della GUI (campi, bottoni, menu) in sequenza, nella stessa
  istanza, e per ogni azione controlla che la chiamata arrivata al motore porti i parametri
  impostati nella GUI (`/api/_calls`). Se non corrispondono la prova fallisce anche se il
  risultato sembra giusto.
- Gli errori vanno in `e2e/results/<giro>/errors.md`; a fine giro si apre la pagina di revisione
  (`/review/<giro>`), con per ogni prova cosa è stato fatto, cosa guardare, il risultato e una
  casella per le note: «Pubblica» scrive `review.md` con le sole prove segnalate.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import webbrowser
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
BASE = "http://127.0.0.1:7340"
TESTDATA = ROOT / "testdata"
PY = ROOT / ".venv" / "Scripts" / "python.exe"


class Fail(AssertionError):
    pass


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise Fail(msg)


class Run:
    def __init__(self) -> None:
        self.id = time.strftime("%Y%m%d-%H%M%S")
        self.dir = ROOT / "e2e" / "results" / self.id
        self.dir.mkdir(parents=True)
        self.items: list[dict] = []
        self.state: dict = {}

    def calls(self, since: float) -> list[dict]:
        return requests.get(f"{BASE}/api/_calls", params={"since": since}, timeout=10).json()

    def find_call(self, since: float, method: str, path_part: str, timeout: float = 10) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            for c in self.calls(since):
                if c["method"] == method and path_part in c["path"]:
                    return c
            time.sleep(0.3)
        raise Fail(f"la GUI non ha chiamato {method} {path_part}")

    def shot(self, page, name: str, full: bool = False) -> str:
        p = self.dir / f"{name}.png"
        page.screenshot(path=str(p), full_page=full)
        return p.name

    def wait_session(self, sid: str, timeout: float = 900, want: str = "done") -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            m = requests.get(f"{BASE}/api/sessions/{sid}", timeout=10).json()
            if m.get("status") == want and not m.get("running"):
                return m
            if m.get("status") == "error":
                raise Fail(f"analisi in errore: {m.get('error')}")
            time.sleep(2)
        raise Fail(f"la sessione {sid} non è arrivata a «{want}» in {timeout:.0f} s")

    def wait_job(self, sid: str, kind: str, since: float, timeout: float = 1800) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            for j in requests.get(f"{BASE}/api/sessions/{sid}/jobs", timeout=10).json():
                if j["kind"] == kind and j["created"] >= since - 1 and j["state"] in ("done", "error", "canceled"):
                    if j["state"] != "done":
                        raise Fail(f"lavoro {kind}: {j['state']} {j.get('error')}")
                    return j
            time.sleep(2)
        raise Fail(f"lavoro {kind} non finito in {timeout:.0f} s")


TESTS = []


def test(tid: str, title: str, what: str, look: str, slow: bool = False):
    def deco(fn):
        TESTS.append({"id": tid, "title": title, "what": what, "look": look, "fn": fn, "slow": slow})
        return fn
    return deco


# --- le prove ------------------------------------------------------------------

@test("T01", "Home page and engine", "Opened the GUI, read the engine state.",
      "Sources visible and readable; nothing cut off; disclaimer at the bottom.")
def t_home(run: Run, page, mob):
    page.goto(BASE + "/#/radar")
    page.wait_for_selector("text=What should Argus watch?")
    h = requests.get(BASE + "/api/health", timeout=10).json()
    check(h["whisper"]["available"], "Whisper non disponibile")
    check(page.locator(".disclaimer").inner_text().find("must not be considered evidence") >= 0, "avviso assente")
    mob.goto(BASE + "/#/radar")
    mob.wait_for_selector("text=What should Argus watch?")
    return {"images": [run.shot(page, "T01_home"), run.shot(mob, "T01_home_mobile", True)],
            "details": f"GPU {h['gpu']}, Whisper {h['whisper']['model']}"}


@test("T02", "Video file from the GUI", "Chose testdata/clip60.mp4 in “Video file”; Argus analysed it.",
      "The console shows the face mesh on the video, the radar circle and the signals.")
def t_upload(run: Run, page, mob):
    page.goto(BASE + "/#/radar")
    t0 = time.time()
    page.locator("input[type=file]").first.set_input_files(str(TESTDATA / "clip60.mp4"))
    up = run.find_call(t0, "PUT", "/api/upload", 60)
    check(up["query"].get("name") == "clip60.mp4", f"nome del file inviato: {up['query']}")
    cr = run.find_call(t0, "POST", "/api/sessions", 60)
    check(cr["body"]["kind"] == "file" and cr["body"]["path"].endswith("clip60.mp4"), f"corpo: {cr['body']}")
    check(cr["body"].get("mode") == "fast", f"modo: {cr['body'].get('mode')}")
    page.wait_for_url("**/#/s/*", timeout=60000)
    sid = page.url.split("#/s/")[1]
    run.state["sid"] = sid
    run.wait_session(sid, 900)
    page.reload()
    page.wait_for_selector(".panel .status")
    ev = requests.get(f"{BASE}/api/sessions/{sid}/timeline", timeout=60).json()
    subj = [c for c in ev["claims"] if c.get("role") == "subject" and c.get("verdict")]
    check(len(subj) >= 5, f"poche affermazioni con esito: {len(subj)}")
    check(len(ev["frames"]["t"]) > 300, "pochi fotogrammi con il soggetto")
    run.state["claims"] = ev["claims"]
    return {"images": [run.shot(page, "T02_console")], "details": f"session {sid}: {len(subj)} claims with a verdict"}


@test("T03", "Playback on a flagged claim", "Played the video from just before the first flagged claim.",
      "Verdict LIE or FABRICATED, red mesh on the face and in the circle, red bars in the voice wave, WHY text.")
def t_flagged(run: Run, page, mob):
    claims = run.state["claims"]
    fl = [c for c in claims if (c.get("verdict") or {}).get("label") in ("LIE", "FABRICATED")]
    check(len(fl) > 0, "nessuna frase segnalata nello spezzone")
    c = fl[0]
    page.evaluate(f"() => {{ const v = document.querySelector('video'); v.muted = true; v.currentTime = {c['end'] + 0.3}; v.play(); }}")
    page.wait_for_timeout(1200)
    page.evaluate("() => document.querySelector('video').pause()")
    page.wait_for_timeout(400)
    label = page.locator(".status .status-big").inner_text()
    check(label in ("LIE", "FABRICATED"), f"la scheda mostra «{label}»")
    return {"images": [run.shot(page, "T03_flagged")], "details": f"claim at {c['start']:.1f}s: {c['text']}"}


@test("T04", "Evidence index: replay, judgement, note", "Opened the first flagged claim, pressed Replay, “I agree”, wrote a note.",
      "The detail card lists the signals with measured value, baseline and weight.")
def t_evidence(run: Run, page, mob):
    sid = run.state["sid"]
    page.get_by_role("tab", name="Evidence index").click()
    first = page.locator(".ev .ev-head").first
    first.click()
    t0 = time.time()
    page.get_by_role("button", name="Replay from").first.click()
    page.wait_for_timeout(800)
    tv = page.evaluate("() => document.querySelector('video').currentTime")
    page.get_by_role("button", name="I agree").first.click()
    call = run.find_call(t0, "PATCH", f"/api/sessions/{sid}/claims/")
    check(call["body"] == {"judgement": "confirm"}, f"corpo del giudizio: {call['body']}")
    note = "E2E note: check the brows at the end of the sentence."
    page.locator("textarea[id^=note-]").first.fill(note)
    t1 = time.time()
    page.locator("textarea[id^=note-]").first.blur()
    call2 = run.find_call(t1, "PATCH", f"/api/sessions/{sid}/claims/")
    check(call2["body"] == {"note": note}, f"corpo della nota: {call2['body']}")
    img = run.shot(page, "T04_evidence", True)
    return {"images": [img], "details": f"video moved to {tv:.1f}s; judgement and note saved"}


@test("T05", "Transcript click", "Clicked a red sentence in the transcript.",
      "The video jumps a few seconds before the sentence.")
def t_transcript(run: Run, page, mob):
    page.get_by_role("tab", name="Transcript").click()
    red = page.locator(".tc.lie, .tc.fab").first
    check(red.count() > 0, "nessuna frase rossa nella trascrizione")
    text = red.inner_text().strip()
    red.click()
    page.wait_for_timeout(700)
    tv = page.evaluate("() => document.querySelector('video').currentTime")
    c = next(x for x in run.state["claims"] if x["text"].strip() == text)
    check(abs(tv - max(0, c["start"] - 3)) < 1.6, f"video a {tv:.1f}s, atteso ~{max(0, c['start'] - 3):.1f}s")
    return {"images": [run.shot(page, "T05_transcript")], "details": f"“{text[:60]}” → {tv:.1f}s"}


@test("T06", "Processes", "Opened the Processes tab.", "The list of analysis stages and models is readable.")
def t_processes(run: Run, page, mob):
    page.get_by_role("tab", name="Processes").click()
    check(page.locator(".proc").count() >= 10, "elenco dei processi incompleto")
    return {"images": [run.shot(page, "T06_processes")]}


@test("T07", "HTML page from the GUI", "Pressed “Create html page” in Verify & export.",
      "The page opens from disk; red sentences replay the video; detail card under the video.", slow=True)
def t_html(run: Run, page, mob):
    sid = run.state["sid"]
    page.get_by_role("tab", name="Verify & export").click()
    t0 = time.time()
    page.get_by_role("button", name="Create html page").click()
    call = run.find_call(t0, "POST", f"/api/sessions/{sid}/exports")
    check(call["body"] == {"kind": "html"}, f"corpo: {call['body']}")
    job = run.wait_job(sid, "export-html", t0, 300)
    path = Path(job["result"]["path"])
    check(path.is_file(), "report.html mancante")
    rp = page.context.new_page()
    rp.goto(path.as_uri())
    rp.wait_for_selector(".tc")
    rp.locator(".tc.lie, .tc.fab").first.click()
    rp.wait_for_timeout(1500)
    check(rp.locator("section[aria-label='Selected claim']").count() == 1, "scheda della frase non aperta")
    img = run.shot(rp, "T07_report")
    rp.close()
    return {"images": [img], "details": str(path), "link": path.as_uri()}


@test("T08", "Side-by-side video from the GUI", "Pressed “Create side-by-side video”.",
      "The frames: original left with mesh, analysis right, disclaimer at the bottom; audio in sync.", slow=True)
def t_video(run: Run, page, mob):
    sid = run.state["sid"]
    t0 = time.time()
    page.get_by_role("button", name="Create side-by-side video").click()
    call = run.find_call(t0, "POST", f"/api/sessions/{sid}/exports")
    check(call["body"] == {"kind": "video"}, f"corpo: {call['body']}")
    job = run.wait_job(sid, "export-video", t0, 1200)
    out = Path(job["result"]["path"])
    imgs = []
    fl = [c for c in run.state["claims"] if (c.get("verdict") or {}).get("label") in ("LIE", "FABRICATED")]
    for k, t in enumerate([5.0] + [c["end"] + 0.5 for c in fl[:2]]):
        p = run.dir / f"T08_frame{k}.jpg"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", str(out), "-frames:v", "1", str(p)])
        imgs.append(p.name)
    shutil.copyfile(out, run.dir / "T08_side_by_side.mp4")
    return {"images": imgs, "video": "T08_side_by_side.mp4", "details": f"{out.name}, {out.stat().st_size / 1e6:.1f} MB"}


@test("T09", "Clips video from the GUI", "Pressed “Create clips video”.",
      "A card before each flagged clip, then the clip with analysis; sources card at the end if verified.", slow=True)
def t_clips(run: Run, page, mob):
    sid = run.state["sid"]
    t0 = time.time()
    page.get_by_role("button", name="Create clips video").click()
    call = run.find_call(t0, "POST", f"/api/sessions/{sid}/exports")
    check(call["body"] == {"kind": "clips"}, f"corpo: {call['body']}")
    job = run.wait_job(sid, "export-clips", t0, 1200)
    out = Path(job["result"]["path"])
    p = run.dir / "T09_card.jpg"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "1", "-i", str(out), "-frames:v", "1", str(p)])
    shutil.copyfile(out, run.dir / "T09_clips.mp4")
    return {"images": [p.name], "video": "T09_clips.mp4", "details": out.name}


@test("T10", "Settings: thresholds", "Moved the “LIE verdict” slider to 80% and saved.",
      "Settings page readable on desktop and phone.")
def t_settings(run: Run, page, mob):
    page.goto(BASE + "/#/settings/general")
    sl = page.locator("#lt")
    sl.wait_for()
    old = requests.get(BASE + "/api/settings", timeout=10).json()["lie_threshold"]
    sl.fill("0.8")
    t0 = time.time()
    page.get_by_role("button", name="Save settings").click()
    call = run.find_call(t0, "PUT", "/api/settings")
    check(abs(call["body"]["lie_threshold"] - 0.8) < 1e-6, f"soglia inviata: {call['body']['lie_threshold']}")
    img = run.shot(page, "T10_settings")
    requests.put(BASE + "/api/settings", json={"lie_threshold": old}, timeout=10)
    mob.goto(BASE + "/#/settings/general")
    mob.wait_for_selector("#lt")
    return {"images": [img, run.shot(mob, "T10_settings_mobile", True)], "details": f"restored to {old}"}


@test("T11", "Routing: a function through an agent", "Set “Language cues” to “Through an agent” with TaDaMoo and saved; then restored.",
      "The routing page shows each function, its route and reasoning level.")
def t_routing(run: Run, page, mob):
    before = requests.get(BASE + "/api/routing", timeout=10).json()["functions"]["linguaggio"]
    page.goto(BASE + "/#/settings/routing")
    sel = page.get_by_label("Language cues route")
    sel.wait_for()
    sel.select_option("harness")
    page.get_by_label("Language cues harness").select_option("tadamoo-a2a")
    t0 = time.time()
    page.get_by_role("button", name="Save routing").click()
    call = run.find_call(t0, "PUT", "/api/routing")
    f = call["body"]["functions"]["linguaggio"]
    check(f["mode"] == "harness" and f["harness"] == "tadamoo-a2a", f"strada inviata: {f}")
    img = run.shot(page, "T11_routing", True)
    requests.put(BASE + "/api/routing", json={"functions": {"linguaggio": before}}, timeout=10)
    return {"images": [img], "details": "restored to " + json.dumps(before)}


@test("T12", "Change of subject", "Chose another person in the Subject menu (if more than one).",
      "The session is re-analysed; verdicts refer to the chosen person.")
def t_subject(run: Run, page, mob):
    sid = run.state["sid"]
    page.goto(BASE + f"/#/s/{sid}")
    page.wait_for_selector(".panel .status")
    sel = page.get_by_label("Subject")
    if sel.count() == 0:
        return {"details": "only one person in the clip: nothing to choose", "images": []}
    opts = sel.locator("option").all()
    target = opts[-1].get_attribute("value")
    t0 = time.time()
    sel.select_option(target)
    call = run.find_call(t0, "POST", f"/api/sessions/{sid}/subject")
    check(str(call["body"]["person"]) == str(target), f"persona inviata: {call['body']}")
    run.wait_job(sid, "reanalyze", t0, 300)
    # si torna al soggetto automatico per le prove seguenti
    t1 = time.time()
    page.get_by_label("Subject").select_option("auto")
    run.wait_job(sid, "reanalyze", t1, 300)
    return {"images": [run.shot(page, "T12_subject")], "details": f"person {target}, then automatic"}


@test("T13", "Live webcam from the GUI", "Chrome with a fake camera and microphone (40 s of an interview); pressed “Start live analysis”, waited 30 s, pressed Stop.",
      "Live console: mesh follows the face, ANALYSING card changes, verdicts appear; the session is saved.", slow=True)
def t_webcam(run: Run, page, mob, cam_page=None):
    p = cam_page
    p.goto(BASE + "/#/radar")
    t0 = time.time()
    p.get_by_role("button", name="Start live analysis").click()
    offer = run.find_call(t0, "POST", "/api/live/offer", 30)
    check(offer["body"]["source"] == "webcam" and "sdp" in offer["body"], f"offerta: {list(offer['body'])}")
    p.wait_for_url("**/#/s/*", timeout=30000)
    sid = p.url.split("#/s/")[1]
    # cadenza a connessione avviata (l'avvio di WebRTC prende qualche secondo): tra il 10° e il 30° secondo
    p.wait_for_timeout(10000)
    n10 = requests.get(f"{BASE}/api/sessions/{sid}/timeline", timeout=60).json()["frames"].get("total", 0)
    p.wait_for_timeout(20000)
    img = run.shot(p, "T13_live")
    tl = requests.get(f"{BASE}/api/sessions/{sid}/timeline", timeout=60).json()
    total = tl["frames"].get("total", 0)
    rate = (total - n10) / 20.0
    # la webcam finta va a 24 fotogrammi al secondo
    check(rate >= 20, f"cadenza dal vivo {rate:.1f} fotogrammi al secondo (attesi ~24)")
    check(len(tl["frames"]["t"]) > 100, f"pochi fotogrammi con il volto: {len(tl['frames']['t'])}")
    t1 = time.time()
    p.get_by_role("button", name="Stop").click()
    run.find_call(t1, "POST", f"/api/sessions/{sid}/stop")
    m = run.wait_session(sid, 300)
    tl = requests.get(f"{BASE}/api/sessions/{sid}/timeline", timeout=60).json()
    n = len([c for c in tl["claims"] if c.get("verdict")])
    check(n >= 2, f"poche affermazioni con esito dal vivo: {n}")
    return {"images": [img], "details": f"session {sid}: {rate:.1f} fps once connected, {tl['frames'].get('total')} frames received, "
                                         f"{len(tl['frames']['t'])} with the face, {n} verdicts, {m.get('duration', 0):.0f} s"}


@test("T14", "App window with its own audio", "Opened a player window (ffplay) with the clip; in the GUI chose it under “App window”; 25 s; Stop.",
      "Thumbnails of the window in the console, verdicts from the window's audio.", slow=True)
def t_window(run: Run, page, mob):
    play = subprocess.Popen(["ffplay", "-loglevel", "error", "-volume", "8", "-window_title", "E2E player", "-x", "854", "-y", "480",
                             str(TESTDATA / "clip60.mp4")])
    try:
        time.sleep(3)
        page.goto(BASE + "/#/radar")
        page.get_by_role("button", name="Choose a window").click()
        btn = page.locator(".win-item", has_text="E2E player").first
        btn.wait_for(timeout=10000)
        t0 = time.time()
        btn.click()
        call = run.find_call(t0, "POST", "/api/sessions", 20)
        # ffplay può partire da un lanciatore (scoop): la finestra è di un processo figlio
        import psutil
        try:
            family = {play.pid} | {c.pid for c in psutil.Process(play.pid).children(recursive=True)}
        except psutil.Error:
            family = {play.pid}
        check(call["body"]["kind"] == "window" and call["body"]["pid"] in family and call["body"]["audio"] is True
              and call["body"]["title"] == "E2E player", f"corpo: {call['body']} (processi del player: {family})")
        page.wait_for_url("**/#/s/*", timeout=20000)
        sid = page.url.split("#/s/")[1]
        page.wait_for_timeout(25000)
        img = run.shot(page, "T14_window")
        t1 = time.time()
        page.get_by_role("button", name="Stop").click()
        run.find_call(t1, "POST", f"/api/sessions/{sid}/stop")
        run.wait_session(sid, 300)
        tl = requests.get(f"{BASE}/api/sessions/{sid}/timeline", timeout=60).json()
        check(len(tl["frames"]["t"]) > 100, f"pochi fotogrammi della finestra: {len(tl['frames']['t'])}")
        check(len(tl["words"]) > 10, f"poche parole dall'audio dell'app: {len(tl['words'])}")
        return {"images": [img], "details": f"{len(tl['frames']['t'])} frames, {len(tl['words'])} words"}
    finally:
        play.kill()


@test("T15", "Argus Lite (phone page) in the browser", "Opened /m/ with a fake camera, “Start Argus Lite”, fed 3 sentences to the speech bridge, Stop.",
      "Phone layout: console with mesh and verdicts computed on the device; evidence list after Stop.", slow=True)
def t_lite(run: Run, page, mob, cam_page=None):
    p = cam_page
    p.set_viewport_size({"width": 390, "height": 844})
    p.goto(BASE + "/m/mobile.html")
    p.get_by_role("button", name="Start Argus Lite").click()
    p.wait_for_selector("text=Argus Lite · on this phone", timeout=60000)
    for k, s in enumerate(["I founded this company when I was nineteen years old",
                           "I think I probably spent months just sitting on the floor here",
                           "Every test we offer can run on our own devices"]):
        p.wait_for_timeout(7000)
        p.evaluate(f"() => window.argusSpeech.final({json.dumps(s)})")
    p.wait_for_timeout(6000)
    img = run.shot(p, "T15_lite_live")
    p.get_by_role("button", name="Stop").click()
    p.wait_for_timeout(1500)
    n = p.evaluate("() => document.querySelectorAll('.ev').length")
    img2 = run.shot(p, "T15_lite_done", True)
    p.set_viewport_size({"width": 1440, "height": 900})
    return {"images": [img, img2], "details": f"{n} claims in the on-device evidence list"}


@test("T16", "Other reports from the GUI", "Pressed “Find other reports” (route from Settings: TaDaMoo via A2A).",
      "Each flagged claim gets neutral references (“See also: …”); the index of the claims does not change.", slow=True)
def t_factcheck(run: Run, page, mob):
    sid = run.state["sid"]
    page.goto(BASE + f"/#/s/{sid}")
    page.get_by_role("tab", name="Verify & export").click()
    before = {c["id"]: (c.get("verdict") or {}).get("p") for c in requests.get(f"{BASE}/api/sessions/{sid}/timeline", timeout=60).json()["claims"]}
    page.get_by_label("Claims to verify").select_option("flagged")
    t0 = time.time()
    page.get_by_role("button", name="Find other reports").click()
    call = run.find_call(t0, "POST", f"/api/sessions/{sid}/factcheck")
    check(call["body"] == {"scope": "flagged"}, f"corpo: {call['body']}")
    job = run.wait_job(sid, "factcheck", t0, 3600)
    res = job["result"] or {}
    after = {c["id"]: (c.get("verdict") or {}).get("p") for c in requests.get(f"{BASE}/api/sessions/{sid}/timeline", timeout=60).json()["claims"]}
    check(before == after, "le altre notizie hanno cambiato l'indice di qualche frase")
    page.reload()
    page.get_by_role("tab", name="Evidence index").click()
    page.locator(".ev .ev-head").first.click()
    page.wait_for_timeout(600)
    return {"images": [run.shot(page, "T16_factcheck", True)], "details": json.dumps(res)}


@test("T17", "Human rating sliders", "In the evidence index ticked “Knowing lie”, moved it to 80, ticked “Not informed” at 50.",
      "The five sliders are readable on desktop and phone; values stay after reload.")
def t_human(run: Run, page, mob):
    sid = run.state["sid"]
    page.goto(BASE + f"/#/s/{sid}")
    page.reload()
    page.wait_for_selector(".panel .status")
    page.get_by_role("tab", name="Evidence index").click()
    head = page.locator(".ev .ev-head").first
    if head.get_attribute("aria-expanded") != "true":
        head.click()
    t0 = time.time()
    page.get_by_label("Rate “Knowing lie”").first.check()
    c1 = run.find_call(t0, "PATCH", f"/api/sessions/{sid}/claims/")
    check(c1["body"]["human"]["lie"] == 50, f"primo valore: {c1['body']}")
    t1 = time.time()
    sl = page.get_by_label("Knowing lie, 0 to 100").first
    sl.fill("80")
    sl.dispatch_event("pointerup")
    c2 = run.find_call(t1, "PATCH", f"/api/sessions/{sid}/claims/")
    check(c2["body"]["human"]["lie"] == 80, f"secondo valore: {c2['body']}")
    t2 = time.time()
    page.get_by_label("Rate “Not informed”").first.check()
    c3 = run.find_call(t2, "PATCH", f"/api/sessions/{sid}/claims/")
    check(c3["body"]["human"]["uninformed"] == 50 and c3["body"]["human"]["lie"] == 80, f"terzo: {c3['body']}")
    img = run.shot(page, "T17_human", True)
    page.reload()
    page.get_by_role("tab", name="Evidence index").click()
    head = page.locator(".ev .ev-head").first
    if head.get_attribute("aria-expanded") != "true":
        head.click()
    val = page.get_by_label("Knowing lie, 0 to 100").first.input_value()
    check(val == "80", f"dopo il ricaricamento: {val}")
    return {"images": [img]}


@test("T18", "Person profile from the console", "Chose “New profile from this person…”, named it “E2E Holmes”, then opened People.",
      "The People page lists the profile with its videos and the personal-weights state.")
def t_profile(run: Run, page, mob):
    sid = run.state["sid"]
    page.goto(BASE + f"/#/s/{sid}")
    page.wait_for_selector(".panel .status")
    page.get_by_label("Person profile").select_option("__new")
    page.get_by_label("Profile name").fill("E2E Holmes")
    t0 = time.time()
    page.get_by_role("button", name="Create").click()
    call = run.find_call(t0, "POST", "/api/profiles")
    check(call["body"] == {"name": "E2E Holmes", "session": sid}, f"corpo: {call['body']}")
    run.wait_job(sid, "reanalyze", t0, 300)
    m = requests.get(f"{BASE}/api/sessions/{sid}", timeout=10).json()
    check(bool(m.get("profile")), "la sessione non risulta collegata al profilo")
    page.goto(BASE + "/#/people")
    page.get_by_text("E2E Holmes").first.click()
    page.wait_for_selector("text=Personal weights")
    img = run.shot(page, "T18_profile", True)
    run.state["profile"] = m["profile"]
    return {"images": [img], "details": f"profile {m['profile']}"}


@test("T19", "Browser extension on a call page", "Loaded the extension in Chromium, opened the test call page, sent the first participant's tile to Argus for 20 s.",
      "The tile has the cyan ARGUS frame; the session receives the participant's video.", slow=True)
def t_extension(run: Run, page, mob):
    r = subprocess.run([str(PY), str(ROOT / "e2e" / "test_extension.py")], capture_output=True, text=True, timeout=300)
    out = (r.stdout or "") + (r.stderr or "")[-1500:]
    check(r.returncode == 0 and "OK" in r.stdout, out[-800:])
    shot = ROOT / "e2e" / "results" / "extension_fakecall.png"
    imgs = []
    if shot.is_file():
        shutil.copyfile(shot, run.dir / "T19_extension.png")
        imgs.append("T19_extension.png")
    return {"images": imgs, "details": r.stdout.strip()[-400:]}


@test("T20", "Content plausibility from the GUI", "Pressed “Check content plausibility” (LLM reasoning only, no news).",
      "Each claim shows “Content plausibility n/100 · not in index” with reasoning and assumptions; the index does not change.", slow=True)
def t_plausibility(run: Run, page, mob):
    sid = run.state["sid"]
    before = {c["id"]: (c.get("verdict") or {}).get("p") for c in requests.get(f"{BASE}/api/sessions/{sid}/timeline", timeout=60).json()["claims"]}
    page.goto(BASE + f"/#/s/{sid}")
    page.reload()
    page.get_by_role("tab", name="Verify & export").click()
    t0 = time.time()
    page.get_by_role("button", name="Check content plausibility").click()
    call = run.find_call(t0, "POST", f"/api/sessions/{sid}/plausibility")
    check(call["body"] == {"scope": "all"}, f"corpo: {call['body']}")
    job = run.wait_job(sid, "plausibility", t0, 3600)
    tl = requests.get(f"{BASE}/api/sessions/{sid}/timeline", timeout=60).json()
    after = {c["id"]: (c.get("verdict") or {}).get("p") for c in tl["claims"]}
    check(before == after, "la plausibilità ha cambiato l'indice di qualche frase")
    n = sum(1 for c in tl["claims"] if (c.get("llm") or {}).get("plausibility") is not None)
    check(n > 0, "nessuna frase con la plausibilità")
    page.reload()
    page.get_by_role("tab", name="Evidence index").click()
    head = page.locator(".ev .ev-head").first
    if head.get_attribute("aria-expanded") != "true":
        head.click()
    return {"images": [run.shot(page, "T20_plausibility", True)], "details": f"{n} claims with plausibility; {job['result']}"}


@test("T22", "Phone page: a link analysed on the PC", "On the phone page (/m/) typed a video link in “Link” and pressed “Analyse the link”.",
      "The phone opens the analysis on the PC: same console, phone layout.", slow=True)
def t_phone_link(run: Run, page, mob):
    sid = run.state["sid"]
    link = f"{BASE}/api/sessions/{sid}/media"  # un link diretto a un video: yt-dlp lo scarica come un post
    mob.goto(BASE + "/m/mobile.html")
    mob.get_by_label("Link").fill(link)
    t0 = time.time()
    mob.get_by_role("button", name="Analyse the link").click()
    cr = run.find_call(t0, "POST", "/api/sessions", 30)
    check(cr["body"] == {"kind": "url", "url": link}, f"corpo: {cr['body']}")
    mob.wait_for_url("**/#/s/*", timeout=60000)
    new = mob.url.split("#/s/")[1]
    meta = run.wait_session(new, 900)
    check((meta.get("source") or {}).get("kind") == "url", f"sorgente: {meta.get('source')}")
    mob.reload()
    mob.wait_for_selector(".panel .status")
    return {"images": [run.shot(mob, "T22_phone_link", True)], "details": f"session {new}"}


@test("T23", "Phone page: a video uploaded to the PC", "On the phone page pressed “Choose a video on the phone” and picked testdata/clip60.mp4.",
      "Upload progress, then the analysis on the PC opens on the phone.", slow=True)
def t_phone_upload(run: Run, page, mob):
    mob.goto(BASE + "/m/mobile.html")
    t0 = time.time()
    mob.get_by_label("Video to analyse").set_input_files(str(TESTDATA / "clip60.mp4"))
    up = run.find_call(t0, "PUT", "/api/upload", 60)
    check(up["query"].get("name") == "clip60.mp4", f"nome del file: {up['query']}")
    cr = run.find_call(t0, "POST", "/api/sessions", 60)
    check(cr["body"]["kind"] == "file" and cr["body"]["path"].endswith("clip60.mp4"), f"corpo: {cr['body']}")
    mob.wait_for_url("**/#/s/*", timeout=60000)
    new = mob.url.split("#/s/")[1]
    run.wait_session(new, 900)
    mob.reload()
    mob.wait_for_selector(".panel .status")
    return {"images": [run.shot(mob, "T23_phone_upload", True)], "details": f"session {new}"}


@test("T28", "Lip reading models downloaded from the app", "On “Lip reading” (no model installed) left English and Italian ticked, accepted the authors' terms and pressed “Download from the authors”.",
      "The models come from their authors (GitHub, Hugging Face, Dropbox) with progress; afterwards the page offers lip reading.", slow=True)
def t_lip_download(run: Run, page, mob):
    if requests.get(f"{BASE}/api/lipreading", timeout=10).json()["installed"]:
        return {"details": "models already installed: skipped"}
    page.goto(BASE + "/#/lips")
    page.get_by_text("Download the lip reading models").wait_for()
    img = run.shot(page, "T28_download_offer", True)
    page.get_by_label("I accept the authors' terms").check()
    t0 = time.time()
    page.get_by_role("button", name=re.compile("Download from the authors")).click()
    call = run.find_call(t0, "POST", "/api/lipreading/install")
    check(call["body"].get("accept") is True and sorted(call["body"]["langs"]) == ["en", "it"], f"corpo: {call['body']}")
    deadline = time.time() + 3600
    while time.time() < deadline:
        inst = requests.get(f"{BASE}/api/lipreading", timeout=10).json()
        if not inst.get("installing"):
            break
        time.sleep(5)
    check(sorted(inst["installed"]) == ["en", "it"], f"installati: {sorted(inst['installed'])}")
    page.get_by_text("Read the lips in a new video").wait_for(timeout=30000)
    return {"images": [img, run.shot(page, "T28_after_download", True)], "details": f"installed {sorted(inst['installed'])}"}


@test("T24", "Lip reading from the GUI", "In “Verify & export” left the four lip reading uses ticked and pressed “Read lips”.",
      "Claims show “Lip reading · not in index” with LIPS and HEARD lines and how alike they are.", slow=True)
def t_lipreading(run: Run, page, mob):
    sid = run.state["sid"]
    if not requests.get(f"{BASE}/api/lipreading", timeout=10).json()["installed"]:
        return {"details": "no lip reading model installed: skipped"}
    page.goto(BASE + f"/#/s/{sid}")
    page.reload()
    page.get_by_role("tab", name="Verify & export").click()
    t0 = time.time()
    page.get_by_role("button", name="Read lips").click()
    call = run.find_call(t0, "POST", f"/api/sessions/{sid}/lipreading")
    check(sorted(call["body"].get("uses", [])) == ["offmic", "silent", "speaker", "voice"], f"corpo: {call['body']}")
    job = run.wait_job(sid, "lipreading", t0, 1800)
    tl = requests.get(f"{BASE}/api/sessions/{sid}/timeline", timeout=60).json()
    read = [c for c in tl["claims"] if c.get("lipread")]
    check(len(read) > 0, "nessuna frase letta dalle labbra")
    page.reload()
    page.get_by_role("tab", name="Evidence index").click()
    page.get_by_role("button", name="All claims").first.click()
    target = next(c for c in tl["claims"] if c.get("lipread"))
    page.locator(".ev .ev-head", has_text=target["text"][:30]).first.click()
    page.wait_for_selector("text=Lip reading · not in index")
    return {"images": [run.shot(page, "T24_lipreading", True)],
            "details": f"{len(read)} claims read; {job['result']}"}


@test("T25", "Lip reading page", "Opened “Lip reading”, chose the analysed video and the first person, pressed “Read lips”.",
      "A transcript from the lips, stretch by stretch, beside the video; a click replays the stretch.", slow=True)
def t_lipread_page(run: Run, page, mob):
    sid = run.state["sid"]
    if not requests.get(f"{BASE}/api/lipreading", timeout=10).json()["installed"]:
        return {"details": "no lip reading model installed: skipped"}
    page.goto(BASE + f"/#/lips/{sid}")
    page.wait_for_selector(".lips-person")
    page.locator(".lips-person").first.click()
    t0 = time.time()
    page.get_by_role("button", name="Read lips", exact=True).click()
    call = run.find_call(t0, "POST", f"/api/sessions/{sid}/lipread-person")
    check("person" in call["body"], f"corpo: {call['body']}")
    run.wait_job(sid, "lipread-person", t0, 1800)
    page.locator(".lips-seg").or_(page.get_by_text("No stretch where")).first.wait_for(timeout=60000)
    n = page.locator(".lips-seg").count()
    if n:
        page.locator(".lips-seg").first.click()
    img = run.shot(page, "T25_lips_page", True)
    mob.goto(BASE + f"/#/lips/{sid}")
    mob.wait_for_selector(".lips-person")
    return {"images": [img, run.shot(mob, "T25_lips_page_phone", True)], "details": f"{n} stretches read"}


@test("T26", "Lip reading only, new video (PC)", "On “Lip reading” pressed “Choose a video” and picked testdata/clip60.mp4: no deception analysis.",
      "Progress, then the person on screen the longest with a transcript from the lips; no verdicts anywhere.", slow=True)
def t_lips_only(run: Run, page, mob):
    if not requests.get(f"{BASE}/api/lipreading", timeout=10).json()["installed"]:
        return {"details": "no lip reading model installed: skipped"}
    page.goto(BASE + "/#/lips")
    t0 = time.time()
    page.get_by_label("Video for lip reading", exact=True).set_input_files(str(TESTDATA / "clip60.mp4"))
    run.find_call(t0, "PUT", "/api/upload", 60)
    cr = run.find_call(t0, "POST", "/api/lips", 60)
    check(cr["body"]["kind"] == "file" and cr["body"]["path"].endswith("clip60.mp4"), f"corpo: {cr['body']}")
    page.wait_for_url("**/#/lips/*", timeout=60000)
    sid = page.url.split("#/lips/")[1]
    run.wait_job(sid, "lips", t0, 1800)
    meta = requests.get(f"{BASE}/api/sessions/{sid}", timeout=10).json()
    check(meta["source"]["kind"] == "lips-file", f"tipo: {meta['source']}")
    check(not (requests.get(f"{BASE}/api/sessions/{sid}/timeline", timeout=60).json().get("claims")),
          "una sessione di sola lettura labiale non deve avere frasi giudicate")
    page.locator(".lips-seg").first.wait_for(timeout=60000)
    run.state["lips_sid"] = sid
    return {"images": [run.shot(page, "T26_lips_only", True)],
            "details": f"session {sid}: {page.locator('.lips-seg').count()} stretches"}


@test("T27", "Lip reading tab on the phone", "On the phone page opened the “Lip reading” tab and chose testdata/clip60.mp4 with “Choose a video”.",
      "The phone uploads the video, the PC reads the lips, and the phone opens the Lip reading page.", slow=True)
def t_lips_phone(run: Run, page, mob):
    if not requests.get(f"{BASE}/api/lipreading", timeout=10).json()["installed"]:
        return {"details": "no lip reading model installed: skipped"}
    mob.goto(BASE + "/m/mobile.html")
    mob.get_by_role("tab", name="Lip reading").click()
    img = run.shot(mob, "T27_phone_lips_tab", True)
    t0 = time.time()
    mob.get_by_label("Video for lip reading", exact=True).set_input_files(str(TESTDATA / "clip60.mp4"))
    cr = run.find_call(t0, "POST", "/api/lips", 120)
    check(cr["body"]["kind"] == "file", f"corpo: {cr['body']}")
    mob.wait_for_url("**/#/lips/*", timeout=60000)
    sid = mob.url.split("#/lips/")[1]
    run.wait_job(sid, "lips", t0, 1800)
    mob.locator(".lips-seg").first.wait_for(timeout=90000)
    return {"images": [img, run.shot(mob, "T27_phone_lips_result", True)], "details": f"session {sid}"}


@test("T21", "Speaking context chosen by hand", "In the evidence index opened the first claim and set “Speaking context” to “Reading a text”.",
      "The claim shows “Context: Reading a text · sensitivity ×1.6”; the session is rescored with that context.", slow=True)
def t_context(run: Run, page, mob):
    sid = run.state["sid"]
    page.goto(BASE + f"/#/s/{sid}")
    page.reload()
    page.wait_for_selector(".panel .status")
    page.get_by_role("tab", name="Evidence index").click()
    head = page.locator(".ev .ev-head").first
    if head.get_attribute("aria-expanded") != "true":
        head.click()
    t0 = time.time()
    page.get_by_label("Speaking context").first.select_option("reading")
    call = run.find_call(t0, "PATCH", f"/api/sessions/{sid}/claims/")
    check(call["body"] == {"context_set": "reading"}, f"corpo: {call['body']}")
    run.wait_job(sid, "reanalyze", t0, 600)
    target = int(call["path"].rstrip("/").split("/")[-1])
    tl = requests.get(f"{BASE}/api/sessions/{sid}/timeline", timeout=60).json()
    c = next(x for x in tl["claims"] if x["id"] == target)
    check((c.get("context") or {}).get("id") == "reading", f"contesto dopo il ricalcolo: {c.get('context')}")
    check(c.get("context_set") == "reading", "scelta manuale non salvata")
    page.wait_for_timeout(1500)
    head = page.locator(".ev .ev-head").first
    if head.get_attribute("aria-expanded") != "true":
        head.click()
    page.wait_for_selector("text=Context: Reading a text")
    img = run.shot(page, "T21_context", True)
    # si torna all'automatico, per non lasciare la sessione di prova cambiata
    t1 = time.time()
    page.get_by_label("Speaking context").first.select_option("")
    run.wait_job(sid, "reanalyze", t1, 600)
    return {"images": [img], "details": f"claim {target}"}


# --- pagina di revisione ------------------------------------------------------------

def review_page(run: Run) -> Path:
    rows = []
    for it in run.items:
        imgs = "".join(f'<a href="{html.escape(i)}" target="_blank"><img src="{html.escape(i)}" alt=""></a>' for i in it.get("images", []))
        vid = f'<video src="{html.escape(it["video"])}" controls preload="metadata"></video>' if it.get("video") else ""
        link = f'<p><a href="{html.escape(it["link"])}">Open the page</a> (local file)</p>' if it.get("link") else ""
        status = it["status"]
        rows.append(f"""
<section class="t {status}" data-id="{it['id']}" data-title="{html.escape(it['title'])}">
  <h2><span class="badge">{status.upper()}</span> {it['id']} · {html.escape(it['title'])}</h2>
  <p><b>Done:</b> {html.escape(it['what'])}</p>
  <p><b>Look at:</b> {html.escape(it['look'])}</p>
  {'<pre class="err">' + html.escape(it['error']) + '</pre>' if it.get('error') else ''}
  <p class="det">{html.escape(it.get('details') or '')}</p>
  {link}<div class="media">{imgs}{vid}</div>
  <label>Note (empty = passed)<textarea></textarea></label>
</section>""")
    page = f"""<!doctype html><html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Revisione {run.id}</title><style>
body{{margin:0;background:#07131F;color:#E4F0F9;font:16px/1.5 system-ui,sans-serif}} main{{max-width:1200px;margin:0 auto;padding:16px}}
h1{{font-size:1.5rem}} .t{{border:1px solid #1D3A54;border-radius:10px;padding:14px;margin:14px 0;background:#0B1B2B}}
.t.fail{{border-color:#FF4D6A}} .badge{{font:700 12px monospace;padding:3px 7px;border-radius:5px;background:#3DDC97;color:#04131D}}
.t.fail .badge{{background:#FF4D6A;color:#fff}} .media{{display:flex;flex-wrap:wrap;gap:10px}} .media img{{max-width:100%;width:560px;border-radius:6px;border:1px solid #1D3A54}}
.media video{{width:560px;max-width:100%}} textarea{{width:100%;min-height:70px;background:#081625;color:#E4F0F9;border:1px solid #1D3A54;border-radius:8px;padding:8px;font:inherit}}
label{{display:block;margin-top:10px;color:#86A0B6;font-size:.9rem}} .err{{color:#FF4D6A;white-space:pre-wrap}} .det{{color:#86A0B6;font-family:monospace;font-size:.85rem}}
button{{min-height:48px;padding:0 20px;border-radius:8px;border:0;background:#5CD6F0;color:#04131D;font-weight:700;font-size:1rem;cursor:pointer}}
a{{color:#5CD6F0}} #out{{margin-left:12px;color:#86A0B6}}
</style></head><body><main>
<h1>Deception Radar · revisione delle prove {run.id}</h1>
<p>{sum(1 for i in run.items if i['status'] == 'pass')} passate, {sum(1 for i in run.items if i['status'] == 'fail')} fallite in automatico. Scrivi una nota solo dove qualcosa non va, poi premi «Pubblica».</p>
{''.join(rows)}
<p><button id="pub">Pubblica</button><span id="out"></span></p>
</main><script>
document.getElementById('pub').onclick = async () => {{
  const items = [...document.querySelectorAll('.t')].map(s => ({{id: s.dataset.id, title: s.dataset.title, note: s.querySelector('textarea').value}}));
  const r = await fetch('/api/review/{run.id}/publish', {{method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: JSON.stringify({{items}})}});
  const j = await r.json();
  document.getElementById('out').textContent = r.ok ? `Scritto ${{j.path}} (${{j.flagged}} segnalate)` : 'Errore';
}};
</script></body></html>"""
    p = run.dir / "review.html"
    p.write_text(page, encoding="utf-8")
    return p


# prove che chiamano LLM o agenti (altre notizie via TaDaMoo, plausibilità)
NEEDS_LLM = {"T16", "T20"}


from osint_tests import register as _register_osint  # noqa: E402

_register_osint(test, check, Fail, BASE)


def ensure_server(no_llm: bool = False) -> None:
    try:
        requests.get(BASE + "/api/health", timeout=3)
        return
    except requests.RequestException:
        pass
    env = {**os.environ, "RADAR_NO_LLM": "1"} if no_llm else None
    subprocess.Popen([str(PY), "-m", "radar", "serve", "--port", "7340"], cwd=ROOT, env=env,
                     stdout=open(ROOT / "e2e" / "results" / "server.log", "ab"), stderr=subprocess.STDOUT,
                     creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    for _ in range(60):
        try:
            requests.get(BASE + "/api/health", timeout=3)
            return
        except requests.RequestException:
            time.sleep(1)
    raise SystemExit("il radar non parte")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--skip-slow", action="store_true")
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--skip", default="", help="prove da saltare, separate da virgole")
    ap.add_argument("--no-llm", action="store_true",
                    help="server senza LLM né agenti (RADAR_NO_LLM=1) e senza le prove che li usano")
    args = ap.parse_args()
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    skip = {x.strip() for x in args.skip.split(",") if x.strip()} | (NEEDS_LLM if args.no_llm else set())
    (ROOT / "e2e" / "results").mkdir(parents=True, exist_ok=True)
    ensure_server(args.no_llm)
    if args.no_llm and not requests.get(BASE + "/api/health", timeout=5).json().get("no_llm"):
        raise SystemExit("il radar acceso usa gli LLM: spegnilo e rilancia con --no-llm")
    run = Run()
    from playwright.sync_api import sync_playwright
    errors = []
    with sync_playwright() as pw:
        fake = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                f"--use-file-for-fake-video-capture={TESTDATA / 'fake_cam.y4m'}",
                f"--use-file-for-fake-audio-capture={TESTDATA / 'fake_mic.wav'}",
                "--autoplay-policy=no-user-gesture-required"]
        browser = pw.chromium.launch(channel="msedge", args=fake)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, permissions=["camera", "microphone"])
        page = ctx.new_page()
        mctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        mob = mctx.new_page()
        cam = ctx.new_page()
        for t in TESTS:
            if (only and t["id"] not in only) or t["id"] in skip:
                continue
            if args.skip_slow and t["slow"]:
                continue
            item = {k: t[k] for k in ("id", "title", "what", "look")}
            print(f"{t['id']} {t['title']} …", flush=True)
            t0 = time.time()
            try:
                kw = {"cam_page": cam} if "cam_page" in t["fn"].__code__.co_varnames else {}
                res = t["fn"](run, page, mob, **kw) or {}
                item.update(res)
                item["status"] = "pass"
            except Exception as e:  # noqa: BLE001 - una prova che fallisce non ferma il giro
                item["status"] = "fail"
                item["error"] = f"{e}\n{traceback.format_exc(limit=3)}"
                try:
                    item["images"] = [run.shot(page, f"{t['id']}_fail")]
                except Exception:  # noqa: BLE001
                    item["images"] = []
                errors.append(f"## {t['id']} — {t['title']}\n\n```\n{e}\n```\n")
                # subito, così il motivo resta anche se il giro viene interrotto
                print(f"   errore: {str(e)[:400]}", flush=True)
                with open(run.dir / "errors.md", "a", encoding="utf-8") as fh:
                    fh.write(errors[-1] + "\n")
            item["seconds"] = round(time.time() - t0, 1)
            print(f"   {item['status']} in {item['seconds']} s", flush=True)
            run.items.append(item)
        browser.close()
    if errors:
        (run.dir / "errors.md").write_text("# Errori del giro " + run.id + "\n\n" + "\n".join(errors), encoding="utf-8")
    (run.dir / "results.json").write_text(json.dumps(run.items, indent=2, ensure_ascii=False), encoding="utf-8")
    review_page(run)
    url = f"{BASE}/review/{run.id}"
    print("revisione:", url)
    if not args.no_open:
        webbrowser.open(url)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
