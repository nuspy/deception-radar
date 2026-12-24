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
              fusion (fusion/), LLM routes (llm/), other reports (factcheck/), outputs (export/),
              connectors (connectors/), people (profiles.py), server (server/)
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
