// Renderer delle esportazioni video: il motore apre questa pagina senza finestra (Playwright) e
// chiede un fotogramma alla volta. Gli stessi disegni della GUI, su un canvas 1920×1080.
import "@fontsource-variable/archivo/wdth.css";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource/ibm-plex-mono/600.css";
import { Timeline } from "../core/timeline";
import { deriveState } from "../core/derive";
import type { TimelineJSON } from "../core/types";
import { drawDisclaimer, drawOverlay, drawPanel, drawTitleCard, fitRect, type Rect } from "../render/draw";
import { C } from "../render/theme";

let tl: Timeline | null = null;
let W = 1920;
let H = 1080;
const canvas = document.getElementById("c") as HTMLCanvasElement;
const ctx = canvas.getContext("2d")!;

async function decode(b64: string): Promise<ImageBitmap> {
  const bin = atob(b64);
  const u = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
  return createImageBitmap(new Blob([u], { type: "image/jpeg" }));
}

function out(quality = 0.9): string {
  return canvas.toDataURL("image/jpeg", quality).slice("data:image/jpeg;base64,".length);
}

const api = {
  async init(json: TimelineJSON, opts: { width?: number; height?: number } = {}) {
    tl = new Timeline(json);
    W = opts.width ?? 1920;
    H = opts.height ?? 1080;
    canvas.width = W;
    canvas.height = H;
    await Promise.all([
      document.fonts.load('800 40px "Archivo Variable"'),
      document.fonts.load('400 20px "IBM Plex Sans"'),
      document.fonts.load('600 20px "IBM Plex Sans"'),
      document.fonts.load('500 20px "IBM Plex Mono"'),
      document.fonts.load('600 20px "IBM Plex Mono"'),
    ]);
    return { claims: tl.claims.length };
  },

  /** Un fotogramma: video a sinistra con la rete, pannello a destra, avviso in fondo. */
  async frame(t: number, jpeg: string | null): Promise<string> {
    if (!tl) throw new Error("init first");
    const dh = Math.round(H * 0.064);
    const box: Rect = { x: 0, y: 0, w: W / 2, h: H - dh };
    ctx.fillStyle = "#000";
    ctx.fillRect(0, 0, W, H);
    const st = deriveState(tl, t, false);
    let vr = fitRect(box, tl.meta.video?.width ?? 16, tl.meta.video?.height ?? 9);
    if (jpeg) {
      const img = await decode(jpeg);
      vr = fitRect(box, img.width, img.height);
      ctx.drawImage(img, vr.x, vr.y, vr.w, vr.h);
      img.close();
    }
    drawOverlay(ctx, vr, st, W / 1920 * 1.1);
    const sweep = st.phase === "analysing" ? t * 2.2 : null;
    drawPanel(ctx, { x: W / 2, y: 0, w: W / 2, h: H - dh }, st, tl, sweep);
    ctx.fillStyle = C.line;
    ctx.fillRect(W / 2, 0, 2, H - dh);
    drawDisclaimer(ctx, { x: 0, y: H - dh, w: W, h: dh }, tl.meta.disclaimer);
    return out();
  },

  /** Cartello tra gli spezzoni (anche quello iniziale e quello finale delle fonti). */
  async card(title: string, text: string, sub: string, external: string | null, label: string, p: number): Promise<string> {
    if (!tl) throw new Error("init first");
    const dh = Math.round(H * 0.064);
    drawTitleCard(ctx, W, H - dh, title, text, sub, external, label, p);
    drawDisclaimer(ctx, { x: 0, y: H - dh, w: W, h: dh }, tl.meta.disclaimer);
    return out();
  },

  /** Cartello di testo libero (elenco delle fonti in coda al video). */
  async textCard(title: string, lines: string[]): Promise<string> {
    if (!tl) throw new Error("init first");
    const dh = Math.round(H * 0.064);
    const s = W / 1920;
    ctx.fillStyle = C.ink;
    ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = C.amber;
    ctx.font = `700 ${26 * s}px "IBM Plex Mono"`;
    ctx.fillText(title, 140 * s, 150 * s);
    ctx.fillStyle = C.text;
    ctx.font = `400 ${24 * s}px "IBM Plex Sans"`;
    let y = 220 * s;
    for (const l of lines) {
      if (y > H - dh - 60 * s) break;
      ctx.fillText(l.length > 150 ? l.slice(0, 149) + "…" : l, 140 * s, y);
      y += 38 * s;
    }
    drawDisclaimer(ctx, { x: 0, y: H - dh, w: W, h: dh }, tl.meta.disclaimer);
    return out();
  },
};

(window as any).radarExport = api;
(window as any).radarExportReady = true;
