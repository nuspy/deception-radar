"""Prove del kit OSINT dalla GUI (le registra e le esegue run_gui_tests.py).

Il materiale di prova ha la risposta nota: tools/make_osint_testdata.py → testdata/osint/.
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OSINT = ROOT / "testdata" / "osint"


def register(test, check, Fail, BASE):
    def material():
        if not (OSINT / "street.mp4").is_file():
            subprocess.run([sys.executable, str(ROOT / "tools" / "make_osint_testdata.py")], check=True)

    def case_json(cid):
        return requests.get(f"{BASE}/api/osint/cases/{cid}", timeout=30).json()

    def wait_case(cid, timeout=900):
        end = time.time() + timeout
        while time.time() < end:
            c = case_json(cid)
            if not c["job"]:
                check(c["status"] == "done", f"caso {c['status']}: {c.get('error')}")
                return c
            time.sleep(1)
        raise Fail("il caso non è finito in tempo")

    def pick(page, label, *names):
        page.locator(".field", has_text=label).locator("input[type=file]").first.set_input_files(
            [str(OSINT / n) if not Path(n).is_absolute() else n for n in names])

    def open_tool(page, tool):
        material()
        page.goto(f"{BASE}/#/t/{tool}")
        page.wait_for_selector("form.tool-form")

    def start(run, page, tool):
        t0 = time.time()
        page.get_by_role("button", name="Run analysis").click()
        call = run.find_call(t0, "POST", "/api/osint/cases", 60)
        check(call["body"]["tool"] == tool, f"strumento inviato: {call['body']['tool']}")
        page.wait_for_url(f"**/#/t/{tool}/*", timeout=30000)
        cid = page.url.rsplit("/", 1)[1]
        c = wait_case(cid)
        page.wait_for_selector(".osint-result", timeout=30000)
        page.wait_for_timeout(600)
        return cid, c, call["body"]

    def signals(c):
        return {s["name"]: s["value"] for s in c["result"]["signals"]}

    def overflow(page):
        return page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")

    def export(run, page, cid, button, kind):
        t0 = time.time()
        page.get_by_role("button", name=button).click()
        call = run.find_call(t0, "POST", f"/api/osint/cases/{cid}/exports")
        check(call["body"] == {"kind": kind}, f"corpo: {call['body']}")
        end = time.time() + 600
        while time.time() < end:
            ex = case_json(cid)["exports"]
            hit = [e["name"] for e in ex if (kind == "html" and e["name"].endswith("report.html"))
                   or (kind == "video" and e["name"].startswith("side-by-side")) or (kind == "clips" and e["name"].startswith("clips"))
                   or (kind == "data" and e["name"].endswith(".zip"))]
            if hit:
                return ROOT / "sessions" / "osint" / cid / "exports" / hit[0]
            time.sleep(2)
        raise Fail(f"uscita {kind} non prodotta")

    def shots(run, page, tid):
        out = [run.shot(page, f"{tid}_desktop", True)]
        vp = page.viewport_size
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_timeout(400)
        over = overflow(page)
        out.append(run.shot(page, f"{tid}_mobile", True))
        page.set_viewport_size(vp)
        check(over <= 1, f"scorrimento orizzontale di {over} px a 390 px")
        return out

    @test("T29", "Dashboard and Tools menu", "Opened the dashboard, then the “Tools” menu (desktop and phone) and chose a tool.",
          "Every function has a card; the menu lists them; nothing is cut off on the phone.")
    def t_dash(run, page, mob):
        page.goto(BASE + "/#/")
        page.wait_for_selector("text=What do you want to verify?")
        check(page.locator(".dash a").count() == 10, f"schede: {page.locator('.dash a').count()}")
        a = run.shot(page, "T29_dashboard", True)
        page.locator(".topnav .menu-btn").click()
        check(page.locator(".topnav .menu-list a").count() == 10, "voci del menu")
        b = run.shot(page, "T29_menu")
        page.locator(".topnav .menu-list a", has_text="Shredded pages").click()
        page.wait_for_url("**/#/t/shred")
        mob.goto(BASE + "/#/")
        mob.wait_for_selector("text=What do you want to verify?")
        check(overflow(mob) <= 1, "scorrimento orizzontale sul telefono")
        c = run.shot(mob, "T29_dashboard_mobile", True)
        mob.locator(".bottomnav .menu-btn").click()
        d = run.shot(mob, "T29_menu_mobile")
        mob.locator(".bottomnav .menu-list a", has_text="Metadata").click()
        mob.wait_for_url("**/#/t/meta")
        return {"images": [a, b, c, d]}

    @test("T30", "Shredded pages", "Uploaded a scan of 14 shuffled strips; locked one pair and asked to solve the rest; created the HTML page.",
          "The proposed page is only a start: check how much text reads, the 3D heap-to-page view and the correction tools.")
    def t_shred(run, page, mob):
        open_tool(page, "shred")
        pick(page, "Files", "shred_strips.png")
        cid, c, body = start(run, page, "shred")
        check(body["options"] == {"mode": "auto", "flips": True}, f"opzioni: {body['options']}")
        check(signals(c)["Pieces found"] == "14", f"pezzi: {signals(c)['Pieces found']}")
        first = c["result"]["layout"]
        page.get_by_role("button", name="Lock to next").first.click()
        t0 = time.time()
        page.get_by_role("button", name="Keep the locked pairs and solve the rest").click()
        call = run.find_call(t0, "POST", f"/api/osint/cases/{cid}/order", 600)
        pair = [first[0]["i"], first[1]["i"]]
        check(call["body"]["solve"] is True and call["body"]["locks"] == [pair], f"corpo: {call['body']}")
        end = time.time() + 600
        while case_json(cid)["result"].get("version") != 1:
            check(time.time() < end, "l'ordine non è stato ricalcolato")
            time.sleep(2)
        lay = [x["i"] for x in case_json(cid)["result"]["layout"]]
        at = lay.index(pair[0])
        check(lay[at + 1:at + 2] == [pair[1]] or lay[at - 1:at] == [pair[1]], f"coppia bloccata non rispettata: {lay}")
        page.wait_for_selector("[aria-label='3D reconstruction'] canvas")
        rep = export(run, page, cid, "Create html page", "html")
        rp = page.context.new_page()
        rp.goto(rep.as_uri())
        rp.wait_for_selector(".osint-result")
        rp.wait_for_timeout(800)
        img = run.shot(rp, "T30_report", True)
        rp.close()
        return {"images": shots(run, page, "T30") + [img], "details": str(rep), "link": rep.as_uri()}

    @test("T31", "Where & when with your observations",
          "Video with a synthetic fly-by, its flight track, time, a shadow and an area; then added an observation and searched again.",
          "Fly-by ≈288 km/h at ≈600 m (the known values); the globe and the sun view; your observation listed.")
    def t_where(run, page, mob):
        open_tool(page, "where")
        pick(page, "Files", "street.mp4")
        pick(page, "Flight tracks", "tracks.csv")
        page.get_by_label("Date and time of the first second (UTC)").fill("2026-06-01T10:00")
        page.get_by_label("Search area: latitude").fill("47.5")
        page.get_by_label("Search area: longitude").fill("19")
        page.get_by_label("There is an aircraft passing").check()
        page.get_by_label("Shadow: height of the object").fill("1")
        page.get_by_label("Shadow: length of the shadow").fill("0.55")
        page.get_by_label("What you already know").fill("The street is near a river")
        cid, c, body = start(run, page, "where")
        o = body["options"]
        check(o["when"] == "2026-06-01T10:00" and o["lat"] == "47.5" and o["aircraft"] is True
              and o["shadow"] == {"height": "1", "length": "0.55"}
              and o["observations"] == [{"text": "The street is near a river"}], f"opzioni: {o}")
        sig = signals(c)
        fly = sig.get("Fly-by (Doppler)", "")
        check("288 km/h" in fly or "287 km/h" in fly or "289 km/h" in fly, f"sorvolo: {fly}")
        check(sig.get("Flight tracks") == "1 compatible flight(s)", f"tracce: {sig.get('Flight tracks')}")
        page.get_by_label("New observation").fill("A church bell rings at the start")
        page.get_by_role("button", name="Add observation").click()
        t0 = time.time()
        page.get_by_role("button", name="Search again with these clues").click()
        call = run.find_call(t0, "POST", f"/api/osint/cases/{cid}/run", 30)
        texts = [x["text"] for x in call["body"]["options"]["observations"]]
        check(texts == ["The street is near a river", "A church bell rings at the start"], f"osservazioni: {texts}")
        time.sleep(1)
        c = wait_case(cid)
        check(signals(c).get("Your observations") == "2 taken into account", "osservazioni non usate")
        page.wait_for_selector(".osint-result")
        page.wait_for_timeout(800)
        return {"images": shots(run, page, "T31"), "details": fly}

    @test("T32", "Location hypotheses from a model", "Routed “Location hypotheses” to a local fake agent and ran a search with it "
          "and with web search on; then restored the routing.",
          "Hypotheses with for and against, questions for you, searches listed, violet points on the globe.")
    def t_llm(run, page, mob):
        if requests.get(BASE + "/api/health", timeout=10).json().get("no_llm"):
            return {"details": "server started with --no-llm: not run", "images": []}
        prompts: list[str] = []

        class Fake(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                prompts.append(body["messages"][-1]["content"])
                reply = {"hypotheses": [{"place": "Budapest, Danube bank", "lat": 47.4979, "lon": 19.0402, "radius_km": 5,
                                         "confidence": 0.4, "supports": ["river mentioned"], "against": ["no landmark seen"]}],
                         "searches": ["Budapest Danube pharmacy central"], "checks": ["tram wires"],
                         "questions": ["Which side do cars drive on?"]}
                out = json.dumps({"choices": [{"message": {"content": json.dumps(reply)}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        before = requests.get(BASE + "/api/routing", timeout=10).json()
        keep = [{k: v for k, v in h.items() if k != "has_key"} for h in before["harnesses"]]
        fake = {"id": "e2e-fake", "name": "E2E fake", "protocol": "openai", "api": "chat",
                "url": f"http://127.0.0.1:{srv.server_address[1]}/v1", "timeout": 60, "concurrency": 1}
        try:
            requests.put(BASE + "/api/routing", timeout=10, json={"harnesses": keep + [fake], "functions": {
                "geolocalizzazione": {"mode": "harness", "harness": "e2e-fake"}}})
            open_tool(page, "where")
            pick(page, "Files", "street.mp4")
            page.get_by_label("Recognise sounds").uncheck()
            page.get_by_label("Detect the spoken language").uncheck()
            page.get_by_label("What you already know").fill("I think it is near a river")
            page.get_by_label("Ask a model for hypotheses").check()
            cid, c, body = start(run, page, "where")
            check(body["options"]["llm"] is True and body["options"]["web"] is True, f"opzioni: {body['options']}")
            check(prompts and "I think it is near a river" in prompts[0], "l'osservazione non è arrivata al modello")
            check(any("Writing seen in the frames" in p for p in prompts), "le scritte lette non sono arrivate al modello")
            check(any(p.startswith("Inventory:") for p in prompts), "l'inventario della scena non è arrivato al modello")
            check(c["result"]["ai"]["hypotheses"][0]["place"].startswith("Budapest"), "ipotesi mancante")
            found = len(c["result"]["ai"]["results"])
            page.wait_for_selector("text=The model asks")
            imgs = shots(run, page, "T32")
        finally:
            requests.put(BASE + "/api/routing", timeout=10, json={"harnesses": keep, "functions": {
                "geolocalizzazione": before["functions"].get("geolocalizzazione")
                or {"mode": "direct", "harness": None, "level": "inherit"}}})
            srv.shutdown()
        return {"images": imgs, "details": f"{len(prompts)} model calls, {found} web results"}

    @test("T39", "Position and time from three fly-bys",
          "Audio with three aircraft passing and 28 flight tracks; area given, time of day unknown.",
          "Three fly-bys measured; the solution is 47.520, 19.080 with start 14:20:00 (the known values); three routes on the globe.")
    def t_solve(run, page, mob):
        open_tool(page, "where")
        if not (OSINT / "three_flybys.wav").is_file():
            subprocess.run([sys.executable, str(ROOT / "tools" / "make_osint_testdata.py")], check=True)
        pick(page, "Files", "three_flybys.wav")
        pick(page, "Flight tracks", "three_tracks.csv")
        page.get_by_label("Recognise sounds").uncheck()
        page.get_by_label("Detect the spoken language").uncheck()
        page.get_by_label("Search area: latitude").fill("47.5")
        page.get_by_label("Search area: longitude").fill("19.05")
        page.get_by_label("Search area: radius km").fill("20")
        page.get_by_label("Find position and start time").check()
        page.get_by_label("Day of the recording").fill("2026-06-01")
        cid, c, body = start(run, page, "where")
        o = body["options"]
        check(o["solve"] is True and o["flight_day"] == "2026-06-01" and o["radius_km"] == "20", f"opzioni: {o}")
        got = signals(c).get("Position and time from flights", "")
        rows = next(t for t in c["result"]["tables"] if t["name"].startswith("Positions"))["rows"]
        lat, lon, when, matched = rows[0][:4]
        check(matched == 3, f"sorvoli spiegati: {matched} ({got})")
        check(abs(lat - 47.52) < 0.004 and abs(lon - 19.08) < 0.006, f"posizione: {lat}, {lon}")
        check(when.startswith("2026-06-01 14:19:5") or when.startswith("2026-06-01 14:20:0"), f"ora: {when}")
        check(sum(m["kind"] == "audio" and m["id"].startswith("air") for m in c["result"]["media"]) == 3, "audio separati")
        return {"images": shots(run, page, "T39"), "details": got}

    @test("T40", "Three aircraft heard together, area unknown",
          "The same kind of search without any search area: all the tracks given are “the world”.",
          "The place and time are found with no hint; each aircraft can be listened to on its own.")
    def t_world(run, page, mob):
        open_tool(page, "where")
        pick(page, "Files", "three_flybys.wav")
        pick(page, "Flight tracks", "three_tracks.csv")
        page.get_by_label("Recognise sounds").uncheck()
        page.get_by_label("Detect the spoken language").uncheck()
        page.get_by_label("Find position and start time").check()
        page.get_by_label("Day of the recording").fill("2026-06-01")
        cid, c, body = start(run, page, "where")
        check("lat" not in body["options"], f"zona inviata: {body['options']}")
        rows = next(t for t in c["result"]["tables"] if t["name"].startswith("Positions"))["rows"]
        lat, lon, when, matched = rows[0][:4]
        check(matched == 3 and abs(lat - 47.52) < 0.004 and abs(lon - 19.08) < 0.006, f"soluzione: {rows[0]}")
        return {"images": shots(run, page, "T40"), "details": f"{lat}, {lon}, {when}"}

    @test("T41", "Place from what the picture shows, and camera position",
          "A night photo: segmented; then, on the case page, searched the map for school → street, garages, wide road, open "
          "ground, water, church; then marked four points and computed the camera position.",
          "Segmented areas and objects; candidate schools with their predicted views; the marked points.")
    def t_scene(run, page, mob):
        if not (OSINT / "moscow_night.jpg").is_file():
            return {"details": "test photo not on this PC: not run", "images": []}
        open_tool(page, "where")
        pick(page, "Files", "moscow_night.jpg")
        page.get_by_label("Search area: latitude").fill("55.755")
        page.get_by_label("Search area: longitude").fill("37.822")
        page.get_by_label("Search area: radius km").fill("9.5")
        cid, c, body = start(run, page, "where")
        check(body["options"]["scene"] is True, f"opzioni: {body['options']}")
        check("building" in signals(c).get("Seen in the picture", ""), "segmentazione assente")
        box = page.locator("[aria-label='Search the map']")
        rows = [("street", 30, 160, "1"), ("garages", 80, 400, "2"), ("wide_road", 180, 700, "2"),
                ("open_ground", 300, 1100, "2"), ("water", 500, 1800, "0.5"), ("church", 500, 1800, "2")]
        for _ in range(len(rows) - 1):
            box.get_by_role("button", name="Add a feature").click()
        for i, (kind, lo, hi, w) in enumerate(rows, 1):
            box.get_by_label(f"Feature {i}", exact=True).select_option(kind)
            box.get_by_label(f"Feature {i} from metres").fill(str(lo))
            box.get_by_label(f"Feature {i} to metres").fill(str(hi))
            box.get_by_label(f"Feature {i} weight").select_option(w)
        t0 = time.time()
        box.get_by_role("button", name="Search the map").click()
        call = run.find_call(t0, "POST", f"/api/osint/cases/{cid}/run", 30)
        q = call["body"]["options"]["query"]
        check(q["anchor"] == "school" and [f["kind"] for f in q["features"]] == [r[0] for r in rows], f"vincoli: {q}")
        time.sleep(1)
        c = wait_case(cid, 2400)
        check(len(c["result"]["places"]) >= 5, f"candidati: {c['result']['places']} {c['result']['notes']}")
        page.wait_for_selector("[aria-label='Camera position'] img")
        first = shots(run, page, "T41")
        cam = page.locator("[aria-label='Camera position']")
        top = c["result"]["places"][0]
        for k, (u, v) in enumerate(((0.05, 0.42), (0.55, 0.42), (0.05, 0.73), (0.42, 0.73))):
            img = cam.locator("img")
            img.scroll_into_view_if_needed()
            bb = img.bounding_box()
            img.click(position={"x": bb["width"] * u, "y": bb["height"] * v})
            cam.get_by_label("Coordinates of the point").fill(f"{top['lat'] + 0.0002 * (k // 2)}, {top['lon'] + 0.0004 * (k % 2)}")
            cam.get_by_label("Height of the point").fill("12")
            cam.get_by_role("button", name="Add point").click()
        t0 = time.time()
        cam.get_by_role("button", name="Compute the camera position").click()
        call = run.find_call(t0, "POST", f"/api/osint/cases/{cid}/run", 30)
        check(len(call["body"]["options"]["resection"]["points"]) == 4, "punti inviati")
        time.sleep(1)
        c = wait_case(cid, 2400)
        check(c["result"]["vantage"] and "floor" in c["result"]["vantage"], f"punto di scatto: {c['result']['notes']}")
        page.wait_for_selector(".osint-result")
        page.wait_for_timeout(800)
        return {"images": first, "details": f"{top['name']} ({top['score']:.0%}); points of the test are arbitrary"}

    @test("T42", "Objects cut out and named clues",
          "A night photo with every object cut out (SAM2); then added a chain and a tram line and looked them up in an area.",
          "Each cut-out has buttons to search it; the table of places found and where the clues meet.")
    def t_objects(run, page, mob):
        if not (OSINT / "moscow_night.jpg").is_file():
            return {"details": "test photo not on this PC: not run", "images": []}
        open_tool(page, "where")
        pick(page, "Files", "moscow_night.jpg")
        page.get_by_label("Cut out every object").check()
        page.get_by_label("Search area: latitude").fill("55.7353")
        page.get_by_label("Search area: longitude").fill("37.8366")
        page.get_by_label("Search area: radius km").fill("2")
        cid, c, body = start(run, page, "where")
        check(body["options"]["segments"] is True, f"opzioni: {body['options']}")
        check(len(c["result"]["crops"]) >= 3, f"ritagli: {len(c['result']['crops'])}")
        box = page.locator("[aria-label='Named clues']")
        box.get_by_label("Value of the clue").fill("Пятёрочка")
        box.get_by_role("button", name="Add clue").click()
        box.get_by_label("Kind of clue").select_option("street")
        box.get_by_label("Value of the clue").fill("Реутовская")
        t0 = time.time()
        box.get_by_role("button", name="Look them up").click()
        call = run.find_call(t0, "POST", f"/api/osint/cases/{cid}/run", 30)
        sent = call["body"]["options"]["clues"]
        check([x["kind"] for x in sent] == ["brand", "street"], f"indizi: {sent}")
        time.sleep(1)
        c = wait_case(cid)
        table = next((t for t in c["result"]["tables"] if t["name"].startswith("Clues looked up")), None)
        check(table is not None and any(r[1] > 0 for r in table["rows"]), f"indizi non trovati: {table} {c['result']['notes']}")
        page.wait_for_selector("[aria-label='Search each object']")
        page.wait_for_timeout(800)
        return {"images": shots(run, page, "T42"), "details": json.dumps(table["rows"], ensure_ascii=False)[:300]}

    @test("T43", "Investigating by itself and street-level comparison",
          "A night photo with “Investigate by itself”, routed to a local fake text agent; then a screenshot of the street added.",
          "The model gets text only; its map query is run; the screenshot is matched point by point.")
    def t_auto(run, page, mob):
        photo = OSINT / "moscow_night.jpg"
        if not photo.is_file() or requests.get(BASE + "/api/health", timeout=10).json().get("no_llm"):
            return {"details": "test photo not on this PC, or --no-llm: not run", "images": []}
        bodies: list[dict] = []

        class Fake(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                bodies.append(body)
                reply = {"layers": ["school", "street", "garages", "highway"], "anchor": "school", "area_names": [],
                         "features": [{"kind": "garages", "min": 80, "max": 400, "weight": 2},
                                      {"kind": "wide_road", "min": 180, "max": 700, "weight": 2},
                                      {"kind": "church", "min": 500, "max": 1800, "weight": 2}], "clues": []}
                out = json.dumps({"choices": [{"message": {"content": json.dumps(reply)}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        before = requests.get(BASE + "/api/routing", timeout=10).json()
        keep = [{k: v for k, v in h.items() if k != "has_key"} for h in before["harnesses"]]
        fake = {"id": "e2e-fake", "name": "E2E fake", "protocol": "openai", "api": "chat",
                "url": f"http://127.0.0.1:{srv.server_address[1]}/v1", "timeout": 60, "concurrency": 1}
        try:
            requests.put(BASE + "/api/routing", timeout=10, json={"harnesses": keep + [fake], "functions": {
                "geolocalizzazione": {"mode": "harness", "harness": "e2e-fake"}}})
            open_tool(page, "where")
            pick(page, "Files", "moscow_night.jpg")
            page.get_by_label("Investigate by itself").check()
            page.get_by_label("Search area: latitude").fill("55.755")
            page.get_by_label("Search area: longitude").fill("37.822")
            page.get_by_label("Search area: radius km").fill("9.5")
            cid, c, body = start(run, page, "where")
            check(body["options"]["investigate"] is True, f"opzioni: {body['options']}")
            sent = json.dumps(bodies[0]["messages"])
            check("image_url" not in sent and "Objects:" in sent, "al modello deve andare solo testo")
            check(len(c["result"]["places"]) >= 5, f"candidati: {c['result']['notes']}")
            screenshot = run.dir / "T43_street.jpg"
            import cv2
            img = cv2.imread(str(photo))
            cv2.imwrite(str(screenshot), img[300:1500, 100:1200])
            t0 = time.time()
            page.locator("[aria-label='Confirm with street view'] input[type=file]").set_input_files(str(screenshot))
            run.find_call(t0, "POST", f"/api/osint/cases/{cid}/inputs", 60)
            time.sleep(1)
            c = wait_case(cid, 1200)
            sig = signals(c).get("Street-level comparison", "")
            check("matching points" in sig and int(sig.split(":")[1].split()[0]) > 100, f"confronto: {sig}")
            page.wait_for_selector(".osint-result")
            page.wait_for_timeout(800)
            imgs = shots(run, page, "T43")
        finally:
            requests.put(BASE + "/api/routing", timeout=10, json={"harnesses": keep, "functions": {
                "geolocalizzazione": before["functions"].get("geolocalizzazione")
                or {"mode": "direct", "harness": None, "level": "inherit"}}})
            srv.shutdown()
        return {"images": imgs, "details": sig}

    @test("T33", "Metadata", "Uploaded a photo with GPS, edited with Photoshop, and a video.",
          "Photoshop and the changed time highlighted; the point on the globe in Budapest.")
    def t_meta(run, page, mob):
        open_tool(page, "meta")
        pick(page, "Files", "photo_gps.jpg", "street.mp4")
        cid, c, _ = start(run, page, "meta")
        sig = signals(c)
        check(sig["photo_gps · Declared location"] == "47.497222, 19.04", f"posizione: {sig['photo_gps · Declared location']}")
        check("photoshop" in sig["photo_gps · Editing / re-encoding"], "Photoshop non visto")
        rep = export(run, page, cid, "Create data package", "data")
        return {"images": shots(run, page, "T33"), "details": str(rep)}

    @test("T34", "Image provenance", "Uploaded the same photo, with faces blurred in the frames to search.",
          "The frame has the face blurred; links to the reverse search engines; matches found on this PC.")
    def t_reverse(run, page, mob):
        open_tool(page, "reverse")
        pick(page, "Files", "photo_gps.jpg")
        cid, c, body = start(run, page, "reverse")
        check(body["options"] == {"blur_faces": True}, f"opzioni: {body['options']}")
        check(signals(c)["Faces in exported frames"] == "blurred", "volti non sfocati")
        check(page.get_by_role("link", name="TinEye").count() == 1, "motori mancanti")
        return {"images": shots(run, page, "T34"), "details": signals(c)["Already on this PC"]}

    @test("T35", "Media forensics", "Uploaded a picture with a copied patch, with the neural detectors on.",
          "The duplicated areas are joined by lines; the reliefs stand on the picture.")
    def t_forensics(run, page, mob):
        open_tool(page, "forensics")
        pick(page, "Files", "cloned.png")
        page.get_by_label("Use the neural detectors").check()
        cid, c, body = start(run, page, "forensics")
        check(body["options"] == {"models": True}, f"opzioni: {body['options']}")
        sig = signals(c)
        check("matching points" in sig["Duplicated areas"], f"copia-incolla: {sig['Duplicated areas']}")
        check("AI-generated (detector)" in sig, "rilevatore neurale assente")
        return {"images": shots(run, page, "T35"), "details": json.dumps(sig)}

    @test("T36", "Signs and plates", "Uploaded a street video; then created the side-by-side and the clips videos.",
          "Sign “PHARMACY CENTRAL” and plate KRZ512 read; boxes follow them in the videos.")
    def t_ocr(run, page, mob):
        open_tool(page, "ocr")
        pick(page, "Files", "street.mp4")
        page.get_by_label("Look at one frame every").select_option("1")
        cid, c, body = start(run, page, "ocr")
        check(body["options"]["every"] == 1 and body["options"]["plates"] is True, f"opzioni: {body['options']}")
        titles = " | ".join(i["title"] for i in c["result"]["items"])
        check("KRZ" in titles and "PHARMACY" in titles.upper(), f"letture: {titles}")
        page.locator(".osint-item").first.click()
        side = export(run, page, cid, "Create side-by-side video", "video")
        clips = export(run, page, cid, "Create clips video", "clips")
        imgs = shots(run, page, "T36")
        for k, v in enumerate((side, clips)):
            p = run.dir / f"T36_frame{k}.jpg"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "3", "-i", str(v), "-frames:v", "1", str(p)])
            check(p.is_file(), f"nessun fotogramma da {v.name}")
            imgs.append(p.name)
        return {"images": imgs, "details": titles}

    @test("T37", "Face cross-reference", "One reference photo searched in the interview video; then renamed the identity.",
          "The person is found in the video; other faces only counted; the graph links reference and file.")
    def t_faces(run, page, mob):
        open_tool(page, "faces")
        pick(page, "Reference photos", "reference.jpg")
        pick(page, "Videos and photos to search", str(ROOT / "testdata" / "clip60.mp4"))
        cid, c, body = start(run, page, "faces")
        roles = [i.get("role") for i in body["inputs"]]
        check(roles == ["reference", None], f"ruoli: {roles}")
        check(signals(c)["Person A"] == "in 1 of 1 file(s)", f"esito: {signals(c)['Person A']}")
        page.get_by_label("Name of Person A").fill("Witness 1")
        t0 = time.time()
        page.get_by_role("button", name="Save names and search again").click()
        call = run.find_call(t0, "POST", f"/api/osint/cases/{cid}/run", 30)
        check(call["body"]["options"]["names"] == {"0": "Witness 1"}, f"nomi: {call['body']}")
        time.sleep(1)
        c = wait_case(cid)
        check(c["result"]["identities"][0]["name"] == "Witness 1", "nome non applicato")
        page.wait_for_selector("text=Witness 1 in")
        return {"images": shots(run, page, "T37")}

    @test("T38", "Damaged writing", "Uploaded a faded, stained, blurred note.",
          "Enhanced versions; the three lines read; the ink relief.")
    def t_damaged(run, page, mob):
        open_tool(page, "damaged")
        pick(page, "Files", "damaged.png")
        cid, c, body = start(run, page, "damaged")
        check(body["options"] == {"stack": True, "llm": False}, f"opzioni: {body['options']}")
        text = c["result"]["texts"][0]["text"]
        for want in ("old harbour", "gate number 7", "blue folder"):
            check(want in text, f"manca «{want}»: {text}")
        return {"images": shots(run, page, "T38"), "details": text.replace("\n", " / ")}
