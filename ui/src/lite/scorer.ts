// Fusione di livello 1, la stessa di radar/fusion/scorer.py, sugli stessi segnali (signals.json).
import cfgJson from "../../../radar/assets/signals.json";
import type { Contrib, Label, Row } from "../core/types";

interface Sig { id: string; row: string; feature: string; dir: "up" | "down"; profile: string; prior: [number, number]; zones: string[]; text: string }
const CFG = cfgJson as unknown as { calibration: Record<string, number>; rows: { id: string; label: string; weight: number; in_index?: boolean }[]; signals: Sig[] };
const ROW_W: Record<string, number> = Object.fromEntries(CFG.rows.map((r) => [r.id, r.weight]));
// l'indice viene solo da voce ed espressioni: le righe delle parole sono note
const IN_INDEX: Record<string, boolean> = Object.fromEntries(CFG.rows.map((r) => [r.id, r.in_index !== false]));

export class Baseline {
  values: Record<string, number[]> = {};
  add(feat: Record<string, number>) {
    for (const [k, v] of Object.entries(feat)) if (isFinite(v)) (this.values[k] ??= []).push(v);
  }
  stats(feature: string, prior: [number, number]): [number, number, number] {
    const vals = this.values[feature] ?? [];
    const cal = CFG.calibration;
    const [pm, ps] = prior;
    const n = vals.length;
    if (!n) return [pm, ps, 0];
    const s = [...vals].sort((a, b) => a - b);
    const med = s[Math.floor(n / 2)];
    const mad = [...vals.map((v) => Math.abs(v - med))].sort((a, b) => a - b)[Math.floor(n / 2)] * 1.4826;
    const w = n >= cal.min_baseline ? n : n * 0.5;
    const k = cal.prior_weight;
    const center = (w * med + k * pm) / (w + k);
    const scale = (w * Math.max(mad, ps * 0.35) + k * ps) / (w + k);
    return [center, Math.max(scale, ps * 0.35, 1e-6), n];
  }
}

function fmt(text: string, vals: Record<string, any>): string {
  try {
    return text.replace(/\{(\w+)(?::([+]?)\.(\d)f)?\}/g, (_m, key, plus, dec) => {
      const v = vals[key];
      if (v === undefined) throw new Error(key);
      if (typeof v !== "number") return String(v);
      const s = v.toFixed(dec ? Number(dec) : 0);
      return plus && v >= 0 ? "+" + s : s;
    });
  } catch {
    return "";
  }
}

export interface ScoreResult {
  p: number; S: number; label: Label; profile: { control: number; improv: number; neutral: number };
  contribs: Contrib[]; rows: Row[]; zones: string[]; explanation: string;
}

export function score(feat: Record<string, number>, det: Record<string, any>, base: Baseline,
                      th: { attention: number; lie: number }, prev?: ScoreResult | null): ScoreResult {
  const cal = CFG.calibration;
  const contribs: Contrib[] = [];
  for (const sig of CFG.signals) {
    const v = feat[sig.feature];
    if (v === undefined || !isFinite(v) || sig.feature === "llm_language" || sig.feature === "contradiction") continue;
    const [center, scale, n] = base.stats(sig.feature, sig.prior);
    const z = (v - center) / scale;
    const dz = sig.dir === "up" ? z : -z;
    const e = Math.min(1, Math.max(0, (dz - cal.z_start) / cal.z_span));
    const zones = sig.zones.includes("$micro") ? ((det.micro_zones as string[]) ?? []) : sig.zones;
    const vals = { ...det, value: v, base: center, delta: v - center, pct: det.pct ?? (Math.abs(center) > 1e-6 ? (v / center - 1) * 100 : 0),
      pct_abs: v * 100, base_pct: center * 100, ratio: Math.abs(center) > 1e-6 ? v / center : 1, dur: det.dur ?? 0,
      expected: (center / 60) * (det.dur ?? 0) };
    contribs.push({ id: sig.id, row: sig.row, feature: sig.feature, value: v, base: center, z, e, n_base: n,
      profile: sig.profile.startsWith("$") ? "neutral" : sig.profile, zones, text: fmt(sig.text, vals) || sig.id.replace(/_/g, " ") });
  }
  const byRow: Record<string, Contrib[]> = {};
  for (const c of contribs) (byRow[c.row] ??= []).push(c);
  const rowE: Record<string, number> = {};
  for (const [r, cs] of Object.entries(byRow)) {
    const es = cs.map((c) => c.e).sort((a, b) => b - a);
    rowE[r] = Math.min(1, es[0] + cal.rest_share * es.slice(1).reduce((a, b) => a + b, 0));
  }
  const S = Object.entries(rowE).reduce((a, [r, e]) => a + (IN_INDEX[r] ? ROW_W[r] * e : 0), 0);
  const p = 1 / (1 + Math.exp(-(cal.a * S - cal.b)));
  const prof = { control: 0, improv: 0, neutral: 0 };
  for (const c of contribs) {
    c.w = IN_INDEX[c.row] ? ROW_W[c.row] * c.e : 0;
    prof[(c.profile in prof ? c.profile : "neutral") as keyof typeof prof] += c.w;
  }
  const total = prof.control + prof.improv + prof.neutral || 1e-9;
  let label: Label = "GENUINE";
  if (p >= th.lie) label = prof.improv > 1.2 * prof.control && prof.improv >= 0.35 * total ? "FABRICATED" : "LIE";
  else if (p >= th.attention) label = "UNCERTAIN";
  const top = contribs.filter((c) => c.e > 0 && IN_INDEX[c.row]).sort((a, b) => (b.w ?? 0) - (a.w ?? 0));
  const zones = [...new Set(top.filter((c) => c.e >= 0.25).flatMap((c) => c.zones))];
  const head = { LIE: "Possible lie", FABRICATED: "Possibly invented on the spot", UNCERTAIN: "Some attention points",
    GENUINE: "Mostly consistent with baseline" }[label];
  const explanation = top.length ? `${head}: ${top.slice(0, 3).map((c) => c.text).join("; ")}.` : "No signal departs from this person's baseline.";
  return { p, S, label, profile: prof, contribs, rows: rows(byRow, rowE, feat, det, prev), zones, explanation };
}

function rows(byRow: Record<string, Contrib[]>, rowE: Record<string, number>, feat: Record<string, number>,
              det: Record<string, any>, prev?: ScoreResult | null): Row[] {
  const prevRows: Record<string, Row> = Object.fromEntries((prev?.rows ?? []).map((r) => [r.id, r]));
  return CFG.rows.map((r) => {
    const cs = (byRow[r.id] ?? []).sort((a, b) => b.e - a.e);
    const info = !IN_INDEX[r.id];
    if (!cs.length) return { id: r.id, label: r.label, value: "n/a", level: "na" as const, info };
    const e = rowE[r.id];
    const level = info ? "note" : e >= 0.5 ? "lie" : e >= 0.2 ? "warn" : "ok";
    const top = cs[0];
    let value = "—";
    switch (r.id) {
      case "voice": value = level === "lie" ? (prevRows.voice?.level === "lie" ? "STILL LIE" : "LIE") :
        det.pct != null && Math.abs(det.pct) >= 4 ? `${det.pct >= 0 ? "+" : ""}${det.pct.toFixed(0)}% pitch` : "steady"; break;
      case "gaze": value = top.id === "avert" && top.e > 0 ? `averted ${(det.avert_s ?? 0).toFixed(1)} s` : top.id === "stare" && top.e > 0 ? "fixed stare" : "steady"; break;
      case "blink": value = top.id === "blink_rebound" && top.e > 0 ? `rebound (${det.tail_blinks_n ?? 0})` : `${det.blinks ?? 0} blink${det.blinks === 1 ? "" : "s"}`; break;
      case "micro": value = !det.micro_list || det.micro_list === "none" ? "none found" : String(det.micro_list).split(",")[0]; break;
      case "rhythm": value = top.e <= 0 ? "normal" : top.id === "fillers" ? `${det.fillers_n ?? 0} hesitations` :
        top.id === "pauses" ? `${((feat.pause_ratio ?? 0) * 100).toFixed(0)}% pauses` : top.id === "rate_slow" ? "slowed" : "rushed"; break;
      case "face": value = top.e <= 0 ? "genuine" : ({ lip_press: "lips pressed", brow_furrow: "brows lowered", brow_raise: "brows raised",
        asym: "asymmetric", fake_smile: "masking smile", nose_wrinkle: "nose wrinkle" } as Record<string, string>)[top.id] ?? top.id; break;
      case "head": value = top.id === "head_rigid" && top.e > 0 ? "rigid" : "natural"; break;
      case "hands": value = top.e > 0 ? "hand to face" : "—"; break;
      case "pulse": value = feat.hr ? `${feat.hr.toFixed(0)} bpm` : "n/a"; break;
      case "language": value = top.e <= 0 ? "clear" : ({ hedges: "hedging", boosters: "over-assuring", distancing: "distancing",
        vague: "vague", self_correct: "self-correcting" } as Record<string, string>)[top.id] ?? "flagged"; break;
      default: value = "—";
    }
    return { id: r.id, label: r.label, value, level: level as Row["level"], e, info };
  });
}
