// Disegni su canvas condivisi da GUI, pagina HTML e video esportati.
import { K, MESH, SUB_ZONE, anchor } from "../core/mesh";
import type { ViewState } from "../core/derive";
import { fmtTime, labelColor, pct } from "../core/derive";
import type { Timeline } from "../core/timeline";
import { C, FONT, LEVEL_COLOR, TONE, mix, rgba } from "./theme";

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** Rettangolo dove sta il video dentro `box` (adattato senza tagliare). */
export function fitRect(box: Rect, vw: number, vh: number): Rect {
  if (!vw || !vh) return box;
  const s = Math.min(box.w / vw, box.h / vh);
  const w = vw * s;
  const h = vh * s;
  return { x: box.x + (box.w - w) / 2, y: box.y + (box.h - h) / 2, w, h };
}

/** Colore di una zona da -1 (azzurro elettrico: tratti di chi dice il vero) a +1 (rosso: tratti che
 *  si avvicinano alla menzogna). Le zone dei segnali e l'allarme vincono sul tono di tutta la rete. */
function zoneTint(st: ViewState, z: string): number {
  // frase giudicata dalla sola voce: il volto inquadrato non conta e resta neutro
  if (st.voiceOnly) return 0;
  const red = Math.max(st.zones[z] ?? 0, st.meshAlarm * 0.85, Math.max(0, st.tone) * 0.55);
  if (red > 0.05) return red;
  return st.tone < 0 ? st.tone : 0;
}

function edgeColor(v: number, baseAlpha: number): string {
  if (v > 0.05) return rgba(C.red, 0.35 + 0.5 * v);
  if (v < -0.05) return rgba(C.truth, Math.min(0.95, baseAlpha + 0.45 * -v));
  return `rgba(244,250,255,${baseAlpha})`;
}

function pointColor(v: number): string {
  if (v > 0.05) return mix(C.white, C.red, Math.min(1, 0.4 + v));
  if (v < -0.05) return mix(C.white, C.truth, Math.min(1, 0.35 + 0.65 * -v));
  return C.white;
}

/** La rete del volto sopra il video, con il mirino agli angoli. `vr`: dove sta il video. */
export function drawOverlay(ctx: CanvasRenderingContext2D, vr: Rect, st: ViewState, scale = 1): void {
  drawOthers(ctx, vr, st, scale);
  drawGaze(ctx, vr, st, scale);
  drawOffMic(ctx, vr, st, scale);
  const f = st.frame;
  if (!f) return;
  const P = f.pts;
  const X = (i: number) => vr.x + (P[i * 2] / 10000) * vr.w;
  const Y = (i: number) => vr.y + (P[i * 2 + 1] / 10000) * vr.h;
  const alarm = st.meshAlarm;
  ctx.save();
  ctx.lineWidth = Math.max(0.6, 0.9 * scale);
  for (const [a, b] of MESH.edges) {
    const ta = zoneTint(st, SUB_ZONE[a]), tb = zoneTint(st, SUB_ZONE[b]);
    ctx.strokeStyle = edgeColor(Math.abs(ta) >= Math.abs(tb) ? ta : tb, 0.38);
    ctx.beginPath();
    ctx.moveTo(X(a), Y(a));
    ctx.lineTo(X(b), Y(b));
    ctx.stroke();
  }
  const r = Math.max(1.1, 1.6 * scale);
  for (let i = 0; i < K; i++) {
    ctx.fillStyle = pointColor(zoneTint(st, SUB_ZONE[i]));
    ctx.beginPath();
    ctx.arc(X(i), Y(i), r, 0, Math.PI * 2);
    ctx.fill();
  }
  // mirino
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (let i = 0; i < K; i++) {
    x0 = Math.min(x0, X(i)); y0 = Math.min(y0, Y(i)); x1 = Math.max(x1, X(i)); y1 = Math.max(y1, Y(i));
  }
  const pad = (x1 - x0) * 0.18;
  x0 -= pad; x1 += pad; y0 -= pad; y1 += pad;
  const tone = TONE[labelColor(st.label, st.p)];
  const flagged = st.tag != null || alarm > 0;
  ctx.strokeStyle = flagged ? C.red : rgba(C.cyan, 0.95);
  ctx.lineWidth = Math.max(1.5, 2.2 * scale);
  const L = Math.min(x1 - x0, y1 - y0) * 0.16;
  const corner = (cx: number, cy: number, dx: number, dy: number) => {
    ctx.beginPath();
    ctx.moveTo(cx + dx * L, cy);
    ctx.lineTo(cx, cy);
    ctx.lineTo(cx, cy + dy * L);
    ctx.stroke();
  };
  corner(x0, y0, 1, 1); corner(x1, y0, -1, 1); corner(x0, y1, 1, -1); corner(x1, y1, -1, -1);
  if (st.tag) {
    const fs = Math.max(11, 15 * scale);
    ctx.font = `700 ${fs}px ${FONT.display}`;
    const tw = ctx.measureText(st.tag).width;
    const bx = x1 + 10 * scale;
    const by = y0 - fs * 0.2;
    ctx.fillStyle = st.tag === "FABRICATED" ? C.amber : tone;
    roundRect(ctx, bx, by, tw + 16 * scale, fs + 10 * scale, 4 * scale);
    ctx.fill();
    ctx.fillStyle = C.white;
    ctx.textBaseline = "middle";
    ctx.fillText(st.tag, bx + 8 * scale, by + (fs + 10 * scale) / 2 + 1);
  }
  ctx.restore();
}

/** Dove guarda ogni persona: una freccia dal volto nella direzione dello sguardo, e sotto un'etichetta.
 *  Lettura descrittiva (testa + iride, approssimata), mai nell'indice di menzogna. */
function drawGaze(ctx: CanvasRenderingContext2D, vr: Rect, st: ViewState, scale: number): void {
  if (!st.gaze.length) return;
  ctx.save();
  const fs = Math.max(9, 11 * scale);
  for (const g of st.gaze) {
    const [bx0, by0, bx1, by1] = g.bbox.map((v) => v / 10000);
    const cx = vr.x + ((bx0 + bx1) / 2) * vr.w;
    const cy = vr.y + (by0 + 0.42 * (by1 - by0)) * vr.h;
    const r = Math.min((bx1 - bx0) * vr.w, (by1 - by0) * vr.h) * 0.55;
    const [dx, dy] = g.dir;
    const len = Math.hypot(dx, dy);
    const col = g.at_camera ? C.truth : g.away ? C.amber : C.white;
    if (len < 0.2) {
      ctx.strokeStyle = col;
      ctx.lineWidth = Math.max(1.5, 1.8 * scale);
      ctx.beginPath();
      ctx.arc(cx, cy, Math.max(4, r * 0.18), 0, Math.PI * 2);
      ctx.stroke();
    } else {
      const ux = (dx / len) * r, uy = (dy / len) * r;
      const ex = cx + ux, ey = cy + uy;
      ctx.strokeStyle = col;
      ctx.lineWidth = Math.max(1.5, 2 * scale);
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(ex, ey);
      ctx.stroke();
      const a = Math.atan2(uy, ux);
      const h = Math.max(5, 7 * scale);
      ctx.beginPath();
      ctx.moveTo(ex, ey);
      ctx.lineTo(ex - h * Math.cos(a - 0.4), ey - h * Math.sin(a - 0.4));
      ctx.lineTo(ex - h * Math.cos(a + 0.4), ey - h * Math.sin(a + 0.4));
      ctx.closePath();
      ctx.fillStyle = col;
      ctx.fill();
    }
    const text = `GAZE: ${g.label.toUpperCase()}`;
    ctx.font = `600 ${fs}px ${FONT.mono}`;
    const tw = ctx.measureText(text).width;
    const pw = tw + 12 * scale, ph = fs + 8 * scale;
    const px = Math.max(vr.x + 4, Math.min(vr.x + vr.w - pw - 4, cx - pw / 2));
    const py = Math.min(vr.y + vr.h - ph - 4, vr.y + by1 * vr.h + 6 * scale);
    ctx.fillStyle = "rgba(7,19,31,0.78)";
    roundRect(ctx, px, py, pw, ph, 4 * scale);
    ctx.fill();
    ctx.fillStyle = col;
    ctx.textBaseline = "middle";
    ctx.fillText(text, px + 6 * scale, py + ph / 2 + 1);
  }
  ctx.restore();
}

/** Le altre persone inquadrate: angoli sottili e l'emozione visibile sopra il volto (non conta nell'indice). */
function drawOthers(ctx: CanvasRenderingContext2D, vr: Rect, st: ViewState, scale: number): void {
  if (!st.others.length) return;
  ctx.save();
  const fs = Math.max(10, 12 * scale);
  for (const o of st.others) {
    const [bx0, by0, bx1, by1] = o.bbox;
    const x0 = vr.x + (bx0 / 10000) * vr.w, y0 = vr.y + (by0 / 10000) * vr.h;
    const x1 = vr.x + (bx1 / 10000) * vr.w, y1 = vr.y + (by1 / 10000) * vr.h;
    ctx.strokeStyle = "rgba(244,250,255,0.55)";
    ctx.lineWidth = Math.max(1, 1.4 * scale);
    const L = Math.min(x1 - x0, y1 - y0) * 0.14;
    for (const [cx, cy, dx, dy] of [[x0, y0, 1, 1], [x1, y0, -1, 1], [x0, y1, 1, -1], [x1, y1, -1, -1]]) {
      ctx.beginPath();
      ctx.moveTo(cx + dx * L, cy);
      ctx.lineTo(cx, cy);
      ctx.lineTo(cx, cy + dy * L);
      ctx.stroke();
    }
    const text = o.label === "LISTENING" ? "OTHER PERSON · LISTENING" : `OTHER PERSON · ${o.label}`;
    ctx.font = `600 ${fs}px ${FONT.mono}`;
    const tw = ctx.measureText(text).width;
    const pw = tw + 14 * scale, ph = fs + 10 * scale;
    const px = Math.max(vr.x + 4, Math.min(vr.x + vr.w - pw - 4, (x0 + x1) / 2 - pw / 2));
    const py = Math.max(vr.y + 4, y0 - ph - 8 * scale);
    ctx.fillStyle = "rgba(7,19,31,0.78)";
    roundRect(ctx, px, py, pw, ph, 4 * scale);
    ctx.fill();
    ctx.fillStyle = C.white;
    ctx.textBaseline = "middle";
    ctx.fillText(text, px + 7 * scale, py + ph / 2 + 1);
  }
  ctx.restore();
}

/** Chi parla fuori microfono: le parole lette dalle labbra, come un sottotitolo sotto il suo volto. */
function drawOffMic(ctx: CanvasRenderingContext2D, vr: Rect, st: ViewState, scale: number): void {
  if (!st.offmic.length) return;
  ctx.save();
  const fs = Math.max(11, 14 * scale);
  for (const o of st.offmic) {
    const [bx0, , bx1, by1] = o.bbox;
    const cx = vr.x + ((bx0 + bx1) / 2 / 10000) * vr.w;
    const y1 = vr.y + (by1 / 10000) * vr.h;
    const maxW = Math.min(vr.w * 0.6, 520 * scale);
    ctx.font = `500 ${fs}px ${FONT.body}`;
    const lines = wrapLines(ctx, `“${o.text}”`, maxW - 20 * scale, 3);
    const head = "LIP-READ · OFF-MIC";
    const w = Math.max(...lines.map((l) => ctx.measureText(l).width), 150 * scale) + 20 * scale;
    const h = (lines.length + 1) * (fs + 5 * scale) + 12 * scale;
    const x = Math.max(vr.x + 4, Math.min(vr.x + vr.w - w - 4, cx - w / 2));
    const y = Math.min(vr.y + vr.h - h - 4, y1 + 8 * scale);
    ctx.fillStyle = "rgba(7,19,31,0.85)";
    roundRect(ctx, x, y, w, h, 6 * scale);
    ctx.fill();
    ctx.strokeStyle = rgba(C.truth, 0.7);
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.textBaseline = "top";
    ctx.fillStyle = C.truth;
    ctx.font = `600 ${Math.max(9, 11 * scale)}px ${FONT.mono}`;
    ctx.fillText(head, x + 10 * scale, y + 7 * scale);
    ctx.fillStyle = C.white;
    ctx.font = `500 ${fs}px ${FONT.body}`;
    lines.forEach((l, i) => ctx.fillText(l, x + 10 * scale, y + 7 * scale + (i + 1) * (fs + 5 * scale)));
  }
  ctx.restore();
}

export function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

/** La rete raddrizzata nel cerchio: occhi in orizzontale, volto centrato e scalato. */
export function drawMeshCircle(ctx: CanvasRenderingContext2D, cx: number, cy: number, R: number,
                               st: ViewState, sweep: number | null): void {
  ctx.save();
  // quadrante
  ctx.strokeStyle = rgba(C.cyan, 0.22);
  ctx.lineWidth = 1;
  for (const k of [1, 0.66, 0.33]) {
    ctx.beginPath();
    ctx.arc(cx, cy, R * k, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.strokeStyle = rgba(C.cyan, 0.5);
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  ctx.arc(cx, cy, R, 0, Math.PI * 2);
  ctx.stroke();
  // lancetta del radar: ruota mentre Argus analizza
  if (sweep != null) {
    const grad = (ctx as any).createConicGradient ? (ctx as any).createConicGradient(sweep - 0.9, cx, cy) : null;
    if (grad) {
      grad.addColorStop(0, rgba(C.cyan, 0));
      grad.addColorStop(0.14, rgba(C.cyan, 0.16));
      grad.addColorStop(0.145, rgba(C.cyan, 0));
      grad.addColorStop(1, rgba(C.cyan, 0));
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(cx, cy, R, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.strokeStyle = rgba(C.cyan, 0.55);
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(cx + Math.cos(sweep) * R, cy + Math.sin(sweep) * R);
    ctx.stroke();
  }
  const f = st.frame;
  if (f) {
    const P = f.pts;
    const er = anchor("eye_r"), el = anchor("eye_l"), ch = anchor("chin"), fh = anchor("forehead");
    const ex = P[el * 2] - P[er * 2], ey = P[el * 2 + 1] - P[er * 2 + 1];
    const ang = Math.atan2(ey, ex);
    const ca = Math.cos(-ang), sa = Math.sin(-ang);
    let mx = 0, my = 0;
    for (let i = 0; i < K; i++) { mx += P[i * 2]; my += P[i * 2 + 1]; }
    mx /= K; my /= K;
    // altezza del volto (fronte–mento) dopo la rotazione
    const rot = (i: number): [number, number] => {
      const dx = P[i * 2] - mx, dy = P[i * 2 + 1] - my;
      return [dx * ca - dy * sa, dx * sa + dy * ca];
    };
    const hgt = Math.abs(rot(ch)[1] - rot(fh)[1]) || 1;
    const s = (R * 1.45) / hgt;
    const pts: [number, number][] = [];
    for (let i = 0; i < K; i++) {
      const [x, y] = rot(i);
      pts.push([cx + x * s, cy + y * s + R * 0.02]);
    }
    ctx.lineWidth = 1;
    for (const [a, b] of MESH.edges) {
      const ta = zoneTint(st, SUB_ZONE[a]), tb = zoneTint(st, SUB_ZONE[b]);
      ctx.strokeStyle = edgeColor(Math.abs(ta) >= Math.abs(tb) ? ta : tb, 0.72);
      ctx.beginPath();
      ctx.moveTo(pts[a][0], pts[a][1]);
      ctx.lineTo(pts[b][0], pts[b][1]);
      ctx.stroke();
    }
    for (let i = 0; i < K; i++) {
      ctx.fillStyle = pointColor(zoneTint(st, SUB_ZONE[i]));
      ctx.beginPath();
      ctx.arc(pts[i][0], pts[i][1], R * 0.017, 0, Math.PI * 2);
      ctx.fill();
    }
    if (st.voiceOnly) {
      ctx.fillStyle = C.truth;
      ctx.font = `600 ${Math.round(R * 0.075)}px ${FONT.mono}`;
      ctx.textAlign = "center";
      ctx.fillText("VOICE ONLY", cx, cy + R * 0.9);
    }
  } else {
    ctx.fillStyle = C.muted;
    ctx.font = `500 ${Math.round(R * 0.11)}px ${FONT.mono}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    if (st.voiceOnly) {
      ctx.fillStyle = C.truth;
      ctx.fillText("VOICE ONLY", cx, cy - R * 0.07);
      ctx.fillStyle = C.muted;
      ctx.font = `500 ${Math.round(R * 0.075)}px ${FONT.mono}`;
      ctx.fillText(st.voiceOnly.split(":")[0].toUpperCase(), cx, cy + R * 0.08);
    } else {
      ctx.fillText("NO FACE IN VIEW", cx, cy);
    }
  }
  ctx.restore();
}

/** Intervalli in rosso nell'onda: le frasi segnalate (riga Voice in rosso). */
export function flaggedVoice(tl: Timeline): [number, number][] {
  return tl.claims
    .filter((c) => c.verdict && (c.verdict.label === "LIE" || c.verdict.label === "FABRICATED"))
    .map((c) => [c.start, c.end] as [number, number]);
}

/** Onda a barre e curva dell'indice negli ultimi `span` secondi fino a t. */
export function drawWave(ctx: CanvasRenderingContext2D, r: Rect, tl: Timeline, t: number, span: number,
                         scale = 1, flagged?: [number, number][]): void {
  ctx.save();
  const a = Math.max(0, t - span);
  const b = Math.max(t, span);
  const { values, t0, step } = tl.waveRange(a, b);
  const fl = flagged ?? flaggedVoice(tl);
  const n = Math.max(1, Math.round(r.w / (4 * scale)));
  const per = (b - a) / n;
  const bw = Math.max(1, (r.w / n) * 0.55);
  const mid = r.y + r.h * 0.55;
  for (let k = 0; k < n; k++) {
    const tt = a + k * per;
    if (tt > t) break;
    const i0 = Math.floor((tt - t0) / step);
    const i1 = Math.max(i0 + 1, Math.floor((tt + per - t0) / step));
    let v = 0;
    for (let i = i0; i < i1 && i < values.length; i++) if (i >= 0) v = Math.max(v, values[i]);
    const hh = Math.max(1, (v / 255) ** 1.6 * r.h * 0.42);
    const red = fl.some(([s, e]) => tt >= s && tt <= e);
    ctx.fillStyle = red ? rgba(C.red, 0.9) : rgba(C.cyan, 0.75);
    const x = r.x + (k / n) * r.w;
    ctx.fillRect(x, mid - hh, bw, hh * 2);
  }
  // curva P(lie)
  const pc = tl.pcurve;
  if (pc.length) {
    ctx.beginPath();
    let started = false;
    let lastP = 0.05;
    for (const [tt, p] of pc) {
      if (tt < a - 2) { lastP = p; continue; }
      if (tt > t) break;
      const x = r.x + ((tt - a) / (b - a)) * r.w;
      const y = r.y + r.h * (0.95 - 0.85 * p);
      if (!started) {
        ctx.moveTo(r.x, r.y + r.h * (0.95 - 0.85 * lastP));
        started = true;
      }
      ctx.lineTo(x, y);
      lastP = p;
    }
    if (started) {
      const xEnd = r.x + ((t - a) / (b - a)) * r.w;
      ctx.lineTo(xEnd, r.y + r.h * (0.95 - 0.85 * lastP));
      ctx.strokeStyle = lastP >= (tl.meta.thresholds?.attention ?? 0.5) ? C.red : C.white;
      ctx.lineWidth = 1.6 * scale;
      ctx.stroke();
    }
  }
  ctx.restore();
}

function wrapLines(ctx: CanvasRenderingContext2D, text: string, maxW: number, maxLines: number): string[] {
  const words = text.split(/\s+/).filter(Boolean);
  const lines: string[] = [];
  let cur = "";
  for (const w of words) {
    const tryL = cur ? cur + " " + w : w;
    if (ctx.measureText(tryL).width > maxW && cur) {
      lines.push(cur);
      cur = w;
      if (lines.length === maxLines) break;
    } else cur = tryL;
  }
  if (lines.length < maxLines && cur) lines.push(cur);
  if (lines.length === maxLines && words.join(" ").length > lines.join(" ").length) {
    let l = lines[maxLines - 1];
    while (ctx.measureText(l + "…").width > maxW && l.length) l = l.slice(0, -1);
    lines[maxLines - 1] = l + "…";
  }
  return lines;
}

/** Il pannello di destra intero, per i video esportati. */
export function drawPanel(ctx: CanvasRenderingContext2D, r: Rect, st: ViewState, tl: Timeline, sweep: number | null): void {
  const s = r.w / 960;
  const pad = 32 * s;
  ctx.save();
  ctx.fillStyle = C.panel;
  ctx.fillRect(r.x, r.y, r.w, r.h);
  const x = r.x + pad;
  let y = r.y + 30 * s;
  // intestazione
  ctx.textBaseline = "alphabetic";
  ctx.fillStyle = C.white;
  ctx.font = `700 ${22 * s}px ${FONT.display}`;
  ctx.fillText(`✱ ${tl.meta.engine?.name ?? "Argus"} ${tl.meta.engine?.version ?? ""}`, x, y + 6 * s);
  const hw = ctx.measureText(`✱ ${tl.meta.engine?.name ?? "Argus"} ${tl.meta.engine?.version ?? ""}`).width;
  ctx.font = `500 ${14 * s}px ${FONT.mono}`;
  ctx.fillStyle = C.muted;
  ctx.fillText("video + voice  ›  ", x + hw + 16 * s, y + 6 * s);
  const w2 = ctx.measureText("video + voice  ›  ").width;
  ctx.fillStyle = C.amber;
  ctx.fillText("deception analysis", x + hw + 16 * s + w2, y + 6 * s);
  y += 30 * s;

  // scheda di stato
  const cardW = 400 * s, cardH = 150 * s;
  const tone = st.phase === "locked" ? TONE[labelColor(st.label, st.p)] : (st.p != null && st.p >= (tl.meta.thresholds?.attention ?? 0.5) ? C.red : C.cyan);
  ctx.fillStyle = rgba(tone, st.phase === "locked" && st.tag ? 0.14 : 0.06);
  roundRect(ctx, x, y, cardW, cardH, 10 * s);
  ctx.fill();
  ctx.strokeStyle = rgba(tone, 0.85);
  ctx.lineWidth = 2 * s;
  ctx.stroke();
  ctx.fillStyle = tone;
  ctx.font = `700 ${14 * s}px ${FONT.mono}`;
  const eyebrow = st.phase === "locked" ? "VERDICT LOCKED" :
    st.phase === "analysing" ? (st.eyebrow === "IS ANALYSING…" ? `${(tl.meta.engine?.name ?? "Argus").toUpperCase()} IS ANALYSING…` : st.eyebrow) :
      `${(tl.meta.engine?.name ?? "Argus").toUpperCase()} IS LISTENING`;
  ctx.fillText(eyebrow, x + 22 * s, y + 34 * s);
  if (st.phase === "locked" && st.label) {
    ctx.fillStyle = C.white;
    ctx.font = `800 ${62 * s}px ${FONT.display}`;
    const lab = st.label === "FABRICATED" ? "FABRICATED" : st.label;
    const fsz = st.label === "FABRICATED" ? 44 : st.label === "UNCERTAIN" || st.label === "GENUINE" ? 50 : 62;
    ctx.font = `800 ${fsz * s}px ${FONT.display}`;
    ctx.fillText(lab, x + 22 * s, y + 104 * s);
    ctx.fillStyle = tone;
    ctx.font = `700 ${34 * s}px ${FONT.display}`;
    ctx.textAlign = "right";
    ctx.fillText(st.p != null ? `${(st.p * 100).toFixed(1)}%` : "", x + cardW - 22 * s, y + 98 * s);
    ctx.font = `500 ${13 * s}px ${FONT.mono}`;
    ctx.fillStyle = C.muted;
    ctx.fillText("confidence", x + cardW - 22 * s, y + 124 * s);
    ctx.textAlign = "left";
  } else {
    ctx.fillStyle = C.white;
    ctx.font = `800 ${62 * s}px ${FONT.display}`;
    ctx.fillText(pct(st.p), x + 22 * s, y + 104 * s);
    const pw = ctx.measureText(pct(st.p)).width;
    ctx.font = `500 ${14 * s}px ${FONT.mono}`;
    ctx.fillStyle = C.muted;
    ctx.fillText("deception probability", x + 36 * s + pw, y + 100 * s);
    // barra
    const bx = x + 22 * s, by = y + 122 * s, bw = cardW - 44 * s, bh = 10 * s;
    ctx.fillStyle = rgba(C.cyan, 0.15);
    roundRect(ctx, bx, by, bw, bh, bh / 2);
    ctx.fill();
    ctx.fillStyle = tone;
    roundRect(ctx, bx, by, Math.max(bh, bw * (st.p ?? 0)), bh, bh / 2);
    ctx.fill();
  }
  // cerchio
  const R = 170 * s;
  drawMeshCircle(ctx, r.x + r.w - pad - R, r.y + 30 * s + R + 6 * s, R, st, sweep);
  y += cardH + 30 * s;

  // CLAIM
  ctx.fillStyle = C.muted;
  ctx.font = `600 ${13 * s}px ${FONT.mono}`;
  ctx.fillText("CLAIM", x, y);
  y += 10 * s;
  ctx.fillStyle = C.white;
  ctx.font = `700 ${21 * s}px ${FONT.body}`;
  const claimW = r.w - 2 * pad - 2 * R - 10 * s;
  const lines = wrapLines(ctx, st.claimText ? `“${st.claimText.replace(/^“|”$/g, "")}”` : "—", Math.max(claimW, 380 * s), 4);
  for (const l of lines) {
    y += 27 * s;
    ctx.fillText(l, x, y);
  }
  if (st.external) {
    y += 26 * s;
    ctx.fillStyle = C.muted;
    ctx.font = `500 ${14 * s}px ${FONT.mono}`;
    ctx.fillText(st.external, x, y);
  }
  const cx = st.claim?.context;
  if (cx?.id) {
    y += 24 * s;
    ctx.fillStyle = C.muted;
    ctx.font = `500 ${13 * s}px ${FONT.mono}`;
    ctx.fillText(`CONTEXT · ${cx.label.toUpperCase()}${cx.gain > 1 ? ` · SENSITIVITY ×${cx.gain.toFixed(1)}` : ""}`, x, y);
  }
  y = Math.max(y + 34 * s, r.y + 30 * s + 2 * R + 64 * s);

  // SIGNALS
  ctx.fillStyle = C.muted;
  ctx.font = `600 ${13 * s}px ${FONT.mono}`;
  ctx.fillText("SIGNALS", x, y);
  y += 8 * s;
  // prima le righe dell'indice (voce ed espressioni), poi le note fuori indice
  const rows = st.rows.filter((row) => row.level !== "na" || ["voice", "gaze", "blink", "micro"].includes(row.id))
    .sort((a, b) => Number(!!a.info) - Number(!!b.info)).slice(0, 8);
  const colW = (r.w - 2 * pad - 30 * s) / 2;
  rows.forEach((row, i) => {
    const cx = x + (i % 2) * (colW + 30 * s);
    const cy = y + Math.floor(i / 2) * 32 * s + 26 * s;
    ctx.fillStyle = row.info ? C.muted : C.text;
    ctx.font = `500 ${16 * s}px ${FONT.body}`;
    ctx.textAlign = "left";
    ctx.fillText(row.info ? `${row.label} (not in index)` : row.label, cx, cy);
    ctx.fillStyle = LEVEL_COLOR[row.level] ?? C.muted;
    ctx.font = `600 ${15 * s}px ${FONT.mono}`;
    ctx.textAlign = "right";
    let v = row.value;
    while (ctx.measureText(v).width > colW * 0.6 && v.length > 4) v = v.slice(0, -2) + "…";
    ctx.fillText(v, cx + colW, cy);
    ctx.strokeStyle = C.lineSoft;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(cx, cy + 10 * s);
    ctx.lineTo(cx + colW, cy + 10 * s);
    ctx.stroke();
  });
  ctx.textAlign = "left";
  y += Math.ceil(rows.length / 2) * 32 * s + 34 * s;

  // WHY
  if (st.why) {
    ctx.fillStyle = C.muted;
    ctx.font = `600 ${13 * s}px ${FONT.mono}`;
    ctx.fillText("WHY", x, y);
    ctx.fillStyle = st.phase === "locked" && st.tag ? C.text : C.muted;
    ctx.font = `400 ${16 * s}px ${FONT.body}`;
    for (const l of wrapLines(ctx, st.why, r.w - 2 * pad, 3)) {
      y += 22 * s;
      ctx.fillText(l, x, y);
    }
  }

  // VOICE P(LIE)
  const wy = r.y + r.h - 170 * s;
  const wr: Rect = { x, y: wy, w: r.w - 2 * pad, h: 112 * s };
  ctx.strokeStyle = C.line;
  ctx.lineWidth = 1.2 * s;
  roundRect(ctx, wr.x, wr.y, wr.w, wr.h, 8 * s);
  ctx.stroke();
  ctx.fillStyle = C.muted;
  ctx.font = `600 ${12 * s}px ${FONT.mono}`;
  ctx.fillText("VOICE", wr.x + 12 * s, wr.y + 20 * s);
  ctx.fillStyle = C.white;
  ctx.fillText("P(LIE)", wr.x + 66 * s, wr.y + 20 * s);
  drawWave(ctx, { x: wr.x + 10 * s, y: wr.y + 26 * s, w: wr.w - 20 * s, h: wr.h - 32 * s }, tl, st.t, 10, s);
  ctx.fillStyle = C.muted;
  ctx.font = `600 ${12 * s}px ${FONT.mono}`;
  const fps = Math.round(tl.meta.video?.fps ?? 30);
  ctx.fillText(`MEASURING VOICE, GAZE & MICRO-EXPRESSION  ·  ${K} landmarks  ·  ${fps} fps  ·  ${fmtTime(st.t)}`, x, wr.y + wr.h + 26 * s);
  ctx.restore();
}

/** La scritta fissa sull'inaffidabilità. */
export function drawDisclaimer(ctx: CanvasRenderingContext2D, r: Rect, text: string): void {
  ctx.save();
  ctx.fillStyle = "rgba(4,10,17,0.94)";
  ctx.fillRect(r.x, r.y, r.w, r.h);
  ctx.fillStyle = C.amber;
  ctx.fillRect(r.x, r.y, r.w, Math.max(2, r.h * 0.04));
  const s = r.h / 64;
  ctx.font = `500 ${13.5 * s}px ${FONT.body}`;
  ctx.fillStyle = C.text;
  ctx.textBaseline = "middle";
  const lines = wrapLines(ctx, text, r.w - 40 * s, 2);
  lines.forEach((l, i) => ctx.fillText(l, r.x + 20 * s, r.y + r.h / 2 + (i - (lines.length - 1) / 2) * 20 * s));
  ctx.restore();
}

/** Cartello tra uno spezzone e l'altro. */
export function drawTitleCard(ctx: CanvasRenderingContext2D, W: number, H: number, title: string, text: string,
                              sub: string, external: string | null, label: string, p: number): void {
  ctx.save();
  ctx.fillStyle = C.ink;
  ctx.fillRect(0, 0, W, H);
  const s = W / 1920;
  const tone = label === "FABRICATED" ? C.amber : label === "LIE" ? C.red : C.cyan;
  ctx.fillStyle = tone;
  ctx.font = `700 ${22 * s}px ${FONT.mono}`;
  ctx.fillText(title, 160 * s, 260 * s);
  ctx.fillStyle = C.white;
  ctx.font = `800 ${92 * s}px ${FONT.display}`;
  ctx.fillText(`${label}  ${(p * 100).toFixed(1)}%`, 160 * s, 370 * s);
  ctx.font = `600 ${40 * s}px ${FONT.body}`;
  let y = 470 * s;
  for (const l of wrapLines(ctx, `“${text}”`, W - 320 * s, 4)) {
    ctx.fillText(l, 160 * s, y);
    y += 54 * s;
  }
  ctx.fillStyle = C.muted;
  ctx.font = `500 ${24 * s}px ${FONT.mono}`;
  ctx.fillText(sub, 160 * s, y + 30 * s);
  if (external) {
    ctx.fillStyle = C.muted;
    ctx.fillText(external, 160 * s, y + 76 * s);
  }
  ctx.restore();
}
