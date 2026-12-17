// Cosa mostrare all'istante t: lo stesso calcolo per GUI, pagina HTML e video esportati.
import type { Claim, Label, Row } from "./types";
import type { Timeline } from "./timeline";

export type Phase = "idle" | "analysing" | "locked";

export interface ViewState {
  t: number;
  phase: Phase;
  eyebrow: string;
  label: Label | null;
  p: number | null;
  claim: Claim | null;
  claimText: string;
  rows: Row[];
  /** zone del volto in rosso, con intensità 0..1 */
  zones: Record<string, number>;
  /** tutta la rete in rosso (esito LIE/FABRICATED appena chiuso) */
  meshAlarm: number;
  why: string;
  external: string | null;
  frame: { pts: Int16Array; bbox: Int16Array | null } | null;
  tag: string | null;
}

export const ROW_ORDER = ["voice", "gaze", "blink", "micro", "rhythm", "face", "head", "hands", "pulse", "language", "consistency"];
const ROW_LABELS: Record<string, string> = {
  voice: "Voice", gaze: "Gaze", blink: "Blink", micro: "Micro-expression", rhythm: "Speech rhythm",
  face: "Expression", head: "Head", hands: "Hands", pulse: "Pulse", language: "Language", consistency: "Consistency",
};

export function emptyRows(value = "—"): Row[] {
  return ROW_ORDER.map((id) => ({ id, label: ROW_LABELS[id], value, level: "na" }));
}

function interp(progress: [number, number][] | undefined, t: number, fallback: number): number {
  if (!progress || !progress.length) return fallback;
  if (t <= progress[0][0]) return progress[0][1] * Math.max(0.2, (t - progress[0][0] + 1) / 1);
  for (let i = 1; i < progress.length; i++) {
    if (t <= progress[i][0]) {
      const [t0, p0] = progress[i - 1];
      const [t1, p1] = progress[i];
      return p0 + ((p1 - p0) * (t - t0)) / Math.max(1e-6, t1 - t0);
    }
  }
  return progress[progress.length - 1][1];
}

const EXT_TEXT: Record<string, string> = {
  contradicted: "Contradicted by",
  confirmed: "Confirmed by",
  "only aligned sources": "Only aligned sources:",
  mixed: "Partly supported by",
  "no public record": "No public record",
  "appears invented": "Appears invented",
};

export function externalLine(c: Claim | null): string | null {
  const x = c?.external_check;
  if (!x || x.outcome === "error") return null;
  const head = EXT_TEXT[x.outcome] ?? x.outcome;
  if (x.outcome === "no public record") return "No public record";
  if (x.outcome === "appears invented") return `Appears invented${x.summary ? ": " + x.summary : ""}`;
  const src = x.sources?.[0];
  const who = x.summary || [src?.publisher || src?.title, src?.date?.slice(0, 4)].filter(Boolean).join(", ");
  return `✓ ${head}${who ? " " + who : ""}`;
}

/**
 * `live`: true per una sessione dal vivo vista nell'ultimo istante (usa l'indice parziale del
 * tratto ancora aperto quando la frase non è ancora trascritta).
 */
export function deriveState(tl: Timeline, t: number, live = false): ViewState {
  const th = tl.meta.thresholds ?? { attention: 0.55, lie: 0.7 };
  const subj = tl.claims.filter((c) => c.role !== "other");
  let active: Claim | null = null;
  let last: Claim | null = null;
  for (const c of subj) {
    if (c.start <= t && t <= c.end) active = c;
    if (c.end < t && c.verdict && (!last || c.end > last.end)) last = c;
  }
  // dal vivo l'ultimo volto vale solo se è recente: se esce dall'inquadratura la rete sparisce
  const lf = live ? tl.latestFrame() : null;
  const frame = live ? (lf && tl.head - lf.t < 0.5 ? lf : null) : tl.frameAt(t);
  const zones: Record<string, number> = {};
  // micro-espressioni: la zona si accende per un attimo
  for (const m of tl.micro) {
    if (t >= m.start - 0.05 && t <= m.end + 0.7) {
      zones[m.zone] = Math.max(zones[m.zone] ?? 0, 1 - Math.max(0, t - m.end) / 0.8);
    }
  }
  const prevFlag = last?.verdict && (last.verdict.label === "LIE" || last.verdict.label === "FABRICATED");
  // il verdetto appena chiuso resta in vista qualche istante anche se la frase dopo è già cominciata:
  // altrimenti con un parlato fitto non si fa in tempo a leggerlo
  const hold = last && last.verdict && t - last.end < (prevFlag ? 3.0 : 1.5);

  // 1) una frase in corso
  if (active && (active.verdict || active.progress) && !hold) {
    const p = interp(active.progress, t, active.verdict?.p ?? 0.1);
    const raised = p >= th.attention;
    if (raised) for (const z of active.zones ?? []) zones[z] = Math.max(zones[z] ?? 0, 0.6 + 0.4 * Math.min(1, (p - th.attention) / 0.3));
    return {
      t, phase: "analysing", label: null, p, claim: active, claimText: active.text,
      eyebrow: raised ? "ATTENTION RAISED" : prevFlag ? "ATTENTION LOWERED" : "IS ANALYSING…",
      rows: active.rows ?? emptyRows("measuring…"), zones, meshAlarm: 0,
      why: raised ? (active.explanation_llm || active.explanation || "") : "",
      external: null, frame, tag: null,
    };
  }
  // 2) dal vivo, tratto aperto non ancora trascritto
  if (live && tl.liveRun && tl.head - tl.liveRun.t < 1.5 && !hold) {
    const r = tl.liveRun;
    const raised = r.p >= th.attention;
    if (raised) for (const z of r.zones) zones[z] = Math.max(zones[z] ?? 0, 0.8);
    return {
      t, phase: "analysing", label: null, p: r.p, claim: null, claimText: tl.partial?.text ? `“${tl.partial.text}”` : "…",
      eyebrow: raised ? "ATTENTION RAISED" : prevFlag ? "ATTENTION LOWERED" : "IS ANALYSING…",
      rows: r.rows, zones, meshAlarm: 0, why: "", external: null, frame, tag: null,
    };
  }
  // 3) l'ultimo esito, per qualche secondo dopo la fine della frase
  if (last && last.verdict && t - last.end < 9) {
    const v = last.verdict;
    const flagged = v.label === "LIE" || v.label === "FABRICATED";
    const age = t - last.end;
    if (flagged) for (const z of last.zones ?? []) zones[z] = Math.max(zones[z] ?? 0, 1);
    return {
      t, phase: "locked", label: v.label, p: v.p, claim: last, claimText: last.text, eyebrow: "VERDICT LOCKED",
      rows: last.rows ?? emptyRows(), zones, meshAlarm: flagged ? Math.max(0.35, 1 - age / 9) : 0,
      why: last.explanation_llm || last.explanation || "", external: externalLine(last), frame,
      tag: flagged ? v.label : null,
    };
  }
  return {
    t, phase: "idle", label: null, p: null, claim: null, claimText: "", eyebrow: "IS LISTENING",
    rows: emptyRows(), zones, meshAlarm: 0, why: "", external: null, frame, tag: null,
  };
}

export function labelColor(label: Label | null, p: number | null, th = { attention: 0.55, lie: 0.7 }): string {
  if (label === "LIE") return "red";
  if (label === "FABRICATED") return "amber";
  if (label === "GENUINE") return "green";
  if (label === "UNCERTAIN") return "cyan";
  if (p != null && p >= th.attention) return "red";
  return "cyan";
}

export function fmtTime(s: number): string {
  if (!isFinite(s)) return "0:00";
  const m = Math.floor(s / 60);
  const r = Math.floor(s % 60);
  return `${m}:${r.toString().padStart(2, "0")}`;
}

export function pct(p: number | null): string {
  return p == null ? "—" : `${(p * 100).toFixed(p >= 0.995 || p < 0.1 ? 1 : 0)}%`;
}
