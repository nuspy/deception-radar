// La console: video con la rete del volto a sinistra, analisi a destra. Usata dalla pagina di
// analisi, dalla vista compatta (estensione, telefono, Zoom) e — negli stessi disegni — dalle uscite.
import { useEffect, useMemo, useRef, useState } from "react";
import type { Timeline } from "../../core/timeline";
import { deriveState, fmtTime, labelColor, pct, type ViewState } from "../../core/derive";
import { drawMeshCircle, drawOverlay, drawWave, fitRect } from "../../render/draw";
import { url } from "../api";
import { localStreams } from "../webrtc";
import { K } from "../../core/mesh";

export interface ConsoleHandle {
  seek: (t: number, play?: boolean) => void;
  time: () => number;
}

const reduceMotion = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

function sizeCanvas(c: HTMLCanvasElement): CanvasRenderingContext2D | null {
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  const w = Math.round(c.clientWidth * dpr);
  const h = Math.round(c.clientHeight * dpr);
  if (c.width !== w || c.height !== h) {
    c.width = w;
    c.height = h;
  }
  const ctx = c.getContext("2d");
  ctx?.setTransform(dpr, 0, 0, dpr, 0, 0);
  return ctx;
}

function viewKey(s: ViewState): string {
  return [s.phase, s.label, s.p == null ? "-" : Math.round(s.p * 100), s.claim?.id ?? s.claimText, s.eyebrow, s.why,
    s.external, s.rows.map((r) => r.value + r.level).join("|")].join("~");
}

export function Console({ tl, sid, running, thumb, live, compact, handleRef, onTime, src }: {
  tl: Timeline; sid: string; running: boolean; thumb: string | null; live: boolean; compact?: boolean;
  handleRef?: React.MutableRefObject<ConsoleHandle | null>; onTime?: (t: number) => void;
  /** indirizzo del video (la pagina HTML usa il file accanto a sé) */
  src?: string;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const imgRef = useRef<HTMLImageElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const circleRef = useRef<HTMLCanvasElement>(null);
  const waveRef = useRef<HTMLCanvasElement>(null);
  const [view, setView] = useState<ViewState>(() => deriveState(tl, 0, live));
  const [t, setT] = useState(0);
  const [waiting, setWaiting] = useState(false);
  const [playing, setPlaying] = useState(false);
  const keyRef = useRef("");
  const tlRef = useRef(tl);
  tlRef.current = tl;
  const liveRef = useRef(live);
  liveRef.current = live;
  const onTimeRef = useRef(onTime);
  onTimeRef.current = onTime;
  const stream = localStreams.get(sid) ?? null;
  const hasMedia = !live || !!stream;
  const mediaSrc = useMemo(() => (live ? undefined : src ?? url(`/api/sessions/${sid}/media`)), [sid, live, src]);

  useEffect(() => {
    const v = videoRef.current;
    if (v && stream && v.srcObject !== stream) {
      v.srcObject = stream;
      v.muted = true;
      v.play().catch(() => undefined);
    }
  }, [stream]);

  if (handleRef) {
    handleRef.current = {
      seek: (tt: number, play = true) => {
        const v = videoRef.current;
        if (!v || live) return;
        v.currentTime = Math.max(0, tt);
        if (play) v.play().catch(() => undefined);
      },
      time: () => videoRef.current?.currentTime ?? 0,
    };
  }

  useEffect(() => {
    let raf = 0;
    let lastUi = 0;
    const t0 = performance.now();
    const loop = () => {
      raf = requestAnimationFrame(loop);
      const tl = tlRef.current;
      const v = videoRef.current;
      const isLive = liveRef.current;
      let now: number;
      if (isLive) now = Math.max(0, tl.head - 0.12);
      else now = v ? v.currentTime : 0;
      // analisi di un file ancora in corso: se il video supera il motore si aspetta
      if (!isLive && v && !tl.done && !v.paused && now > tl.head - 0.4) {
        v.pause();
        (v as any)._waitResume = true;
        setWaiting(true);
      }
      if (!isLive && v && (v as any)._waitResume && (tl.done || tl.head > now + 2.5)) {
        (v as any)._waitResume = false;
        setWaiting(false);
        v.play().catch(() => undefined);
      }
      const st = deriveState(tl, now, isLive);
      const sweep = st.phase === "analysing" && !reduceMotion ? ((performance.now() - t0) / 1000) * 2.2 : null;
      // rete sopra il video
      const oc = overlayRef.current;
      if (oc) {
        const ctx = sizeCanvas(oc);
        if (ctx) {
          ctx.clearRect(0, 0, oc.clientWidth, oc.clientHeight);
          const im = imgRef.current;
          const vw = v?.videoWidth || im?.naturalWidth || tl.meta.video?.width || 16;
          const vh = v?.videoHeight || im?.naturalHeight || tl.meta.video?.height || 9;
          const vr = fitRect({ x: 0, y: 0, w: oc.clientWidth, h: oc.clientHeight }, vw, vh);
          drawOverlay(ctx, vr, st, Math.max(0.7, oc.clientWidth / 900));
        }
      }
      const cc = circleRef.current;
      if (cc) {
        const ctx = sizeCanvas(cc);
        if (ctx) {
          ctx.clearRect(0, 0, cc.clientWidth, cc.clientHeight);
          const R = Math.min(cc.clientWidth, cc.clientHeight) / 2 - 3;
          drawMeshCircle(ctx, cc.clientWidth / 2, cc.clientHeight / 2, R, st, sweep);
        }
      }
      const wc = waveRef.current;
      if (wc) {
        const ctx = sizeCanvas(wc);
        if (ctx) {
          ctx.clearRect(0, 0, wc.clientWidth, wc.clientHeight);
          drawWave(ctx, { x: 0, y: 0, w: wc.clientWidth, h: wc.clientHeight }, tl, now, compact ? 8 : 12, 1);
        }
      }
      const k = viewKey(st);
      const tnow = performance.now();
      if (k !== keyRef.current || tnow - lastUi > 250) {
        if (k !== keyRef.current) {
          keyRef.current = k;
          setView(st);
        }
        if (tnow - lastUi > 250) {
          lastUi = tnow;
          setT(now);
          onTimeRef.current?.(now);
        }
      }
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [compact]);

  const th = tl.meta.thresholds;
  const tone = view.phase === "locked" ? labelColor(view.label, view.p, th) :
    view.p != null && view.p >= th.attention ? "red" : "cyan";
  const engine = (tl.meta.engine?.name ?? "Argus").toUpperCase();
  const eyebrow = view.phase === "locked" ? "VERDICT LOCKED" :
    view.eyebrow.startsWith("IS ") ? `${engine} ${view.eyebrow}` : view.eyebrow;
  const flaggedMarks = tl.claims.filter((c) => c.verdict && (c.verdict.label === "LIE" || c.verdict.label === "FABRICATED"));
  const duration = Math.max(tl.meta.duration || 0, tl.head, 1);
  // prima le righe dell'indice (voce ed espressioni), poi le note fuori indice (parole, plausibilità)
  const visibleRows = view.rows.filter((r) => r.level !== "na" || ["voice", "gaze", "blink", "micro"].includes(r.id))
    .sort((a, b) => Number(!!a.info) - Number(!!b.info));

  const scrubTo = (e: React.PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const f = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
    const v = videoRef.current;
    if (v && !live) v.currentTime = Math.min(f * duration, tl.done ? duration : tl.head - 0.5);
  };

  return (
    <div className="console">
      <section aria-label="Video">
        <div className="stage">
          {hasMedia ? (
            <video ref={videoRef} src={mediaSrc} playsInline preload="auto" muted={!!stream}
              onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} />
          ) : thumb ? (
            <img ref={imgRef} className="thumb" src={`data:image/jpeg;base64,${thumb}`} alt="Live feed" />
          ) : null}
          <canvas ref={overlayRef} aria-hidden="true" />
          {live && (
            <span className="stage-label"><span className="live-dot" aria-hidden="true" />LIVE · {fmtTime(t)}</span>
          )}
          {waiting && <span className="stage-label" style={{ top: "auto", bottom: 10 }}>ARGUS IS CATCHING UP…</span>}
        </div>
        {!live && hasMedia && (
          <div className="transport">
            <button className="btn small" onClick={() => {
              const v = videoRef.current;
              if (!v) return;
              if (v.paused) v.play().catch(() => undefined);
              else v.pause();
            }} aria-label={playing ? "Pause" : "Play"}>{playing ? "Pause" : "Play"}</button>
            <div className="scrub" role="slider" aria-label="Position" aria-valuemin={0} aria-valuemax={Math.round(duration)}
              aria-valuenow={Math.round(t)} tabIndex={0}
              onPointerDown={(e) => { (e.target as HTMLElement).setPointerCapture?.(e.pointerId); scrubTo(e); }}
              onPointerMove={(e) => e.buttons && scrubTo(e)}
              onKeyDown={(e) => {
                const v = videoRef.current;
                if (!v) return;
                if (e.key === "ArrowRight") v.currentTime = Math.min(duration, v.currentTime + 5);
                if (e.key === "ArrowLeft") v.currentTime = Math.max(0, v.currentTime - 5);
              }}>
              <div className="scrub-track" />
              <div className="scrub-done" style={{ width: `${(Math.min(tl.head, duration) / duration) * 100}%` }} />
              {flaggedMarks.map((c) => (
                <div key={c.id} className={`scrub-mark${c.verdict?.label === "FABRICATED" ? " fab" : ""}`}
                  style={{ left: `${(c.start / duration) * 100}%`, width: `${((c.end - c.start) / duration) * 100}%` }} />
              ))}
              <div className="scrub-pos" style={{ left: `${(t / duration) * 100}%` }} />
            </div>
            <span className="time">{fmtTime(t)} / {fmtTime(duration)}</span>
          </div>
        )}
      </section>

      <section className="panel" aria-label="Analysis">
        <div className="panel-head">
          <span className="engine">✱ {tl.meta.engine?.name ?? "Argus"} {tl.meta.engine?.version}</span>
          <span className="crumb">video + voice › <b>deception analysis</b></span>
          {running && <span className="pill run">{live ? "live" : "analysing"}</span>}
        </div>
        <div className="panel-top">
          <div className="status" data-tone={tone} aria-live="polite">
            <div className="eyebrow">{eyebrow}</div>
            {view.phase === "locked" && view.label ? (
              <div className="status-main">
                <span className="status-big label">{view.label}</span>
                <span className="status-pct">{view.p != null ? `${(view.p * 100).toFixed(1)}%` : ""}<small>confidence</small></span>
              </div>
            ) : (
              <>
                <div className="status-main">
                  <span className="status-big">{pct(view.p)}</span>
                  <span className="status-sub">deception probability</span>
                </div>
                <div className="bar" aria-hidden="true"><span style={{ width: `${(view.p ?? 0) * 100}%` }} /></div>
              </>
            )}
          </div>
          <div className="circle-wrap"><canvas ref={circleRef} role="img" aria-label="Face mesh, red where signals were found" /></div>
        </div>
        <div>
          <div className="eyebrow">Claim</div>
          <p className="claim-text">{view.claimText ? `“${view.claimText.replace(/^“|”$/g, "")}”` : "—"}</p>
          {view.external && <div className="claim-ext">{view.external}</div>}
        </div>
        <div>
          <div className="eyebrow">Signals</div>
          <div className="signals">
            {visibleRows.map((r) => (
              <div className={`sig${r.info ? " sig-info" : ""}`} key={r.id}>
                <span className="sig-name">{r.label}{r.info && <small className="sig-tag">not in index</small>}</span>
                <span className="sig-val" data-level={r.level}>{r.value}</span>
              </div>
            ))}
          </div>
        </div>
        <div>
          <div className="eyebrow">Why</div>
          <div className={`why${view.tag ? " alarm" : ""}${view.why ? "" : " quiet"}`} aria-live="polite">
            {view.why || (view.phase === "analysing" ? "Measuring against this person's baseline…" : "No claim under analysis.")}
          </div>
        </div>
        <div className="voice">
          <div className="voice-head"><span>VOICE</span><b>P(LIE)</b></div>
          <canvas ref={waveRef} aria-hidden="true" />
        </div>
        <div className="footline">MEASURING VOICE, GAZE &amp; MICRO-EXPRESSION · {K} LANDMARKS · {Math.round(tl.meta.video?.fps ?? 30)} FPS</div>
      </section>
    </div>
  );
}
