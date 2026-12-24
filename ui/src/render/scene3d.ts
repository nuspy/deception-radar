// Ricostruzioni 3D su un canvas 2D: punti, linee, riquadri con immagine e rilievi, ordinati per
// profondità. Senza librerie, così funziona uguale nella GUI e nella pagina HTML aperta da disco.
export type V3 = [number, number, number];
export interface Scene {
  name: string;
  hint: string;
  yaw?: number;
  pitch?: number;
  globe?: boolean;
  morph?: boolean;
  tint?: boolean;
  points: { p: V3; color: string; size: number; label?: string | null }[];
  lines: { pts: V3[]; color: string; width: number }[];
  quads: { pts: V3[]; from?: V3[]; image?: string; label?: string | null }[];
  surface?: { cols: number; rows: number; z: number[]; texture: string; aspect: number };
}
export interface View { yaw: number; pitch: number; zoom: number; morph: number }

interface P2 { x: number; y: number; z: number }

/** Disegna un triangolo dell'immagine `img` (coordinate s) su tre punti dello schermo (d). */
function triangle(ctx: CanvasRenderingContext2D, img: CanvasImageSource, s: number[][], d: P2[]) {
  const [[x0, y0], [x1, y1], [x2, y2]] = s;
  const den = x0 * (y1 - y2) + x1 * (y2 - y0) + x2 * (y0 - y1);
  if (!den) return;
  const solve = (a: number, b: number, c: number) => [
    (a * (y1 - y2) + b * (y2 - y0) + c * (y0 - y1)) / den,
    (a * (x2 - x1) + b * (x0 - x2) + c * (x1 - x0)) / den,
    (a * (x1 * y2 - x2 * y1) + b * (x2 * y0 - x0 * y2) + c * (x0 * y1 - x1 * y0)) / den,
  ];
  const [a, c, e] = solve(d[0].x, d[1].x, d[2].x);
  const [b, dd, f] = solve(d[0].y, d[1].y, d[2].y);
  // il ritaglio è un filo più grande del triangolo, per non lasciare righe tra uno e l'altro
  const cx = (d[0].x + d[1].x + d[2].x) / 3, cy = (d[0].y + d[1].y + d[2].y) / 3;
  ctx.save();
  ctx.beginPath();
  d.forEach((p, i) => {
    const l = Math.hypot(p.x - cx, p.y - cy) || 1;
    const x = p.x + ((p.x - cx) / l) * 0.7, y = p.y + ((p.y - cy) / l) * 0.7;
    if (i) ctx.lineTo(x, y);
    else ctx.moveTo(x, y);
  });
  ctx.closePath();
  ctx.clip();
  ctx.transform(a, b, c, dd, e, f);
  ctx.drawImage(img, 0, 0);
  ctx.restore();
}

export function drawScene(ctx: CanvasRenderingContext2D, scene: Scene, view: View, w: number, h: number,
  images: Map<string, HTMLImageElement>) {
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = "#07131F";
  ctx.fillRect(0, 0, w, h);
  const ya = (view.yaw * Math.PI) / 180, pi = (view.pitch * Math.PI) / 180;
  const cy = Math.cos(ya), sy = Math.sin(ya), cp = Math.cos(pi), sp = Math.sin(pi);
  const unit = Math.min(w / (scene.globe ? 2.4 : 3.8), h / (scene.globe ? 2.4 : 2.7)) * view.zoom;
  const cam = 8;
  const project = ([x, y, z]: V3): P2 => {
    const x1 = x * cy + z * sy, z1 = -x * sy + z * cy;
    const y2 = y * cp - z1 * sp, z2 = y * sp + z1 * cp;
    const k = scene.globe ? 1 : cam / Math.max(1, cam - z2);
    return { x: w / 2 + x1 * unit * k, y: h / 2 - y2 * unit * k, z: z2 };
  };
  const todo: { z: number; draw: () => void }[] = [];

  if (scene.globe) {
    ctx.beginPath();
    ctx.arc(w / 2, h / 2, unit, 0, Math.PI * 2);
    ctx.fillStyle = "#0B1B2B";
    ctx.fill();
  }

  const sf = scene.surface;
  if (sf) {
    const img = images.get(sf.texture);
    const sx = sf.aspect >= 1 ? 1.6 : 1.6 * sf.aspect, sz = sx / sf.aspect;
    const at = (c: number, r: number) => sf.z[Math.min(sf.rows - 1, r) * sf.cols + Math.min(sf.cols - 1, c)];
    const grid: P2[] = [];
    for (let r = 0; r <= sf.rows; r++)
      for (let c = 0; c <= sf.cols; c++) {
        const v = (at(c, r) + at(c - 1 < 0 ? 0 : c - 1, r) + at(c, r - 1 < 0 ? 0 : r - 1) + at(c - 1 < 0 ? 0 : c - 1, r - 1 < 0 ? 0 : r - 1)) / 4;
        grid.push(project([(c / sf.cols - 0.5) * 2 * sx, v * 0.7, (r / sf.rows - 0.5) * 2 * sz]));
      }
    for (let r = 0; r < sf.rows; r++)
      for (let c = 0; c < sf.cols; c++) {
        const i = r * (sf.cols + 1) + c;
        const q = [grid[i], grid[i + 1], grid[i + sf.cols + 2], grid[i + sf.cols + 1]];
        const v = at(c, r);
        todo.push({
          z: (q[0].z + q[2].z) / 2,
          draw: () => {
            if (img?.complete && img.naturalWidth) {
              const tw = img.naturalWidth / sf.cols, th = img.naturalHeight / sf.rows;
              const s = [[c * tw, r * th], [(c + 1) * tw, r * th], [(c + 1) * tw, (r + 1) * th], [c * tw, (r + 1) * th]];
              triangle(ctx, img, [s[0], s[1], s[2]], [q[0], q[1], q[2]]);
              triangle(ctx, img, [s[0], s[2], s[3]], [q[0], q[2], q[3]]);
            }
            if (v > 0.08 && scene.tint !== false) {
              ctx.beginPath();
              q.forEach((p, k) => (k ? ctx.lineTo(p.x, p.y) : ctx.moveTo(p.x, p.y)));
              ctx.closePath();
              ctx.fillStyle = `rgba(255,77,106,${Math.min(0.75, v)})`;
              ctx.fill();
            }
          },
        });
      }
  }

  for (const l of scene.lines) {
    const pts = l.pts.map(project);
    for (let i = 1; i < pts.length; i++) {
      const a = pts[i - 1], b = pts[i];
      const z = (a.z + b.z) / 2;
      if (scene.globe && z < 0) continue;
      todo.push({
        z,
        draw: () => {
          ctx.strokeStyle = l.color;
          ctx.lineWidth = l.width;
          ctx.beginPath();
          ctx.moveTo(a.x, a.y);
          ctx.lineTo(b.x, b.y);
          ctx.stroke();
        },
      });
    }
  }

  for (const q of scene.quads) {
    const src = q.from && scene.morph
      ? q.pts.map((p, i) => p.map((v, k) => q.from![i][k] * (1 - view.morph) + v * view.morph) as V3)
      : q.pts;
    const p = src.map(project);
    const img = q.image ? images.get(q.image) : undefined;
    todo.push({
      z: p.reduce((s, x) => s + x.z, 0) / 4,
      draw: () => {
        if (img?.complete && img.naturalWidth) {
          const iw = img.naturalWidth, ih = img.naturalHeight, n = 3;
          const lerp = (a: P2, b: P2, t: number): P2 => ({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t, z: 0 });
          const at = (u: number, v: number) => lerp(lerp(p[0], p[1], u), lerp(p[3], p[2], u), v);
          for (let r = 0; r < n; r++)
            for (let c = 0; c < n; c++) {
              const u0 = c / n, u1 = (c + 1) / n, v0 = r / n, v1 = (r + 1) / n;
              const s = [[u0 * iw, v0 * ih], [u1 * iw, v0 * ih], [u1 * iw, v1 * ih], [u0 * iw, v1 * ih]];
              const d = [at(u0, v0), at(u1, v0), at(u1, v1), at(u0, v1)];
              triangle(ctx, img, [s[0], s[1], s[2]], [d[0], d[1], d[2]]);
              triangle(ctx, img, [s[0], s[2], s[3]], [d[0], d[2], d[3]]);
            }
        } else {
          ctx.beginPath();
          p.forEach((x, k) => (k ? ctx.lineTo(x.x, x.y) : ctx.moveTo(x.x, x.y)));
          ctx.closePath();
          ctx.fillStyle = "#0F2336";
          ctx.fill();
        }
        if (q.label && scene.quads.length <= 24) {
          ctx.fillStyle = "#E4F0F9";
          ctx.font = "12px 'IBM Plex Mono', monospace";
          ctx.fillText(q.label.slice(0, 26), p[3].x, p[3].y + 14);
        }
      },
    });
  }

  for (const pt of scene.points) {
    const p = project(pt.p);
    if (scene.globe && p.z < 0) continue;
    todo.push({
      z: p.z + 0.001,
      draw: () => {
        ctx.fillStyle = pt.color;
        ctx.beginPath();
        ctx.arc(p.x, p.y, pt.size, 0, Math.PI * 2);
        ctx.fill();
        if (pt.label) {
          ctx.fillStyle = "#E4F0F9";
          ctx.font = "12px 'IBM Plex Mono', monospace";
          ctx.fillText(pt.label, p.x + pt.size + 3, p.y + 4);
        }
      },
    });
  }

  todo.sort((a, b) => a.z - b.z);
  for (const t of todo) t.draw();
}
