// Cosa mostrare all'istante t: lo stesso calcolo per GUI, pagina HTML e video esportati.
import type { Claim, GazeLook, Label, OffMic, OtherFace, Row } from "./types";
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
  /** tono di tutta la rete: verso +1 rosso (tratti che si avvicinano alla menzogna), verso -1 azzurro
   *  elettrico (tratti di chi dice il vero), 0 bianco */
  tone: number;
  why: string;
  external: string | null;
  frame: { pts: Int16Array; bbox: Int16Array | null } | null;
  tag: string | null;
  /** altre persone inquadrate con l'emozione visibile (mai nell'indice) */
  others: OtherFace[];
  gaze: GazeLook[];
  /** chi parla fuori microfono in questo istante, letto dalle labbra (mai nell'indice) */
  offmic: OffMic[];
  /** perché la frase si giudica dalla sola voce (chi parla non è inquadrato, più volti), o null */
  voiceOnly: string | null;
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

// Le altre notizie sono solo un rimando: non danno l'indice e non si presentano come verdetto
// (regola dell'utente, 17/12/2026: in tempo di guerra la propaganda degrada le notizie).
export const EXT_TEXT: Record<string, string> = {
  contradicted: "Other reports disagree",
  confirmed: "Other reports agree",
  "only aligned sources": "Reported only by aligned sources",
  mixed: "Other reports partly agree",
  "no public record": "No other reports found",
  "appears invented": "Not found in other reports",
  error: "Search failed",
};

export function externalLine(c: Claim | null): string | null {
  const x = c?.external_check;
  if (!x || x.outcome === "error") return null;
  const head = EXT_TEXT[x.outcome] ?? x.outcome;
  const n = x.sources?.length ?? 0;
  return `See also: ${head}${n ? ` · ${n} source${n === 1 ? "" : "s"}` : ""}`;
}

/**
 * `live`: true per una sessione dal vivo vista nell'ultimo istante (usa l'indice parziale del
 * tratto ancora aperto quando la frase non è ancora trascritta).
 */
/** Tono della rete dall'indice: rosso man mano che si avvicina alla soglia, azzurro quando è basso. */
export function toneFor(p: number, th: { attention: number; lie: number }): number {
  // tra low e high la rete resta bianca: né segni di menzogna né di sincerità (testo letto o recitato
  // parte da un minimo dell'indice proprio per questo)
  const low = th.attention * 0.6;
  const high = th.attention * 0.8;
  if (p >= high) return Math.min(1, (p - high) / Math.max(0.05, th.lie - high));
  if (p >= low) return 0;
  return -Math.min(1, (low - p) / Math.max(0.05, low));
}

export function deriveState(tl: Timeline, t: number, live = false): ViewState {
  const st = baseState(tl, t, live);
  const c = st.claim;
  const note = (c?.details as Record<string, unknown> | undefined)?.video_note as string | undefined;
  const speaking = st.phase === "analysing" || (st.phase === "locked" && c != null && t - c.end < 1.5);
  return {
    ...st,
    others: tl.othersAt(live ? tl.head : t),
    gaze: tl.gazeAt(live ? tl.head : t),
    offmic: tl.offmic.filter((o) => t >= o.start - 0.2 && t <= o.end + 1.5),
    voiceOnly: note || (!st.frame && speaking && tl.meta.has_video ? "speaker not in view: voice only" : null),
  };
}

function baseState(tl: Timeline, t: number, live: boolean): Omit<ViewState, "others" | "voiceOnly" | "offmic" | "gaze"> {
  const th = tl.meta.thresholds ?? { attention: 0.5, lie: 0.65 };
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
    let p = interp(active.progress, t, active.verdict?.p ?? 0.1);
    // a posteriori l'esito è noto: l'indice parziale (finestre corte, rumorose) scivola verso di esso
    // man mano che la frase procede, così la rete non resta rossa su una frase giudicata sincera
    // (solo le frasi brevi: in quelle lunghe la curva è già su finestre di 3 s e il verdetto ne è il picco)
    if (!live && active.verdict && active.end - active.start < 3.5) {
      const k = Math.min(1, Math.max(0, (t - active.start) / Math.max(0.5, active.end - active.start)));
      p = p * (1 - k) + active.verdict.p * k;
    }
    const raised = p >= th.attention;
    const tone = toneFor(p, th);
    // le zone dei segnali della frase si scaldano per prime, mentre l'indice sale verso la soglia
    if (tone > 0) for (const z of active.zones ?? []) zones[z] = Math.max(zones[z] ?? 0, Math.min(1, 0.25 + tone));
    return {
      t, phase: "analysing", label: null, p, claim: active, claimText: active.text,
      eyebrow: raised ? "ATTENTION RAISED" : prevFlag ? "ATTENTION LOWERED" : "IS ANALYSING…",
      rows: active.rows ?? emptyRows("measuring…"), zones, meshAlarm: 0, tone,
      why: raised ? (active.explanation_llm || active.explanation || "") : "",
      external: null, frame, tag: null,
    };
  }
  // 2) dal vivo, tratto aperto non ancora trascritto
  if (live && tl.liveRun && tl.head - tl.liveRun.t < 1.5 && !hold) {
    const r = tl.liveRun;
    const raised = r.p >= th.attention;
    const tone = toneFor(r.p, th);
    if (tone > 0) for (const z of r.zones) zones[z] = Math.max(zones[z] ?? 0, Math.min(1, 0.25 + tone));
    return {
      t, phase: "analysing", label: null, p: r.p, claim: null, claimText: tl.partial?.text ? `“${tl.partial.text}”` : "…",
      eyebrow: raised ? "ATTENTION RAISED" : prevFlag ? "ATTENTION LOWERED" : "IS ANALYSING…",
      rows: r.rows, zones, meshAlarm: 0, tone, why: "", external: null, frame, tag: null,
    };
  }
  // 3) l'ultimo esito, per qualche secondo dopo la fine della frase
  if (last && last.verdict && t - last.end < 9) {
    const v = last.verdict;
    const flagged = v.label === "LIE" || v.label === "FABRICATED";
    const age = t - last.end;
    if (flagged) for (const z of last.zones ?? []) zones[z] = Math.max(zones[z] ?? 0, 1);
    // GENUINE: azzurro elettrico che sfuma; UNCERTAIN: il tono del suo indice
    const fade = Math.max(0.3, 1 - age / 9);
    const tone = flagged ? 0 : v.label === "GENUINE" ? -0.9 * fade : toneFor(v.p, th) * fade;
    return {
      t, phase: "locked", label: v.label, p: v.p, claim: last, claimText: last.text, eyebrow: "VERDICT LOCKED",
      rows: last.rows ?? emptyRows(), zones, meshAlarm: flagged ? Math.max(0.35, 1 - age / 9) : 0, tone,
      why: last.explanation_llm || last.explanation || "", external: externalLine(last), frame,
      tag: flagged ? v.label : null,
    };
  }
  return {
    t, phase: "idle", label: null, p: null, claim: null, claimText: "", eyebrow: "IS LISTENING",
    rows: emptyRows(), zones, meshAlarm: 0, tone: 0, why: "", external: null, frame, tag: null,
  };
}

export function labelColor(label: Label | null, p: number | null, th = { attention: 0.5, lie: 0.65 }): string {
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
