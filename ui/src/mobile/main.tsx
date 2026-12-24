// L'app del telefono: telecamera per Argus sul PC, oppure analisi autonoma con Argus Lite.
import "@fontsource-variable/archivo/wdth.css";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource/ibm-plex-mono/600.css";
import "../app/styles.css";
import "./mobile.css";
import { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, ENGINE, setEngine } from "../app/api";
import { Console } from "../app/components/Console";
import { Evidence } from "../app/components/Evidence";
import { BrandMark, Disclaimer, useToast } from "../app/components/common";
import { useSession } from "../app/useSession";
import { localStreams, openCamera, publish, type Publisher } from "../app/webrtc";
import { Timeline } from "../core/timeline";
import type { TimelineJSON } from "../core/types";
import { LiteEngine } from "../lite/engine";

const DISCLAIMER = "This analysis must not be considered evidence. It is only a generic indication of points of attention highlighted by an automated system, meant solely as suggestions of what to look at during a human review. Individual communication traits are subjective and not universal: they cannot be the same for everyone, and this system must be considered unreliable.";
const native = (window as any).ArgusNative as { postMessage: (s: string) => void } | undefined;

function emptyTimeline(name: string): TimelineJSON {
  return {
    v: 1, frames: { t: [], pts: "", bbox: "", n: 0 }, wave: "", wave_step: 0.02, words: [], segments: [], speakers: {},
    claims: [], micro: [], blinks: [], pcurve: [], live: true, done: false,
    meta: { id: "lite", name, duration: 0, video: null, source: { kind: "phone-lite", value: "" }, status: "running",
      engine: { name: "Argus Lite", version: "1.0" }, disclaimer: DISCLAIMER, subject: 0, language: null,
      thresholds: { attention: 0.5, lie: 0.65 }, rewind: 3, tail: 1.5 },
  };
}

function Pairing({ onPaired }: { onPaired: (u: string) => void }) {
  const [u, setU] = useState(ENGINE);
  const [state, setState] = useState<string>("");
  useEffect(() => {
    (window as any).argusPaired = (url: string) => { setU(url); test(url); };
  }, []);
  const test = async (url: string) => {
    setState("Checking…");
    try {
      const r = await fetch(url.replace(/\/$/, "") + "/api/health");
      const h = await r.json();
      setState(`Connected to ${h.engine.name} ${h.engine.version}${h.gpu ? " · " + h.gpu : ""}`);
      setEngine(url);
      onPaired(ENGINE);
    } catch {
      setState("The PC does not answer at this address. Same Wi-Fi or Tailscale, and Deception Radar running?");
    }
  };
  return (
    <div className="card m-card">
      <h2>Argus on your PC</h2>
      <p className="muted">Pair once: the phone streams its camera to the full engine, or sends recordings to it.</p>
      {native && <button className="btn primary" onClick={() => native.postMessage(JSON.stringify({ type: "scan" }))}>Scan the code on the PC</button>}
      <div className="field" style={{ marginTop: 12 }}>
        <label htmlFor="eng">PC address</label>
        <input id="eng" type="url" inputMode="url" placeholder="http://192.168.1.20:7340" value={u} onChange={(e) => setU(e.target.value)} />
      </div>
      <button className="btn" onClick={() => test(u)} disabled={!u}>Connect</button>
      {state && <p className="mono muted" role="status">{state}</p>}
    </div>
  );
}

/** Un video del telefono o un link (Facebook, Instagram, YouTube, TikTok…) mandato ad Argus sul PC.
 *  Riceve anche ciò che si condivide con l'app da altre app (menu «Condividi» di Android). */
function SendToPc({ engine }: { engine: string }) {
  const [link, setLink] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const file = useRef<HTMLInputElement>(null);
  const open = (id: string) => { location.href = `${ENGINE}/#/s/${id}`; };
  const fail = (m: string) => { setBusy(false); setStatus(""); toast.show(m, true); };
  const sendLink = async (u: string) => {
    if (!ENGINE) return fail("Pair with the PC first, then share again.");
    setBusy(true);
    setStatus("Argus is downloading the video…");
    try {
      const r = await api.post("/api/sessions", { kind: "url", url: u.trim() });
      open(r.id);
    } catch (e: any) {
      fail(e.message);
    }
  };
  const sendFile = async (f: File) => {
    if (!ENGINE) return fail("Pair with the PC first, then share again.");
    setBusy(true);
    try {
      const up = await api.upload(f, (x) => setStatus(`Uploading ${Math.round(x * 100)}%`));
      const r = await api.post("/api/sessions", { kind: "file", path: up.path, name: up.name });
      open(r.id);
    } catch (e: any) {
      fail(e.message);
    }
  };
  // le condivisioni da altre app le gestisce l'app nativa: le serve solo sapere a quale PC mandarle
  useEffect(() => { native?.postMessage(JSON.stringify({ type: "engine", engine })); }, [engine]);
  return (
    <div className="card m-card">
      <h2>A video or a link, analysed on the PC</h2>
      <p className="muted">A video from the phone, or a link to a post or reel (Facebook, Instagram, YouTube, TikTok, X).
        You can also share it to Deception Radar from those apps.</p>
      <form onSubmit={(e) => { e.preventDefault(); if (link.trim()) sendLink(link); }}>
        <div className="field">
          <label htmlFor="mlink">Link</label>
          <input id="mlink" type="url" inputMode="url" placeholder="https://www.facebook.com/reel/…" value={link}
            onChange={(e) => setLink(e.target.value)} />
        </div>
        <button className="btn primary" disabled={!engine || busy || !link.trim()}>Analyse the link</button>
      </form>
      <button className="btn" style={{ marginTop: 10 }} disabled={!engine || busy} onClick={() => file.current?.click()}>
        Choose a video on the phone</button>
      <input ref={file} type="file" accept="video/*" hidden aria-label="Video to analyse"
        onChange={(e) => e.target.files?.[0] && sendFile(e.target.files[0])} />
      {status && <p className="mono muted" role="status">{status}</p>}
      {!engine && <p className="muted mono">Pair with the PC first.</p>}
      {toast.el}
    </div>
  );
}

/** Scheda «Lip reading»: solo lettura labiale, senza rilevatore di menzogne. Il video (registrato ora,
 *  dalla galleria o da un link) va al PC, che lo legge; poi si apre la sua pagina «Lip reading». */
function LipsTab({ engine }: { engine: string }) {
  const [link, setLink] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const cam = useRef<HTMLInputElement>(null);
  const gallery = useRef<HTMLInputElement>(null);
  const fail = (m: string) => { setBusy(false); setStatus(""); toast.show(m, true); };
  const open = (id: string) => { location.href = `${ENGINE}/#/lips/${id}`; };
  const sendFile = async (f: File) => {
    if (!ENGINE) return fail("Pair with the PC first.");
    setBusy(true);
    try {
      const up = await api.upload(f, (x) => setStatus(`Uploading ${Math.round(x * 100)}%`));
      setStatus("The PC is reading the lips…");
      const r = await api.post("/api/lips", { kind: "file", path: up.path, name: up.name });
      open(r.id);
    } catch (e: any) {
      fail(e.message);
    }
  };
  const sendLink = async () => {
    if (!ENGINE) return fail("Pair with the PC first.");
    setBusy(true);
    setStatus("The PC is downloading the video…");
    try {
      const r = await api.post("/api/lips", { kind: "url", url: link.trim() });
      open(r.id);
    } catch (e: any) {
      fail(e.message);
    }
  };
  return (
    <div className="m-home">
      <h1 className="h-page">Read the lips</h1>
      <p className="lede">What a person says, read from the lips, even without sound. Only lip reading: no deception index.
        The PC does the reading; the models get about 1 word in 5 wrong in English and 1 in 2 in other languages.</p>
      <div className="card m-card">
        <h2>Record or choose a video</h2>
        <p className="muted">Film the face from the front and as close as you can: lips small or turned away are hard to read.</p>
        <button className="btn primary" disabled={!engine || busy} onClick={() => cam.current?.click()}>Record with the camera</button>
        <input ref={cam} type="file" accept="video/*" capture="environment" hidden aria-label="Record a video for lip reading"
          onChange={(e) => e.target.files?.[0] && sendFile(e.target.files[0])} />
        <button className="btn" style={{ marginTop: 10 }} disabled={!engine || busy} onClick={() => gallery.current?.click()}>Choose a video</button>
        <input ref={gallery} type="file" accept="video/*" hidden aria-label="Video for lip reading"
          onChange={(e) => e.target.files?.[0] && sendFile(e.target.files[0])} />
      </div>
      <form className="card m-card" onSubmit={(e) => { e.preventDefault(); if (link.trim()) sendLink(); }}>
        <h2>A video link</h2>
        <div className="field">
          <label htmlFor="llink">Link</label>
          <input id="llink" type="url" inputMode="url" placeholder="https://…" value={link} onChange={(e) => setLink(e.target.value)} />
        </div>
        <button className="btn" disabled={!engine || busy || !link.trim()}>Read lips from link</button>
        <p className="muted" style={{ fontSize: "0.85rem" }}>Or share a video or a post to <strong>Lip reading</strong> from any app.</p>
      </form>
      {status && <p className="mono muted" role="status">{status}</p>}
      {!engine && <p className="muted mono">Pair with the PC first (Radar tab).</p>}
      {toast.el}
    </div>
  );
}

function StreamMode({ pub, onExit }: { pub: Publisher; onExit: () => void }) {
  const conn = useSession(pub.session);
  if (!conn.tl) return <p className="muted">Connecting to Argus…</p>;
  return (
    <div>
      <div className="row" style={{ marginBottom: 10 }}>
        <span className="pill run">streaming to PC</span>
        <span className="grow" />
        <button className="btn danger small" onClick={onExit}>Stop</button>
      </div>
      <Console tl={conn.tl} sid={pub.session} running={conn.running} thumb={conn.thumb} live={conn.tl.live && conn.running} compact />
    </div>
  );
}

function LiteMode({ stream, onExit }: { stream: MediaStream; onExit: () => void }) {
  const tl = useMemo(() => new Timeline(emptyTimeline(`Phone ${new Date().toLocaleString()}`)), []);
  const eng = useRef<LiteEngine | null>(null);
  const [phase, setPhase] = useState<"loading" | "running" | "done">("loading");
  const [, setTick] = useState(0);
  const [sending, setSending] = useState<string>("");
  const toast = useToast();
  useEffect(() => {
    localStreams.set("lite", stream);
    const v = document.createElement("video");
    v.muted = true;
    v.playsInline = true;
    v.srcObject = stream;
    v.play().catch(() => undefined);
    const e = new LiteEngine(tl, { wasmBase: "./wasm", modelUrl: "./models/face_landmarker.task" });
    eng.current = e;
    e.init().then(() => e.start(v, stream)).then(() => setPhase("running")).catch((err) => toast.show(String(err), true));
    const t = setInterval(() => setTick((x) => x + 1), 700);
    return () => {
      clearInterval(t);
      if (e.running) e.stop();
    };
  }, []);
  const stop = () => {
    eng.current?.stop();
    stream.getTracks().forEach((t) => t.stop());
    setPhase("done");
  };
  const send = async () => {
    const blob = eng.current?.recording();
    if (!blob || !ENGINE) return;
    try {
      setSending("Uploading 0%");
      const file = new File([blob], `phone-${Date.now()}.${blob.type.includes("mp4") ? "mp4" : "webm"}`, { type: blob.type });
      const up = await api.upload(file, (f) => setSending(`Uploading ${Math.round(f * 100)}%`));
      const r = await api.post("/api/sessions", { kind: "file", path: up.path, name: tl.meta.name });
      setSending("");
      location.href = `${ENGINE}/#/s/${r.id}`;
    } catch (err: any) {
      setSending("");
      toast.show(err.message, true);
    }
  };
  return (
    <div>
      <div className="row" style={{ marginBottom: 10 }}>
        <span className="pill run">{phase === "loading" ? "loading Argus Lite…" : phase === "running" ? "Argus Lite · on this phone" : "finished"}</span>
        <span className="grow" />
        {phase !== "done" ? <button className="btn danger small" onClick={stop}>Stop</button>
          : <button className="btn small" onClick={onExit}>New analysis</button>}
      </div>
      <Console tl={tl} sid="lite" running={phase === "running"} thumb={null} live={phase !== "done"} compact />
      {phase === "done" && (
        <div style={{ marginTop: 14 }}>
          {ENGINE && <button className="btn primary" onClick={send} disabled={!!sending}>{sending || "Send the recording to the PC for full analysis"}</button>}
          <div style={{ marginTop: 14 }}><Evidence tl={tl} sid="" onSeek={() => undefined} /></div>
        </div>
      )}
      {toast.el}
    </div>
  );
}

function App() {
  const [engine, setEngineState] = useState(ENGINE);
  const [tab, setTab] = useState<"radar" | "lips">(() => (location.hash.includes("lips") ? "lips" : "radar"));
  const [facing, setFacing] = useState<"user" | "environment">("environment");
  const [pub, setPub] = useState<Publisher | null>(null);
  const [lite, setLite] = useState<MediaStream | null>(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  const startStream = async () => {
    setBusy(true);
    try {
      const s = await openCamera(undefined, undefined, facing);
      const p = await publish(s, { name: `Phone ${new Date().toLocaleString()}`, source: "phone", device: navigator.userAgent.slice(0, 80) });
      localStreams.set(p.session, s);
      setPub(p);
    } catch (e: any) {
      toast.show(e.name === "NotAllowedError" ? "Allow the camera and microphone for Deception Radar." : e.message, true);
    }
    setBusy(false);
  };
  const startLite = async () => {
    setBusy(true);
    try {
      setLite(await openCamera(undefined, undefined, facing));
    } catch (e: any) {
      toast.show(e.message, true);
    }
    setBusy(false);
  };

  let body;
  if (pub) {
    body = <StreamMode pub={pub} onExit={() => { api.post(`/api/sessions/${pub.session}/stop`).catch(() => undefined); pub.stop(); setPub(null); }} />;
  } else if (lite) {
    body = <LiteMode stream={lite} onExit={() => setLite(null)} />;
  } else if (tab === "lips") {
    body = <LipsTab engine={engine} />;
  } else {
    body = (
      <div className="m-home">
        <h1 className="h-page">Point the camera at the person</h1>
        <p className="lede">Face, gaze, voice and words against the person's own baseline. Every flag comes with its reasons.</p>
        <div className="judge" role="group" aria-label="Camera">
          <button className="btn small" aria-pressed={facing === "environment"} onClick={() => setFacing("environment")}>Back camera</button>
          <button className="btn small" aria-pressed={facing === "user"} onClick={() => setFacing("user")}>Front camera</button>
        </div>
        <div className="card m-card">
          <h2>Full analysis on the PC</h2>
          <p className="muted">The phone is Argus's camera: the full engine works on the PC and the result shows here.</p>
          <button className="btn primary" disabled={!engine || busy} onClick={startStream}>Stream to Argus</button>
          {!engine && <p className="muted mono">Pair with the PC first.</p>}
        </div>
        <div className="card m-card">
          <h2>Analyse on this phone</h2>
          <p className="muted">Argus Lite works without the PC: face, voice and speech recognition of the phone. Fewer signals, same rules.</p>
          <button className="btn" disabled={busy} onClick={startLite}>Start Argus Lite</button>
        </div>
        <SendToPc engine={engine} />
        <Pairing onPaired={setEngineState} />
      </div>
    );
  }
  return (
    <div className="shell">
      <header className="topbar">
        <span className="brand"><BrandMark /><span><span className="brand-name">Deception Radar</span><br />
          <span className="brand-sub">{engine ? "PAIRED · " + engine.replace(/^https?:\/\//, "") : "NOT PAIRED"}</span></span></span>
      </header>
      {!pub && !lite && (
        <div className="m-tabs" role="tablist" aria-label="Mode">
          <button role="tab" aria-selected={tab === "radar"} onClick={() => setTab("radar")}>Radar</button>
          <button role="tab" aria-selected={tab === "lips"} onClick={() => setTab("lips")}>Lip reading</button>
          {engine && <a href={`${engine}/#/`}>All tools</a>}
        </div>
      )}
      <main style={{ paddingBottom: 110 }}>{body}</main>
      <Disclaimer text={DISCLAIMER} />
      {toast.el}
    </div>
  );
}

// aperta dal motore stesso (http://pc:7340/m/ nel browser del telefono): il PC è quello che la serve
if (!ENGINE && location.pathname.startsWith("/m")) setEngine(location.origin);

createRoot(document.getElementById("root")!).render(<App />);
