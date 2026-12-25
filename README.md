# Deception Radar · Argus engine

**A verification kit built around one idea: show the analysis, let a person judge.** It started as a
deception radar — face and voice measured against a person's own baseline — and grew into a set of
OSINT tools that all work the same way: they look at your material, point out what deserves attention,
and draw a **3D reconstruction** you can turn and inspect, so the finding is something you check, not
something you take on faith.

[Italiano](README.it.md)

> **This analysis must not be considered evidence.** It is only a generic indication of points of
> attention highlighted by an automated system, meant solely as suggestions of what to look at during a
> human review. Individual communication traits are subjective and not universal, and this system must
> be considered unreliable.

The notice is always on screen: in the app, in the HTML page and in every frame of the exported videos.

![The dashboard: every tool, grouped](docs/images/dashboard.png)

Every tool shares one output: a **status and signal panel**, the material with the findings marked on
it, a **3D reconstruction**, and the same exports — a self-contained HTML page, a side-by-side video,
clips, a data package.

---

## People speaking

### Deception radar

Face mesh, gaze, blinks, expressions and micro-expressions, head and hands, voice pitch, quality and
rhythm, all measured against *that person's own baseline*; claims that depart from it are flagged, each
with its reasons, on a live console. It reads lips too. Sources: a video file, a link (YouTube,
Facebook, Instagram, TikTok, X…), the webcam live, any app window with only that app's sound, a phone,
a browser extension, Zoom and meeting bots.

![The live console: video with the face mesh, the verdict, the signal rows and the radar circle that turns red toward a lie and electric blue on truthful traits](docs/images/flagged.png)

**Where everyone in view is looking** is drawn on the video: an arrow from each face in the direction of
the gaze (head and eyes together), with a label — *at the camera*, *off to the left*, *glancing down* —
measured against that person's own habitual line. Descriptive, never part of the index.

![Gaze direction: an arrow from the face showing where the person is looking](docs/images/gaze.png)

### Lip reading

What the lips say, on its own: transcript with times, played back on click, subtitles to download. No
deception analysis, no 3D view — it is a reading. On the PC and as a tab in the phone app.

### Face cross-reference

Finds the people of *your* reference photos across several videos. It does not search faces on the web.
The reconstruction is a graph: the reference identities in the middle, the files around them, a line
where a face was found.

![Face cross-reference: references in the middle, files around them, a line to each appearance](docs/images/faces.png)

---

## Place and origin

### Where & when

Where and when a video or photo was taken, from everything in it: recognizable sounds, mains hum, an
aircraft fly-by measured by Doppler (and, with two or more, the position worked out from worldwide
flight data), shadows and the sun, recorded weather, the skyline matched against terrain heights. The
candidate places gather on a globe you can spin and zoom.

![Where & when: candidate places on the 3D globe, with the segmented picture, the clues and the flight data](docs/images/where-when.png)

The same tool places a **single picture**: it brightens it, segments the landscape, finds the landmarks,
turns the scene into a map query searched in every viewing direction, draws each candidate's plan and,
with a street-level picture, matches them point by point. From points you mark on picture and map it
also works out the camera's position and the floor.

![Place from a picture: the segmented night photo, the map query and the candidate places on the globe](docs/images/scene.png)

### Metadata

What a photo or video declares about device, time, place and software, and where the declarations do not
add up. A declared GPS point sits on a globe you can turn.

![Metadata: everything the file declares, and the declared location on the globe](docs/images/metadata.png)

### Image provenance

Key frames ready for the reverse-search engines, matches with material already on this PC, and the
differences between two versions in red. The frames stand front-to-back in time order.

![Image provenance: the key frames of the file front-to-back in time](docs/images/provenance.png)

---

## Authenticity and reading

### Media forensics

Noise, error level, copied areas, spectrum and optional neural detectors — deepfakes, generated and
retouched material — each as a map to check by eye. Each map lifts into a relief standing on the
picture, so the area that does not belong stands up.

![Media forensics: the noise relief standing on the picture, with the maps to check below](docs/images/forensics.png)

### Signs & plates

Shop signs, road signs and number plates, each confirmed across several frames. Every reading sits where
it was seen in the frame, with depth for time.

![Signs & plates: each reading placed in space, depth is time](docs/images/signs.png)

### Damaged writing

Faded, stained, burnt or blurred text: a set of enhanced versions, the parts read (with the alternatives
kept), and optional guesses marked in brackets. The ink stands up in relief once the stains are evened
out, so a faint stroke becomes visible.

![Damaged writing: the ink relief, the enhanced versions and the parts read](docs/images/damaged.png)

### Shredded pages

Strips or cross-cut confetti of a shredded page put back together; you lock the pairs that read well and
let it arrange the rest. The reconstruction travels, on a slider, from the scattered scan to the
reassembled page.

![Shredded pages: the heap-to-page 3D reconstruction, with the correction tools](docs/images/shred.png)

---

## OSINT kit

Beside the radar the same interface carries a dashboard and a «Tools» menu with verification tools.
Each one gives a status, the signals, the findings marked on the material, a 3D reconstruction to
check by eye and the same exports (HTML page, side-by-side video, clips, data package). Everything
they say is a hint for a person to verify, not evidence.

| Tool | What it does |
|---|---|
| Pen trajectory | A hand writing: the pen tip, the trajectory, the strokes and the likely letters |
| Keyboard fingers | The finger over the phone keyboard: the taps, the grid and the likely letters |
| Keyboard sounds | The clicks of the keys: how many, how fast, where the words break |
| Body language | Posture, gestures and self-touches, with marked hypotheses about the thought behind them |
| Microexpressions | Brief involuntary expressions (<500 ms) the naked eye misses: timeline and 3D scene |
| Voice stress | Jitter, shimmer, HNR, fillers and pauses against the person's own baseline |
| Gait analysis | Step frequency, stride, asymmetry and entry/exit point: who walked in and when |
| Screen forensics | Windows, system clock, cursor and taskbar from a screen recording |
| Document layout | Fields, stamps, signatures and font: who produced the file and with what software |
| Image geo-check | Sky, shadow and weather in coherence with the declared place and time |

---

## Running it

Technical details, only if you need them.

```bash
# 1. PyTorch for your GPU first (see https://pytorch.org/get-started/locally/)
# 2. the engine and its dependencies
pip install -e .
# 3. the models: face, hands, identity, Whisper, plate and face detectors (~3.5 GB)
python tools/download_models.py
# 4. the web interface, the HTML renderer and the phone page
cd ui && npm install && npm run build && cd ..
# 5. start, then open http://127.0.0.1:7340
python -m radar serve --open
```

- **Needs** a CUDA GPU for a reasonable speed; it runs on CPU, slowly. FFmpeg on the PATH. Node.js for
  some video sites.
- **Optional, downloaded the first time they are used**: lip reading models (from their authors, after
  you accept their terms), sound recognition and neural detectors (Hugging Face), the day's flights
  (adsb.lol) and terrain heights (public tiles) for Where & when.
- **Optional, your own keys** (kept on this PC, never committed): LLMs via llmswitch for content
  reasoning and location hypotheses; Google Street View or Mapillary for the street-level comparison.
- **Tests** run with the virtual environment's interpreter, which has the dependencies:
  `.venv/Scripts/python.exe -m pytest tests -q`. There are GUI tests on the running app in
  `e2e/run_gui_tests.py`.
- **MCP server** (optional): the OSINT kit is also a stdio MCP server (`radar/mcp_server.py`,
  `mcp_server.cmd`), so an MCP client can list the tools, run one on a file of the PC, list the cases
  and read a result: `python -m radar.mcp_server`.

Stack: Python 3.10, PyTorch, MediaPipe, Whisper, WavLM, OpenCV/ONNX, FastAPI; React + Vite + TypeScript;
a Flutter Android app. Licenses of the third-party models and packages are in `THIRD_PARTY_LICENSES`;
the project's own license is in `LICENSE`.
