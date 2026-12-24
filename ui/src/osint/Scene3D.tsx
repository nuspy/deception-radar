// Il riquadro 3D: si gira col dito, col mouse o con le frecce; zoom con la rotella o i bottoni.
import { useEffect, useRef, useState } from "react";
import { drawScene, type Scene, type View } from "../render/scene3d";

const start = (s: Scene): View => ({ yaw: s.yaw ?? 0, pitch: s.pitch ?? 0, zoom: 1, morph: 1 });

export function Scene3D({ scene, fileUrl }: { scene: Scene; fileUrl: (f: string) => string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [view, setView] = useState<View>(() => start(scene));
  const [loaded, setLoaded] = useState(0);
  const images = useRef(new Map<string, HTMLImageElement>());
  const drag = useRef<{ x: number; y: number } | null>(null);

  useEffect(() => setView(start(scene)), [scene]);

  useEffect(() => {
    const wanted = [...scene.quads.map((q) => q.image), scene.surface?.texture].filter(Boolean) as string[];
    for (const f of wanted) {
      if (images.current.has(f)) continue;
      const img = new Image();
      img.onload = () => setLoaded((n) => n + 1);
      img.src = fileUrl(f);
      images.current.set(f, img);
    }
  }, [scene, fileUrl]);

  useEffect(() => {
    const c = ref.current!;
    const paint = () => {
      const r = c.getBoundingClientRect();
      const d = Math.min(2, window.devicePixelRatio || 1);
      c.width = Math.round(r.width * d);
      c.height = Math.round(r.height * d);
      const ctx = c.getContext("2d")!;
      ctx.setTransform(d, 0, 0, d, 0, 0);
      drawScene(ctx, scene, view, r.width, r.height, images.current);
    };
    const id = requestAnimationFrame(paint);
    const ro = new ResizeObserver(paint);
    ro.observe(c);
    return () => {
      cancelAnimationFrame(id);
      ro.disconnect();
    };
  }, [scene, view, loaded]);

  const turn = (dy: number, dp: number) =>
    setView((v) => ({ ...v, yaw: v.yaw + dy, pitch: Math.max(-89, Math.min(89, v.pitch + dp)) }));
  const zoom = (k: number) => setView((v) => ({ ...v, zoom: Math.max(0.4, Math.min(12, v.zoom * k)) }));

  useEffect(() => {
    const c = ref.current!;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      zoom(e.deltaY < 0 ? 1.12 : 1 / 1.12);
    };
    c.addEventListener("wheel", wheel, { passive: false });
    return () => c.removeEventListener("wheel", wheel);
  }, []);

  return (
    <div className="scene3d">
      <canvas
        ref={ref}
        tabIndex={0}
        role="img"
        aria-label={`3D view: ${scene.name}. Arrow keys turn it, plus and minus zoom.`}
        onPointerDown={(e) => {
          drag.current = { x: e.clientX, y: e.clientY };
          e.currentTarget.setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          if (!drag.current) return;
          const k = 0.4 / Math.sqrt(view.zoom);
          turn((e.clientX - drag.current.x) * k, (e.clientY - drag.current.y) * k);
          drag.current = { x: e.clientX, y: e.clientY };
        }}
        onPointerUp={() => (drag.current = null)}
        onPointerCancel={() => (drag.current = null)}
        onKeyDown={(e) => {
          const k: Record<string, () => void> = {
            ArrowLeft: () => turn(-8, 0), ArrowRight: () => turn(8, 0), ArrowUp: () => turn(0, 6),
            ArrowDown: () => turn(0, -6), "+": () => zoom(1.2), "=": () => zoom(1.2), "-": () => zoom(1 / 1.2),
          };
          if (k[e.key]) {
            e.preventDefault();
            k[e.key]();
          }
        }}
      />
      <div className="row scene-tools">
        <span className="muted grow">{scene.hint}</span>
        <button className="btn small" onClick={() => zoom(1.3)} aria-label="Zoom in">+</button>
        <button className="btn small" onClick={() => zoom(1 / 1.3)} aria-label="Zoom out">−</button>
        <button className="btn small" onClick={() => setView(start(scene))}>Reset view</button>
      </div>
      {scene.morph && (
        <label className="scene-morph">
          <span>Heap</span>
          <input type="range" min="0" max="1" step="0.01" value={view.morph} aria-label="From heap to page"
            onChange={(e) => setView({ ...view, morph: Number(e.target.value) })} />
          <span>Page</span>
        </label>
      )}
    </div>
  );
}
