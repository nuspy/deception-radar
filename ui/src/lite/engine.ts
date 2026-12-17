// Argus Lite: l'analisi ridotta che gira nel telefono (o in un browser) senza il PC.
//
// Volto: MediaPipe Face Landmarker per il web (478 punti, 52 coefficienti, posa) sul video della
// fotocamera. Voce: onda, altezza (YIN), VAD a energia, in WebAudio. Parole: riconoscimento vocale
// del telefono (dal guscio Flutter con `window.argusSpeech`, o Web Speech API dove c'è).
// Fusione: la stessa del motore (signals.json), con i segnali che qui si possono misurare.
// Tutto esce come eventi del motore, così la console li disegna nello stesso modo.
import { FaceLandmarker, FilesetResolver } from "@mediapipe/tasks-vision";
import { MESH } from "../core/mesh";
import type { Timeline } from "../core/timeline";
import type { Claim, MicroEvt } from "../core/types";
import { Baseline, score, type ScoreResult } from "./scorer";
import { textFeatures } from "./lexicon";

const SUB = MESH.subset;
const BS_NAMES = ["_neutral", "browDownLeft", "browDownRight", "browInnerUp", "browOuterUpLeft", "browOuterUpRight", "cheekPuff",
  "cheekSquintLeft", "cheekSquintRight", "eyeBlinkLeft", "eyeBlinkRight", "eyeLookDownLeft", "eyeLookDownRight", "eyeLookInLeft",
  "eyeLookInRight", "eyeLookOutLeft", "eyeLookOutRight", "eyeLookUpLeft", "eyeLookUpRight", "eyeSquintLeft", "eyeSquintRight",
  "eyeWideLeft", "eyeWideRight", "jawForward", "jawLeft", "jawOpen", "jawRight", "mouthClose", "mouthDimpleLeft", "mouthDimpleRight",
  "mouthFrownLeft", "mouthFrownRight", "mouthFunnel", "mouthLeft", "mouthLowerDownLeft", "mouthLowerDownRight", "mouthPressLeft",
  "mouthPressRight", "mouthPucker", "mouthRight", "mouthRollLower", "mouthRollUpper", "mouthShrugLower", "mouthShrugUpper",
  "mouthSmileLeft", "mouthSmileRight", "mouthStretchLeft", "mouthStretchRight", "mouthUpperUpLeft", "mouthUpperUpRight",
  "noseSneerLeft", "noseSneerRight"];
const BS: Record<string, number> = Object.fromEntries(BS_NAMES.map((n, i) => [n, i]));
const MICRO: [string, string[], string, boolean][] = [
  ["brow lowerer", ["browDownLeft", "browDownRight"], "brows", false],
  ["inner brow raise", ["browInnerUp"], "brows", false],
  ["outer brow raise", ["browOuterUpLeft", "browOuterUpRight"], "brows", false],
  ["nose wrinkle", ["noseSneerLeft", "noseSneerRight"], "nose", false],
  ["eye squint", ["eyeSquintLeft", "eyeSquintRight"], "eyes", false],
  ["lip press", ["mouthPressLeft", "mouthPressRight"], "mouth", true],
  ["lip corner depressor", ["mouthFrownLeft", "mouthFrownRight"], "mouth", true],
];

interface F { t: number; bs: Float32Array; yaw: number; pitch: number; gx: number; gy: number }

function median(a: number[]): number {
  if (!a.length) return 0;
  const s = [...a].sort((x, y) => x - y);
  return s[Math.floor(s.length / 2)];
}

export interface LiteOptions {
  wasmBase: string;
  modelUrl: string;
  thresholds?: { attention: number; lie: number };
  baselineSeconds?: number;
}

export class LiteEngine {
  tl: Timeline;
  opts: LiteOptions;
  landmarker: FaceLandmarker | null = null;
  video: HTMLVideoElement | null = null;
  stream: MediaStream | null = null;
  ctx: AudioContext | null = null;
  t0 = 0;
  frames: F[] = [];
  pitch: [number, number][] = [];
  segments: { start: number; end: number | null; words?: number }[] = [];
  claims: Claim[] = [];
  baseline = new Baseline();
  last: ScoreResult | null = null;
  running = false;
  private waveI = 0;
  private noise = -60;
  private silentSince = 0;
  private speaking = false;
  private pending: { text: string; at: number }[] = [];
  private rec: MediaRecorder | null = null;
  chunks: Blob[] = [];
  private raf = 0;
  private lastMicro = 0;
  private recog: any = null;

  constructor(tl: Timeline, opts: LiteOptions) {
    this.tl = tl;
    this.opts = opts;
  }

  now(): number {
    return (performance.now() - this.t0) / 1000;
  }

  async init(): Promise<void> {
    const files = await FilesetResolver.forVisionTasks(this.opts.wasmBase);
    this.landmarker = await FaceLandmarker.createFromOptions(files, {
      baseOptions: { modelAssetPath: this.opts.modelUrl, delegate: "GPU" },
      runningMode: "VIDEO", numFaces: 1, outputFaceBlendshapes: true, outputFacialTransformationMatrixes: true,
    });
  }

  async start(video: HTMLVideoElement, stream: MediaStream, record = true): Promise<void> {
    this.video = video;
    this.stream = stream;
    this.t0 = performance.now();
    this.running = true;
    this.tl.live = true;
    this.status("Argus Lite running on this device");
    this.faceLoop();
    this.audio(stream);
    this.speech();
    if (record && (window as any).MediaRecorder) {
      try {
        this.rec = new MediaRecorder(stream, { mimeType: MediaRecorder.isTypeSupported("video/mp4") ? "video/mp4" : "video/webm" });
        this.rec.ondataavailable = (e) => e.data.size && this.chunks.push(e.data);
        this.rec.start(1000);
      } catch {
        this.rec = null;
      }
    }
  }

  stop(): void {
    this.running = false;
    cancelAnimationFrame(this.raf);
    this.rec?.state === "recording" && this.rec.stop();
    this.ctx?.close();
    try { this.recog?.stop(); } catch { /* già fermo */ }
    (window as any).argusSpeechStop?.();
    this.closeSegment(this.now());
    this.flush(true);
    this.tl.apply({ type: "done", duration: this.now() });
  }

  recording(): Blob | null {
    return this.chunks.length ? new Blob(this.chunks, { type: this.chunks[0].type }) : null;
  }

  private status(detail: string) {
    this.tl.apply({ type: "status", processes: [
      { id: "face", label: "Face landmarks (MediaPipe web)", state: "running", count: this.frames.length, rate: 0, latency_ms: null, detail, queue: 0 },
      { id: "voice", label: "Voice (WebAudio, YIN pitch)", state: "running", count: this.pitch.length, rate: 0, latency_ms: null, detail: this.speaking ? "speaking" : "silence", queue: 0 },
      { id: "stt", label: "Speech recognition (device)", state: this.recog || (window as any).argusSpeechStart ? "running" : "off", count: this.claims.length, rate: 0, latency_ms: null, detail: "", queue: 0 },
      { id: "fusion", label: "Fusion (same weights as Argus)", state: "running", count: this.claims.filter((c) => c.verdict).length, rate: 0, latency_ms: null, detail: "", queue: 0 },
    ] });
  }

  // --- volto ------------------------------------------------------------------

  private faceLoop() {
    let lastTs = -1;
    const step = () => {
      if (!this.running) return;
      this.raf = requestAnimationFrame(step);
      const v = this.video!;
      if (!this.landmarker || v.readyState < 2 || v.currentTime === lastTs) return;
      lastTs = v.currentTime;
      const t = this.now();
      const res = this.landmarker.detectForVideo(v, performance.now());
      const lm = res.faceLandmarks?.[0];
      if (!lm) {
        this.tl.apply({ type: "frame", t, subj: -1, faces: [], pts: null });
        return;
      }
      const bs = new Float32Array(52);
      for (const c of res.faceBlendshapes?.[0]?.categories ?? []) {
        const i = BS[c.categoryName];
        if (i !== undefined) bs[i] = c.score;
      }
      const m = res.facialTransformationMatrixes?.[0]?.data;
      let yaw = 0, pitch = 0;
      if (m) {
        const r = (row: number, col: number) => m[col * 4 + row];
        pitch = (Math.atan2(r(2, 1), r(2, 2)) * 180) / Math.PI;
        yaw = (Math.atan2(-r(2, 0), Math.hypot(r(0, 0), r(1, 0))) * 180) / Math.PI;
      }
      const W = v.videoWidth, H = v.videoHeight;
      const P = (i: number) => [lm[i].x * W, lm[i].y * H];
      const eye = (outer: number, inner: number, up: number, down: number, iris: number, flip: boolean) => {
        const a = P(outer), b = P(inner), ir = P(iris), u1 = P(up), d1 = P(down);
        const ax = b[0] - a[0], ay = b[1] - a[1];
        const wdt = Math.hypot(ax, ay) || 1;
        const ux = ax / wdt, uy = ay / wdt;
        const mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2;
        let gx = ((ir[0] - mx) * ux + (ir[1] - my) * uy) / (wdt / 2);
        const lx = (u1[0] + d1[0]) / 2, ly = (u1[1] + d1[1]) / 2;
        let gy = ((ir[0] - lx) * -uy + (ir[1] - ly) * ux) / (wdt / 2);
        if (flip) { gx = -gx; gy = -gy; }
        return [gx, gy];
      };
      const e1 = eye(33, 133, 159, 145, 468, false), e2 = eye(263, 362, 386, 374, 473, true);
      const f: F = { t, bs, yaw, pitch, gx: (e1[0] + e2[0]) / 2, gy: (e1[1] + e2[1]) / 2 };
      this.frames.push(f);
      if (this.frames.length > 30 * 60 * 30) this.frames.splice(0, 30 * 60);
      const pts = new Int16Array(SUB.length * 2);
      let x0 = 1, y0 = 1, x1 = 0, y1 = 0;
      SUB.forEach((idx, k) => {
        pts[k * 2] = Math.round(lm[idx].x * 10000);
        pts[k * 2 + 1] = Math.round(lm[idx].y * 10000);
      });
      for (const p of lm) { x0 = Math.min(x0, p.x); y0 = Math.min(y0, p.y); x1 = Math.max(x1, p.x); y1 = Math.max(y1, p.y); }
      this.tl.apply({ type: "frame", t, subj: 0, faces: [[0, x0, y0, x1, y1]], pts: b64(pts) });
      if (t - this.lastMicro > 0.5) {
        this.lastMicro = t;
        this.liveMicro(t);
        this.flush(false);
        this.status("Argus Lite running on this device");
      }
    };
    this.raf = requestAnimationFrame(step);
  }

  private series(a: number, b: number): F[] {
    return this.frames.filter((f) => f.t >= a && f.t <= b);
  }

  private channel(fr: F[], names: string[]): number[] {
    return fr.map((f) => names.reduce((s, n) => s + f.bs[BS[n]], 0) / names.length);
  }

  private micro(fr: F[], speaking: (t: number) => boolean): MicroEvt[] {
    if (fr.length < 8) return [];
    const out: MicroEvt[] = [];
    for (const [kind, names, zone, mouth] of MICRO) {
      const x = this.channel(fr, names);
      const n = Math.max(3, Math.round(fr.length / Math.max(0.5, fr[fr.length - 1].t - fr[0].t)) | 1);
      const r = x.map((v, i) => v - median(x.slice(Math.max(0, i - (n >> 1)), i + (n >> 1) + 1)));
      const s = median(r.map((v) => Math.abs(v - median(r)))) * 1.4826;
      const thr = Math.max(0.14, 4.5 * s);
      let i = 0;
      while (i < r.length) {
        if (r[i] > thr / 2) {
          let j = i;
          let peak = 0, kp = i;
          while (j < r.length && r[j] > thr / 2) { if (r[j] > peak) { peak = r[j]; kp = j; } j++; }
          const dur = fr[Math.min(j, fr.length - 1)].t - fr[i].t;
          // in un sorriso gli occhi si stringono: lì non è una micro-espressione
          const smiling = kind === "eye squint" && fr.slice(Math.max(0, i - 3), j + 3)
            .some((f) => (f.bs[BS.mouthSmileLeft] + f.bs[BS.mouthSmileRight]) / 2 > 0.3);
          if (peak >= thr && dur >= 0.1 && dur <= 0.5 && !(mouth && speaking(fr[i].t)) && !smiling) {
            out.push({ start: fr[i].t, end: fr[Math.min(j, fr.length - 1)].t, apex: fr[kp].t, kind, zone, amp: peak, dur });
          }
          i = j;
        } else i++;
      }
    }
    return out.sort((a, b) => a.start - b.start);
  }

  private blinks(fr: F[]): { start: number; end: number }[] {
    const b = fr.map((f) => (f.bs[BS.eyeBlinkLeft] + f.bs[BS.eyeBlinkRight]) / 2);
    const base = median(b);
    const on = Math.max(0.42, base + 0.22), off = Math.max(0.28, base + 0.1);
    const out: { start: number; end: number }[] = [];
    let st = -1;
    b.forEach((v, i) => {
      if (st < 0 && v > on) { st = i; while (st > 0 && b[st - 1] > off) st--; }
      else if (st >= 0 && v < off) {
        const d = fr[i].t - fr[st].t;
        if (d >= 0.03 && d <= 0.8) out.push({ start: fr[st].t, end: fr[i].t });
        st = -1;
      }
    });
    return out;
  }

  private isSpeaking = (t: number) => this.segments.some((s) => t >= s.start && (s.end == null || t <= s.end));

  private liveMicro(t: number) {
    const fr = this.series(t - 3.5, t);
    const last = this.tl.micro.length ? this.tl.micro[this.tl.micro.length - 1].apex : -1;
    for (const m of this.micro(fr, this.isSpeaking)) if (m.apex > last && m.apex <= t - 0.6) this.tl.apply({ type: "micro", ...m });
  }

  // --- voce -------------------------------------------------------------------

  private audio(stream: MediaStream) {
    if (!stream.getAudioTracks().length) return;
    const ctx = new AudioContext();
    this.ctx = ctx;
    const src = ctx.createMediaStreamSource(stream);
    const proc = ctx.createScriptProcessor(2048, 1, 1);
    const sr = ctx.sampleRate;
    const step = Math.round(sr * 0.02);
    let buf = new Float32Array(0);
    proc.onaudioprocess = (e) => {
      if (!this.running) return;
      const x = e.inputBuffer.getChannelData(0);
      const nb = new Float32Array(buf.length + x.length);
      nb.set(buf);
      nb.set(x, buf.length);
      buf = nb;
      const vals: number[] = [];
      while (buf.length >= Math.max(step, Math.round(sr * 0.04))) {
        const fr = buf.subarray(0, step);
        let s = 0;
        for (const v of fr) s += v * v;
        const db = 10 * Math.log10(s / fr.length + 1e-10);
        vals.push(Math.round(Math.min(1, Math.max(0, (db + 60) / 60)) * 255));
        const t = this.waveI * 0.02 + vals.length * 0.02;
        this.vad(db, t);
        if (this.speaking) {
          const f0 = yin(buf.subarray(0, Math.round(sr * 0.04)), sr);
          if (f0 > 0) this.pitch.push([t, f0]);
        }
        buf = buf.slice(step);
      }
      if (vals.length) {
        this.tl.apply({ type: "wave", i0: this.waveI, v: vals });
        this.waveI += vals.length;
      }
    };
    src.connect(proc);
    const mute = ctx.createGain();
    mute.gain.value = 0;
    proc.connect(mute).connect(ctx.destination);
  }

  private vad(db: number, t: number) {
    // rumore di fondo: segue i minimi, sale lentamente
    this.noise = db < this.noise ? db : this.noise + 0.02;
    const speech = db > Math.max(this.noise + 12, -52);
    if (speech) {
      this.silentSince = 0;
      if (!this.speaking) {
        this.speaking = true;
        this.segments.push({ start: Math.max(0, t - 0.1), end: null });
      }
    } else if (this.speaking) {
      if (!this.silentSince) this.silentSince = t;
      if (t - this.silentSince > 0.45) this.closeSegment(this.silentSince + 0.1);
    }
  }

  private closeSegment(t: number) {
    if (!this.speaking) return;
    this.speaking = false;
    const s = this.segments[this.segments.length - 1];
    s.end = t;
    if (s.end - s.start < 0.25) this.segments.pop();
    else this.tl.apply({ type: "segment", start: s.start, end: s.end, spk: 0 });
  }

  // --- parole -----------------------------------------------------------------

  private speech() {
    const w = window as any;
    w.argusSpeech = {
      partial: (text: string) => this.tl.apply({ type: "partial",
        start: this.segments.length ? this.segments[this.segments.length - 1].start : this.now(), text }),
      final: (text: string) => text.trim() && this.pending.push({ text: text.trim(), at: this.now() }),
    };
    if (w.argusSpeechStart) {
      w.argusSpeechStart();
      return;
    }
    const SR = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!SR) return;
    const r = new SR();
    r.continuous = true;
    r.interimResults = true;
    r.lang = navigator.language || "en-US";
    r.onresult = (e: any) => {
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i];
        if (res.isFinal) w.argusSpeech.final(res[0].transcript);
        else w.argusSpeech.partial(res[0].transcript);
      }
    };
    r.onend = () => this.running && r.start();
    try { r.start(); this.recog = r; } catch { /* nessun riconoscimento vocale */ }
  }

  /** Le frasi riconosciute diventano affermazioni; si chiudono quando c'è anche la coda dopo. */
  private flush(force: boolean) {
    const now = this.now();
    while (this.pending.length) {
      const p = this.pending.shift()!;
      // il tratto di parlato più vicino all'arrivo del testo
      const seg = [...this.segments].reverse().find((s) => s.start <= p.at) ?? { start: Math.max(0, p.at - 2), end: p.at };
      const end = seg.end ?? p.at;
      const words = p.text.split(/\s+/);
      const dur = Math.max(0.3, end - seg.start);
      const c: Claim = { id: this.claims.length, seg: this.segments.indexOf(seg as any), spk: 0, start: seg.start, end,
        text: p.text, status: "pending", role: "subject", verdict: null };
      (c as any)._words = words.map((wd, i) => ({ w: wd, s: seg.start + (i * dur) / words.length, e: seg.start + ((i + 1) * dur) / words.length }));
      this.claims.push(c);
      this.tl.apply({ type: "claim", id: c.id, start: c.start, end: c.end, text: c.text, spk: 0 });
    }
    for (const c of this.claims) {
      if (c.status === "pending" && (force || now >= c.end + 1.5)) this.finalize(c);
    }
    // indice dal vivo mentre si parla
    const open = this.speaking ? this.segments[this.segments.length - 1] : null;
    if (open && now - open.start > 0.8) {
      const { feat, det } = this.features(open.start, now, "", [], 0);
      const r = score(feat, det, this.baseline, this.th());
      this.tl.apply({ type: "live", t: now, start: open.start, p: r.p, rows: r.rows, zones: r.zones, label: r.label });
    }
  }

  private th() {
    return this.opts.thresholds ?? this.tl.meta.thresholds ?? { attention: 0.55, lie: 0.7 };
  }

  private features(a: number, b: number, text: string, words: { s: number; e: number }[], tail: number) {
    const feat: Record<string, number> = {};
    const det: Record<string, any> = { dur: Math.max(0.3, b - a) };
    const all = this.series(a - 1.5, b + tail + 0.6);
    const core = all.filter((f) => f.t >= a && f.t <= b);
    if (core.length >= 5) {
      const baseF = this.series(0, this.opts.baselineSeconds ?? 60);
      const gb = { yaw: median(baseF.map((f) => f.yaw)), pitch: median(baseF.map((f) => f.pitch)),
        gx: median(baseF.map((f) => f.gx)), gy: median(baseF.map((f) => f.gy)) };
      const av = core.map((f) => Math.abs(f.yaw - gb.yaw) > 15 || Math.abs(f.pitch - gb.pitch) > 15 ||
        Math.abs(f.gx - gb.gx) > 0.35 || Math.abs(f.gy - gb.gy) > 0.35);
      feat.avert_frac = av.filter(Boolean).length / av.length;
      det.avert_s = feat.avert_frac * (b - a);
      const gxs = core.map((f) => f.gx), gys = core.map((f) => f.gy);
      feat.gaze_std = Math.sqrt(variance(gxs) + variance(gys));
      const bl = this.blinks(all);
      const inCore = bl.filter((x) => x.start >= a && x.start <= b).length;
      feat.blink_rate = (inCore / Math.max(0.3, b - a)) * 60;
      det.blinks = inCore;
      feat.tail_blinks = bl.filter((x) => x.start > b && x.start <= b + tail).length;
      det.tail_blinks_n = feat.tail_blinks;
      const mic = this.micro(all, this.isSpeaking).filter((m) => m.apex >= a && m.apex <= b + tail);
      feat.micro_count = mic.length;
      det.micro_list = mic.slice(0, 3).map((m) => `${m.kind} ${m.dur.toFixed(2)} s`).join(", ") || "none";
      det.micro_zones = [...new Set(mic.map((m) => m.zone))];
      const mean = (names: string[]) => this.channel(core, names).reduce((x, y) => x + y, 0) / core.length;
      feat.lip_press = mean(["mouthPressLeft", "mouthPressRight"]);
      feat.brow_down = mean(["browDownLeft", "browDownRight"]);
      feat.brow_inner = mean(["browInnerUp"]);
      feat.nose = mean(["noseSneerLeft", "noseSneerRight"]);
      feat.asym = core.reduce((s, f) => s + (Math.abs(f.bs[BS.mouthSmileLeft] - f.bs[BS.mouthSmileRight]) +
        Math.abs(f.bs[BS.browOuterUpLeft] - f.bs[BS.browOuterUpRight]) + Math.abs(f.bs[BS.eyeSquintLeft] - f.bs[BS.eyeSquintRight])) / 3, 0) / core.length;
      const fake = core.filter((f) => (f.bs[BS.mouthSmileLeft] + f.bs[BS.mouthSmileRight]) / 2 > 0.35 &&
        (f.bs[BS.cheekSquintLeft] + f.bs[BS.cheekSquintRight]) / 2 < 0.15).length;
      feat.fake_smile = fake / core.length;
      det.fake_smile_s = feat.fake_smile * (b - a);
      const vel: number[] = [];
      for (let i = 1; i < core.length; i++) {
        const dt = Math.max(1e-3, core[i].t - core[i - 1].t);
        vel.push((Math.abs(core[i].yaw - core[i - 1].yaw) + Math.abs(core[i].pitch - core[i - 1].pitch)) / dt);
      }
      if (vel.length) feat.head_motion = median(vel.map((v) => Math.min(200, v)));
    }
    const p = this.pitch.filter(([t]) => t >= a && t <= b).map(([, f]) => f);
    const ref = median(this.baselinePitch());
    if (p.length >= 15 && ref > 0) {
      const st = p.map((f) => 12 * Math.log2(f / ref));
      feat.pitch_st = median(st);
      feat.pitch_var = Math.sqrt(variance(st));
      det.pct = (2 ** (feat.pitch_st / 12) - 1) * 100;
    }
    if (words.length >= 3) {
      const span = Math.max(0.3, b - a);
      feat.speech_rate = words.length / span;
    }
    const tf = textFeatures(text);
    Object.assign(feat, tf.feat);
    Object.assign(det, tf.det);
    return { feat, det };
  }

  private baselinePitch(): number[] {
    const until = this.opts.baselineSeconds ?? 60;
    const b = this.pitch.filter(([t]) => t <= until).map(([, f]) => f);
    return b.length > 30 ? b : this.pitch.map(([, f]) => f);
  }

  private finalize(c: Claim) {
    const words = (c as any)._words ?? [];
    const { feat, det } = this.features(c.start, c.end, c.text, words, 1.5);
    if (c.start < (this.opts.baselineSeconds ?? 60)) this.baseline.add(feat);
    const r = score(feat, det, this.baseline, this.th(), this.last);
    this.last = r;
    const progress: [number, number][] = [];
    for (let tau = c.start + 1; tau < c.end; tau += 0.5) {
      const pf = this.features(c.start, tau, "", [], 0);
      progress.push([tau, score(pf.feat, pf.det, this.baseline, this.th()).p]);
    }
    Object.assign(c, { status: "locked", verdict: { p: r.p, S: r.S, label: r.label, profile: r.profile }, rows: r.rows,
      zones: r.zones, explanation: r.explanation, contribs: r.contribs, progress, features: feat });
    this.tl.apply({ type: "verdict", claim: { ...c } });
  }
}

function variance(a: number[]): number {
  if (a.length < 2) return 0;
  const m = a.reduce((x, y) => x + y, 0) / a.length;
  return a.reduce((s, v) => s + (v - m) ** 2, 0) / a.length;
}

/** Altezza della voce con YIN (Hz, 0 se non è voce). */
function yin(x: Float32Array, sr: number): number {
  const minF = 70, maxF = 450;
  const tauMin = Math.floor(sr / maxF), tauMax = Math.min(Math.floor(sr / minF), Math.floor(x.length / 2));
  const d = new Float32Array(tauMax + 1);
  for (let tau = 1; tau <= tauMax; tau++) {
    let s = 0;
    for (let i = 0; i + tau < x.length / 2 + tauMax && i + tau < x.length; i++) {
      const v = x[i] - x[i + tau];
      s += v * v;
    }
    d[tau] = s;
  }
  let run = 0;
  for (let tau = 1; tau <= tauMax; tau++) {
    run += d[tau];
    d[tau] = run ? (d[tau] * tau) / run : 1;
  }
  for (let tau = tauMin; tau <= tauMax; tau++) {
    if (d[tau] < 0.15) {
      while (tau + 1 <= tauMax && d[tau + 1] < d[tau]) tau++;
      return sr / tau;
    }
  }
  return 0;
}

function b64(a: Int16Array): string {
  const u = new Uint8Array(a.buffer, a.byteOffset, a.byteLength);
  let s = "";
  for (let i = 0; i < u.length; i++) s += String.fromCharCode(u[i]);
  return btoa(s);
}
