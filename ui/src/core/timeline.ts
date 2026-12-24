// Il timeline lato client: l'istantanea del motore più gli eventi dal vivo.
import { K } from "./mesh";
import type { Claim, GazeLook, GazePerson, LiveRun, MicroEvt, OffMic, OtherFace, Process, TimelineJSON, Word } from "./types";

export function b64bytes(b64: string): Uint8Array {
  if (!b64) return new Uint8Array(0);
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export function b64i16(b64: string): Int16Array {
  const u = b64bytes(b64);
  return new Int16Array(u.buffer, u.byteOffset, Math.floor(u.byteLength / 2));
}

export function lowerBound(arr: ArrayLike<number>, x: number): number {
  let lo = 0;
  let hi = arr.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (arr[mid] < x) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

export class Timeline {
  meta: TimelineJSON["meta"];
  ft: number[] = [];
  pts: Int16Array[] = [];
  bbox: (Int16Array | null)[] = [];
  wave: Uint8Array = new Uint8Array(0);
  waveLen = 0;
  waveStep = 0.02;
  words: Word[] = [];
  segments: TimelineJSON["segments"] = [];
  speakers: Record<string, boolean> = {};
  claims: Claim[] = [];
  micro: MicroEvt[] = [];
  /** altre persone inquadrate: riquadro ed emozione ogni mezzo secondo (fuori indice) */
  others: OtherFace[] = [];
  gaze: GazeLook[] = [];
  gazePeople: GazePerson[] = [];
  /** chi parla fuori microfono, letto dalle labbra (fuori indice) */
  offmic: OffMic[] = [];
  blinks: TimelineJSON["blinks"] = [];
  pcurve: [number, number][] = [];
  live = false;
  done = false;
  liveRun: LiveRun | null = null;
  partial: { start: number; text: string } | null = null;
  processes: Process[] = [];
  status: Record<string, unknown> = {};
  /** istante più avanzato che il motore ha già elaborato */
  head = 0;
  version = 0;

  constructor(j: TimelineJSON) {
    this.meta = j.meta;
    this.load(j);
  }

  load(j: TimelineJSON) {
    this.meta = j.meta;
    this.ft = j.frames.t.slice();
    const all = b64i16(j.frames.pts);
    const bb = b64i16(j.frames.bbox);
    this.pts = [];
    this.bbox = [];
    for (let i = 0; i < this.ft.length; i++) {
      this.pts.push(all.subarray(i * K * 2, (i + 1) * K * 2));
      this.bbox.push(bb.length ? bb.subarray(i * 4, i * 4 + 4) : null);
    }
    const w = b64bytes(j.wave);
    this.wave = new Uint8Array(Math.max(4096, w.length * 2));
    this.wave.set(w);
    this.waveLen = w.length;
    this.waveStep = j.wave_step || 0.02;
    this.words = j.words.slice();
    this.segments = j.segments.slice();
    this.speakers = { ...j.speakers };
    this.claims = j.claims.slice();
    this.micro = j.micro.slice();
    this.others = (j.others ?? []).slice();
    this.gaze = (j.gaze ?? []).slice();
    this.gazePeople = (j.gaze_people ?? []).slice();
    this.offmic = (j.offmic ?? []).slice();
    this.blinks = j.blinks.slice();
    this.pcurve = j.pcurve.slice();
    this.live = j.live;
    this.done = j.done;
    this.head = Math.max(this.ft.length ? this.ft[this.ft.length - 1] : 0, this.waveLen * this.waveStep);
    if (this.done) this.head = Math.max(this.head, this.meta.duration || 0);
    this.version++;
  }

  /** Applica un evento del motore. Ritorna true se cambia qualcosa di visibile. */
  apply(e: any): boolean {
    switch (e.type) {
      case "frame": {
        if (e.pts && (this.ft.length === 0 || e.t > this.ft[this.ft.length - 1])) {
          this.ft.push(e.t);
          this.pts.push(b64i16(e.pts));
          const f = (e.faces as number[][]).find((x) => x[0] === e.subj);
          this.bbox.push(f ? Int16Array.from(f.slice(1).map((v) => Math.round(v * 10000))) : null);
        }
        this.head = Math.max(this.head, e.t);
        return true;
      }
      case "wave": {
        const v: number[] = e.v;
        const need = e.i0 + v.length;
        if (need > this.wave.length) {
          const n = new Uint8Array(Math.max(need, this.wave.length * 2));
          n.set(this.wave.subarray(0, this.waveLen));
          this.wave = n;
        }
        this.wave.set(v, e.i0);
        this.waveLen = Math.max(this.waveLen, need);
        this.head = Math.max(this.head, this.waveLen * this.waveStep);
        return true;
      }
      case "segment":
        this.segments.push({ start: e.start, end: e.end, spk: e.spk });
        return false;
      case "words":
        this.words.push(...e.words);
        this.words.sort((a, b) => a.s - b.s);
        this.partial = null;
        this.version++;
        return true;
      case "partial":
        this.partial = { start: e.start, text: e.text };
        return true;
      case "claim": {
        if (!this.claims.find((c) => c.id === e.id)) {
          this.claims.push({ id: e.id, seg: -1, spk: e.spk, start: e.start, end: e.end, text: e.text,
            status: "pending", role: null, verdict: null });
          this.claims.sort((a, b) => a.id - b.id);
          this.version++;
        }
        return true;
      }
      case "verdict":
      case "claim_update": {
        const c: Claim = e.claim;
        const i = this.claims.findIndex((x) => x.id === c.id);
        if (i >= 0) this.claims[i] = { ...this.claims[i], ...c };
        else this.claims.push(c);
        if (c.verdict && c.progress) {
          for (const p of c.progress) this.pcurve.push(p);
          this.pcurve.push([c.end, c.verdict.p]);
          this.pcurve.sort((a, b) => a[0] - b[0]);
        }
        this.version++;
        return true;
      }
      case "claim_fields": {
        const c = this.claims.find((x) => x.id === e.id);
        if (c) Object.assign(c, e);
        this.version++;
        return true;
      }
      case "micro":
        this.micro.push(e as MicroEvt);
        return true;
      case "blink":
        this.blinks.push(e);
        return false;
      case "live":
        this.liveRun = e as LiveRun;
        this.pcurve.push([e.t, e.p]);
        return true;
      case "status":
        this.processes = e.processes;
        this.status = e;
        return true;
      case "done":
        this.done = true;
        this.live = false;
        this.head = Math.max(this.head, e.duration || 0);
        this.meta = { ...this.meta, duration: e.duration || this.meta.duration, status: "done" };
        this.version++;
        return true;
      default:
        return false;
    }
  }

  /** Le altre persone inquadrate all'istante t (la voce più vicina per ciascuna). */
  gazeAt(t: number): GazeLook[] {
    const out: GazeLook[] = [];
    const seen = new Set<number>();
    const i0 = lowerBound(this.gaze.map((g) => g.t), t - 0.3);
    for (let i = i0; i < this.gaze.length && this.gaze[i].t <= t + 0.3; i++) {
      const g = this.gaze[i];
      if (!seen.has(g.person)) {
        seen.add(g.person);
        out.push(g);
      }
    }
    return out;
  }

  othersAt(t: number): OtherFace[] {
    const best = new Map<number, OtherFace>();
    const i0 = lowerBound(this.others.map((o) => o.t), t - 0.3);
    for (let i = i0; i < this.others.length && this.others[i].t <= t + 0.3; i++) {
      const o = this.others[i];
      const cur = best.get(o.p);
      if (!cur || Math.abs(o.t - t) < Math.abs(cur.t - t)) best.set(o.p, o);
    }
    return [...best.values()];
  }

  frameAt(t: number): { pts: Int16Array; bbox: Int16Array | null; t: number } | null {
    if (!this.ft.length) return null;
    let i = lowerBound(this.ft, t);
    if (i >= this.ft.length) i = this.ft.length - 1;
    if (i > 0 && Math.abs(this.ft[i - 1] - t) < Math.abs(this.ft[i] - t)) i--;
    if (Math.abs(this.ft[i] - t) > 0.25) return null;
    return { pts: this.pts[i], bbox: this.bbox[i], t: this.ft[i] };
  }

  latestFrame() {
    const n = this.ft.length;
    return n ? { pts: this.pts[n - 1], bbox: this.bbox[n - 1], t: this.ft[n - 1] } : null;
  }

  waveRange(a: number, b: number): { values: Uint8Array; t0: number; step: number } {
    const i0 = Math.max(0, Math.floor(a / this.waveStep));
    const i1 = Math.min(this.waveLen, Math.ceil(b / this.waveStep));
    return { values: this.wave.subarray(i0, Math.max(i0, i1)), t0: i0 * this.waveStep, step: this.waveStep };
  }

  subjectClaims(): Claim[] {
    return this.claims.filter((c) => c.role === "subject" && c.verdict);
  }

  flagged(): Claim[] {
    return this.claims.filter((c) => c.verdict && (c.verdict.label === "LIE" || c.verdict.label === "FABRICATED"));
  }
}
