# Deception Radar · Argus engine

**Video and voice, analysed together.** Deception Radar watches a person speaking — face mesh,
gaze, blinks, expressions and micro-expressions, head and hands, voice pitch and quality, speech
rhythm — and measures every signal against **that person's own baseline**. Claims that depart from
it are flagged, each with its reasons, on a console that shows the analysis live.

[Italiano](README.it.md)

> **This analysis must not be considered evidence.** It is only a generic indication of points of
> attention highlighted by an automated system, meant solely as suggestions of what to look at during
> a human review. Individual communication traits are subjective and not universal: they cannot be the
> same for everyone, and this system must be considered unreliable.

The notice is always on screen: in the app, in the HTML page and in every frame of the exported videos.

![The home page: video file, online video, webcam, app window, phone, meetings](docs/images/home.png)

## What it does

- **Sources**: a video file, a link (YouTube, Facebook posts and reels, Instagram, TikTok, X…),
  the PC webcam live, **any app window with only that app's sound** (Teams, Zoom, WhatsApp, Viber,
  Meet in a browser…), a phone (Android app: camera for the PC, on-device analysis, or share a link or
  a video to the PC), a browser extension for web meetings, Zoom Realtime Media Streams and meeting bots.
- **Console**: the video with the face mesh and corner brackets; a status card (`ARGUS IS ANALYSING…`,
  `ATTENTION RAISED`, `VERDICT LOCKED · LIE 87%`); the claim; the signal rows; a radar circle with the
  face mesh that turns red as traits approach a lie and electric blue on truthful traits; the voice
  wave with the index over time.
- **Outputs** (from a finished session): a side-by-side video; a self-contained HTML page with the
  video and the transcript, flagged sentences in red, a click replays a few seconds before and opens
  the detailed explanation; a clips video with one card and clip per flagged claim.
- **People**: profiles that collect a person's videos, their baseline across videos and, once you
  have rated enough claims, personal signal weights.

## The app, function by function

Every picture below is a real screenshot of the app (taken by the GUI tests in `e2e/`), one per function.

### Sources and console

**Video file or link** — drop a video or paste a link; the console shows the video with the face mesh, the
radar circle, the signal rows and the verdict cards, live.
![Analysis console](docs/images/console.png)

**Flagged claim on playback** — the video pauses at a flagged claim: red mesh on the face and in the circle,
red bars in the voice wave, the verdict and the reasons under it.
![Flagged claim](docs/images/flagged.png)

**Evidence index** — every claim with its signals (measured value, baseline, weight), replay from just before
the claim, your judgement and a note.
![Evidence index](docs/images/evidence.png)

**Transcript** — flagged sentences in red; a click moves the video a few seconds before the claim.
![Transcript](docs/images/transcript.png)

**Processes** — the analysis stages and models running on the session.
![Processes](docs/images/processes.png)

**Live webcam** — the PC camera analysed live: mesh follows the face, verdicts appear while you speak.
![Live webcam](docs/images/live-webcam.png)

**Any app window with its own sound** — a Teams, Zoom, WhatsApp or browser call window picked from the list;
only that window's audio is analysed.
![App window](docs/images/app-window.png)

**Argus Lite on the phone** — the same analysis computed on the phone itself, with the verdicts on the device.
![Argus Lite](docs/images/argus-lite.png)

**Phone: send a link or a video to the PC** — from the phone page (or Android's Share menu) a link or a video
goes to the PC, and the analysis opens on the phone.
![Phone link](docs/images/phone-link.png)
![Phone upload](docs/images/phone-upload.png)

**Browser extension** — in Meet, Teams, Zoom web or Webex, pick a participant: the radar opens in the side
panel next to the call.
![Browser extension](docs/images/extension.png)

### Outputs (from a finished session)

**Self-contained HTML page** — the video with the transcript, flagged sentences in red; a click replays a few
seconds before and opens the detailed explanation.
![HTML page](docs/images/report-html.png)

**Side-by-side video** — original left, analysis right, disclaimer in every frame.
![Side-by-side](docs/images/side-by-side.jpg)

**Clips video** — one card and one clip per flagged claim, ready to share.
![Clips](docs/images/clips.jpg)

### Judgement, people and context

**Human rating sliders** — five 0–100 sliders per claim (truthful, knowing lie, made up, unconvinced, not
informed); your ratings train the person's profile.
![Human sliders](docs/images/human-sliders.png)

**People and profiles** — a person's videos, their baseline across videos, and personal signal weights once
enough claims are rated.
![People](docs/images/people.png)

**Speaking context set by hand** — each claim can be marked *reading a text*, *prepared speech*, …; the claim
is rescored with that context's weights and sensitivity.
![Speaking context](docs/images/context.png)

**Content plausibility** — an LLM route rates each claim's plausibility; grey, marked *not in index*.
![Content plausibility](docs/images/plausibility.png)

**Other reports** — public reports on the same claims are gathered as a neutral reference ("See also: …");
they never change the index.
![Other reports](docs/images/factcheck.png)

### Settings

**Settings** — thresholds (verdict level), language, capture and export options.
![Settings](docs/images/settings.png)

**LLM routing** — each function (explanation, language cues, contradictions, plausibility, second opinion…)
goes directly to a provider of llmswitch or through an agent (A2A, OpenAI-style).
![LLM routing](docs/images/routing.png)

### Lip reading (optional)

**Read lips in a session** — the four uses (lips against voice, who is speaking, off-mic, no sound) inside
the session; all marked *not in index*.
![Lip reading in a session](docs/images/lipread-session.png)

**Lip reading page** — one person read over the whole video, stretch by stretch, beside the video, with
downloadable subtitles.
![Lip reading page](docs/images/lipread-page.png)

**Lip reading only** — a video or link with no deception analysis: only the faces are tracked and the lips
of the person on screen the longest are read.
![Lip reading only](docs/images/lipread-only.png)

**Lip reading on the phone** — the phone tab records, takes a video from the gallery or a link; the PC reads
it and the result opens on the phone.
![Phone lip reading tab](docs/images/phone-lipread-tab.png)
![Phone lip reading result](docs/images/phone-lipread-result.png)

**Model download** — the research models (Auto-AVSR, KAIST) come from their authors, with their terms.
![Lip reading models](docs/images/lipread-download.png)

### OSINT tools

**Dashboard and Tools menu** — the verification tools sit next to the radar; every tool gives a status, the
signals, findings, a 3D reconstruction and the same outputs.
![Dashboard](docs/images/dashboard.png)
![Tools menu](docs/images/tools-menu.png)

**Shredded pages** — strips or confetti put back together; you lock the pairs that read well and it solves
the rest, in 2D and in a 3D heap-to-page view.
![Shredded pages](docs/images/shred.png)

**Where & when** — sounds, mains hum and aircraft heard together are separated and playable; position and
start time come from the flights of the whole world (adsb.lol) or your own tracks, with shadows, sun,
recorded weather and your observations.
![Where & when](docs/images/where-when.png)

**Location hypotheses from a model** — a vision model proposes places with for and against, questions for
you, and runs the map searches itself.
![Location hypotheses](docs/images/hypotheses.png)

**Position and time from aircraft** — three fly-bys and a known time of day (or six with no hint) solve the
position worldwide; each aircraft can be listened to on its own.
![Position from aircraft](docs/images/aircraft.png)

**Place from what the picture shows** — the scene is segmented and searched on OpenStreetMap (anchor plus
features and rough distances), candidates get a predicted view, and four marked points give the camera
position and the floor.
![Place from the picture](docs/images/scene.png)

**Object cut-outs and named clues** — SAM2 cuts out every object with buttons to search it on Yandex or
Google Lens; chains, lines, brand and street names are looked up on OpenStreetMap and ranked.
![Cut-outs and clues](docs/images/cutouts.png)

**Investigate by itself and street-level comparison** — a text model chooses what to search; your street
screenshots (Street View, Mapillary) are matched point by point against the candidates.
![Automatic investigation](docs/images/auto-investigate.png)

**Metadata** — device, time, place and software a photo or video declares, with the point on the globe.
![Metadata](docs/images/metadata.png)

**Image provenance** — key frames for reverse search engines (faces blurred), matches with the material on
this PC, differences between versions.
![Image provenance](docs/images/provenance.png)

**Media forensics** — noise, error level, copied areas joined by lines, spectrum, optional neural
detectors.
![Media forensics](docs/images/forensics.png)

**Signs and plates** — signs and number plates read and confirmed across frames, with boxes that follow
them in the exported videos.
![Signs and plates](docs/images/signs.png)

**Face cross-reference** — your reference photos are found in your videos; other faces are only counted.
![Face cross-reference](docs/images/faces.png)

**Damaged writing** — faded, stained, burnt or blurred text: enhanced versions and readings, optional model
guesses in [brackets].
![Damaged writing](docs/images/damaged.png)

**Pen trajectory** — a video of a hand writing: the pen tip is followed, the trajectory drawn, the strokes
split at every lift, and the letters guessed by shape against font characters, with 3D scenes of the
trajectory and of the hand.

**Keyboard fingers** — a video of a finger over a phone keyboard: the taps, the grid recognised from the
tap points alone, and the letters guessed against QWERTY.

**Keyboard sounds** — the clicks of the keys heard in a recording: how many, how fast, where the words
break. The letters themselves are not recoverable from the sound.

**Body language** — posture, gestures, self-touches and stillness from the body skeleton, with marked
hypotheses about the thought behind them.

**Microexpressions** — brief involuntary expressions (<500 ms) the naked eye misses: timeline and 3D scene.

**Voice stress** — jitter, shimmer, HNR, fillers and pauses against the person's own baseline.

**Gait analysis** — step frequency, stride, asymmetry and the point of entry and exit: who walked in and
when.

**Screen forensics** — windows, system clock, cursor and taskbar from a screen recording.

**Document layout** — fields, stamps, signatures and font: who produced the file and with what software.

**Image geo-check** — sky, shadow and weather coherence: does the image match the declared place and time?

## How Argus works

| Part | What |
|---|---|
| Face | MediaPipe Face Landmarker (478 points, 52 blendshapes, pose); people recognised across shots with SFace; shot cuts close face tracks |
| Face signals | gaze averted or fixed, blinks (rate, suppression, rebound), micro-expressions under 0.5 s, pressed lips, brows, asymmetry, smile without the eyes, rigid head, nods against yes/no, hand to face, pulse from skin colour (experimental) |
| Voice | Silero VAD, pitch and intensity, jitter, shimmer, HNR (Praat), speakers with WavLM; the subject is the voice that moves the subject's lips |
| Words | Whisper with word timings: speech rhythm (pauses, hesitations, rate, answer latency) and claim boundaries |
| Fusion | transparent weighted score (`radar/assets/signals.json`), logistic curve → index; control profile → **LIE**, improvisation profile → **FABRICATED** |

Rules of the analysis:

- **The index comes only from voice and expressions.** Word analysis, contradictions and content
  plausibility are grey notes marked *not in index*. Reports found online are a neutral reference
  ("See also: other reports disagree · 3 sources"), never a verdict.
- **Whole claims**: fragments Whisper splits mid-sentence ("… from dishwashers. To fix the military
  hardware, because …") are joined into one claim.
- **Who is speaking**: the face counts only when the speaker is in view and, with several faces,
  clearly the one moving the lips; otherwise the claim is judged on the voice (*VOICE ONLY*). Other
  people in view get a visible-emotion label (doubt, disbelief, anger, joy…), never in the index.
- **Speaking context** for every claim — reading a text, prepared speech, rally, attack, answer,
  unexpected question, conversation — with its own baseline, row weights and sensitivity
  (`contexts` in `signals.json`). Read or rehearsed delivery flattens the scale towards the centre,
  so it is widened around the person's usual score. The context can be set by hand on each claim.
- **Leaks**: the index also runs over 3-second windows compared with windows of the same person; a
  peak that lasts at least two windows becomes the claim's verdict ("Leak at 0:51–0:54").
- **Baseline**: for files, the whole video of the person, per context, built before any claim is judged;
  live, it grows claim by claim.

## OSINT kit

The same interface has a dashboard and a “Tools” menu with verification tools next to the radar. Each one gives a
status, signals, findings on the material, a 3D reconstruction to check by eye, and the same outputs (HTML page,
side-by-side video, clips, data package). Everything they say is a lead for a person to verify, not evidence.

| Tool | What it does |
|---|---|
| Shredded pages | Puts strips or confetti back together from a scan; you lock the pairs that read well and it solves the rest |
| Damaged writing | Faded, stained, burnt or blurred text: enhanced versions, readings, optional guesses of a model in [brackets] |
| Where & when | Sounds, mains hum, several aircraft heard together (separated and playable), position and start time from two or more of them searched in the flights of the whole world (adsb.lol archive) or in your tracks, shadows and sun, recorded weather, your observations, optional model hypotheses with web searches |
| Metadata | Device, time, place and software a photo or video declares |
| Image provenance | Key frames for reverse search engines, matches with the material on this PC, differences between versions |
| Media forensics | Noise, error level, copied areas, spectrum, optional neural detectors |
| Signs & plates | Signs and number plates, confirmed across frames |
| Face cross-reference | Finds the people of your reference photos in your videos; it does not search faces on the web |
| Pen trajectory | A hand writing: the pen tip, the trajectory, the strokes and likely letters |
| Keyboard fingers | The finger over a phone keyboard: the taps, the grid and the likely letters |
| Keyboard sounds | The clicks of the keys: how many, how fast, where the words break |
| Body language | Posture, gestures and self-touches, with marked hypotheses |
| Microexpressions | Brief involuntary expressions (<500 ms) the naked eye misses |
| Voice stress | Jitter, shimmer, HNR, fillers and pauses against the person's baseline |
| Gait analysis | Step frequency, stride, asymmetry and the point of entry and exit |
| Screen forensics | Windows, system clock, cursor and taskbar from a screen recording |
| Document layout | Fields, stamps, signatures and font |
| Image geo-check | Sky, shadow and weather coherence with the declared place and time |

**Place from what is seen** (inside Where & when): the picture is segmented and searched for objects that help place
it; a vision model (your choice, route “Location hypotheses”) may propose hypotheses and a map query; the query — an
anchor such as a school, and what lies beyond it at rough distances — is searched on OpenStreetMap in every viewing
direction, with a predicted view for the best candidates; four or more points marked on both picture and map give the
camera position and an estimate of the floor. Candidates are leads: the map is incomplete (sheds and small buildings
are often missing) and similar places are common.

**More ways to place a picture** (all inside Where & when):
- *Cut out every object* (SAM2): each cut-out has buttons that copy it and open Yandex or Google Lens for you to paste;
  with your own Google Vision key (secret `google_vision`) the official web detection runs automatically. People are not
  cut out and faces are blurred.
- *Named clues*: a chain, a bus or tram line, a place or street name, a hydrant type are looked up on OpenStreetMap, and
  the areas where they meet are ranked.
- *Skyline*: with mountains or hills, the outline of the horizon is matched against terrain heights (tested on synthetic
  terrain only).
- *Investigate by itself*: detectors and segmentation describe the picture in text, a model assigned to “Location
  hypotheses” (no vision needed) chooses what to search (tested with a stand-in only).
- *Street-level comparison*: pictures from Google Street View or Mapillary (your keys) or your screenshots are matched
  point by point. A night picture from high up against a daytime street picture does not stand out from chance.

**Position from aircraft**: with three fly-bys and the time of day known within an hour, or six with no hint, the
worldwide search found the right place in tests built on real flights (with simulated measurements). With three and
no time, many places fit equally well.

Sound recognition (about 350 MB) and the neural detectors (about 1 GB) are downloaded from Hugging Face the first
time you tick them. Optional network calls, only when ticked: open-meteo.com (weather), web search (model
hypotheses), the adsb.lol flight archive (position from aircraft, about 3 GB per day). The LLM routes “Location hypotheses” and “Damaged writing” are in Settings.

The automatic order of shredded strips is a starting point: many cuts fall between letters and leave no clue, so
expect to finish it by hand.

## Requirements

- **Windows 10 or 11** (window and app-audio capture are Windows-only; file, link and webcam analysis
  use cross-platform libraries but are tested on Windows only).
- **NVIDIA GPU** recommended (Whisper large-v3 runs on the GPU; on CPU it is slow).
- **Python 3.10–3.12** (developed on 3.10), **Node.js 20+**, **FFmpeg** on the PATH, **Git**.
- **Microsoft Edge** (the exported videos are rendered through it).
- Optional: **.NET 8** (app-audio capture; a built copy is in the release), **Flutter** (to build the
  phone app; the APK is in the release).

## Install

```powershell
git clone https://github.com/nuspy/deception-radar
cd deception-radar
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 1. PyTorch for your GPU first (see https://pytorch.org/get-started/locally/), for example:
pip install torch --index-url https://download.pytorch.org/whl/cu128

# 2. Deception Radar and its dependencies
pip install -e .
pip install --no-deps silero-vad

# 3. Models: face, hands, face identity, Whisper large-v3 and small (about 3.5 GB in all)
python tools/download_models.py

# 4. The web interface, the HTML page renderer and the phone page
cd ui
npm ci
npm run build
npx vite build --config vite.mobile.config.ts
cd ..
```

App-audio capture (to analyse a Teams, Zoom or WhatsApp window with its own sound): unzip
`audiocap-win-x64.zip` from the [latest release](https://github.com/nuspy/deception-radar/releases/latest)
into `connectors/audiocap/bin/` (needs the .NET 8 runtime), or build it:

```powershell
dotnet publish connectors\audiocap -c Release -o connectors\audiocap\bin
```

## Use

```powershell
python -m radar serve --open          # http://127.0.0.1:7340
```

On Windows, `.\start.ps1` does the same in one step: it creates the virtual environment, downloads the
models the first time, starts the server and opens the browser (`-NoBrowser` to keep the browser closed,
`-Port` for another port).

1. **Who is it?** Pick a person profile, or leave *Unknown person*.
2. Choose a source: drop a video, paste a link, start the webcam, choose an app window, pair the phone.
3. Watch the console. The first claims build the baseline; verdicts lock as claims end.
4. **Evidence index**: every claim with its signals (measured value, baseline, weight), replay,
   your judgement and notes, and five 0–100 sliders for your own perception (truthful, knowing lie,
   made up, unconvinced, not informed). Your ratings train the person's profile.
5. **Verify & export**: side-by-side video, HTML page, clips video; optional content plausibility and
   other reports (needs an LLM route, below).

Command line:

```powershell
python -m radar analyze <file or link> [--name "..."]
python -m radar export <session> video|html|clips
python -m radar plausibility <session>
python -m radar factcheck <session> [--all] [--claims 3,7]
```

Sessions are saved in `sessions/`; settings in `%LOCALAPPDATA%\deception-radar\`.

### Sites that want you signed in

Instagram and private Facebook posts need a signed-in browser: **Settings → Video links** → choose
the browser where you are signed in (Firefox works best; Edge and Chrome must be closed while Argus
reads the session). The session is read only to download the video you give, on your PC.

### Phone

Install the APK from the [release](https://github.com/nuspy/deception-radar/releases/latest) (or
build it: `powershell -File tools\build_mobile.ps1`). Scan the pairing code on the PC home page.
Then: stream the phone camera to the PC, analyse on the phone with **Argus Lite**, or send a phone
video or a link to the PC. The app is in Android's **Share** menu: share a reel or a post from
Facebook, Instagram, YouTube, TikTok, or a video from the gallery or WhatsApp, and the PC analysis
opens. Phone and PC must reach each other (same Wi-Fi, or a VPN such as Tailscale). The iOS code is
there but must be built on a Mac.

### Browser extension (web meetings)

Unzip `deception-radar-extension.zip` from the release, or use `connectors/extension`, and load it
in Chrome or Edge (*Extensions → Developer mode → Load unpacked*). In Meet, Teams, Zoom web, Webex,
Jitsi or Whereby, pick a participant: the radar opens in the side panel.

### Lip reading (optional)

Third-party research models read the lips of each face: **Auto-AVSR** for English (about 19 words in
100 wrong on its benchmark) and **KAIST** models for Italian, Spanish, French and Portuguese (about
46–58 in 100 wrong). Their licenses allow only research, private study and non-commercial use, so they
are not part of this repository: **the app downloads them from their authors** (GitHub, the author's
Hugging Face Space, the authors' Dropbox) once you accept their terms, on the **Lip reading** page →
*Download the lip reading models*. Or from the command line:

```powershell
python tools/install_lipreading.py --accept-terms --lang en,it,es,fr,pt
```

Then, in **Verify & export → Read lips** (or `python -m radar lipread <session>`), four uses, all
outside the index:

- **Lips against voice**: what the lips say beside what was heard, and a note where they disagree far
  more than usual in that video (dubbing, editing, another person speaking).
- **Who is speaking**: with several faces, the face whose lips say the words heard; only that face
  counts for the claim.
- **Off-mic**: other people in view whose lips move while they are not heard: their words as a caption
  above their face.
- **No sound**: where the subject's lips move and nothing was heard, the words become a claim marked
  *lip-read*, judged on the face.

The **Lip reading** page reads one person over the whole video (or a range), stretch by stretch,
beside the video, with subtitles (.srt) and text to download.

**Lip reading on its own**, without the deception radar: on the **Lip reading** page choose a video or
paste a link. Only the faces are tracked, the language is recognised from the audio, and the lips of
the person on screen the longest are read; choose the others afterwards. No voice analysis, no
verdicts. On the phone, the **Lip reading** tab records with the camera, takes a video from the gallery
or a link, and the PC reads it; from any app, share a video or a post to **Lip reading**.

### LLMs (optional)

Without an LLM the radar works fully (the index never uses one). In **Settings → Routing** each
function — live explanation, language cues, contradictions, detailed explanation, verifiable claims,
other-reports comparison, content plausibility, second opinion — goes **directly** to a provider of
[llmswitch](https://github.com/nuspy/llmswitch) (`/llm`) or **through an agent** (A2A or an
OpenAI-style API). `RADAR_NO_LLM=1` switches every LLM call off.

### MCP server (optional)

The OSINT kit is also exposed as an MCP server (`radar/mcp_server.py`, `mcp_server.cmd`): every OSINT tool
becomes a tool an MCP client such as TaDaMoo can call — list the tools, run one on a file of the PC, list
the cases, read a result. It runs over stdio:

```powershell
python -m radar.mcp_server        # or double-click mcp_server.cmd
```

## Tests

```powershell
pip install -e .[test]
python -m pytest                              # engine parts
python e2e/run_gui_tests.py --no-llm          # the real app driven from its GUI
```

The GUI tests start the app, act on the real controls, check the calls received by the engine and
open a review page with screenshots. They need your own clips in `testdata/` (`clip60.mp4`, a
one-minute video of a person speaking, and `fake_cam.y4m` / `fake_mic.wav` for the fake webcam).

## Layout

```
radar/        engine (engine.py), sources (ingest/), face (video/), voice (audio/), words (text/),
              fusion (fusion/), LLM routes (llm/), other reports (factcheck/), OSINT kit (osint/),
              MCP server (mcp_server.py), outputs (export/), connectors (connectors/), people
              (profiles.py), server (server/)
ui/           web interface (React), HTML page (src/report), export renderer (src/export),
              phone page and Argus Lite (src/mobile, src/lite)
mobile/       Flutter app
connectors/   browser extension, audiocap (C#, per-process audio capture)
tools/        model download, phone app build, session tools
e2e/, tests/  tests
```

## Limits, said plainly

- Research on deception from behaviour finds weak signals that transfer poorly between people and
  situations. No number shown is a measured probability.
- People reading a prepared text, or trained to speak in public, show few cues even when the content
  is false; the radar widens the scale for them, which also widens its mistakes.
- Micro-expressions at 25–30 frames per second and pulse from compressed video are indicative only.

## License

[Deception Radar Community and Commercial License](LICENSE): free for individuals and for
organisations under USD 10 million annual revenue; a commercial license is needed above that, and
for offering the analysis as a hosted service. Third-party components keep their own licenses
([THIRD_PARTY_LICENSES](THIRD_PARTY_LICENSES)).

© 2026 Andrea Taini
