import { useEffect, useRef, useState } from "react";
import qrcode from "qrcode-generator";
import { api, type SessionRow } from "../api";
import { go } from "../router";
import { localStreams, openCamera, publish } from "../webrtc";
import { LabelPill, fmtDate, useToast } from "../components/common";
import { PersonPicker } from "./People";

interface Win { hwnd: number; title: string; process: string; pid: number; has_audio?: boolean }

function FileSource({ onError, profile }: { onError: (m: string) => void; profile: string }) {
  const [over, setOver] = useState(false);
  const [prog, setProg] = useState<number | null>(null);
  const [mode, setMode] = useState("fast");
  const input = useRef<HTMLInputElement>(null);
  const send = async (f: File) => {
    try {
      setProg(0);
      const up = await api.upload(f, setProg);
      const r = await api.post("/api/sessions", { kind: "file", path: up.path, name: up.name, mode, profile: profile || undefined });
      go(`s/${r.id}`);
    } catch (e: any) {
      setProg(null);
      onError(e.message);
    }
  };
  return (
    <div className="card source">
      <h2>Video file</h2>
      <p>Any video or audio file from this PC. Argus analyses it faster than real time; you watch the analysis while it plays.</p>
      <div className={`drop${over ? " over" : ""}`} role="button" tabIndex={0}
        onClick={() => input.current?.click()} onKeyDown={(e) => e.key === "Enter" && input.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files[0]; if (f) send(f); }}>
        {prog == null ? "Drop a video here or choose a file" : `Uploading ${Math.round(prog * 100)}%`}
      </div>
      {prog != null && <div className="bar"><span style={{ width: `${prog * 100}%` }} /></div>}
      <input ref={input} type="file" accept="video/*,audio/*" hidden onChange={(e) => e.target.files?.[0] && send(e.target.files[0])} />
      <label className="check"><input type="checkbox" checked={mode === "paced"} onChange={(e) => setMode(e.target.checked ? "paced" : "fast")} />
        Analyse at playback speed (like a live feed)</label>
    </div>
  );
}

function UrlSource({ onError, profile }: { onError: (m: string) => void; profile: string }) {
  const [u, setU] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const r = await api.post("/api/sessions", { kind: "url", url: u.trim(), profile: profile || undefined });
      go(`s/${r.id}`);
    } catch (err: any) {
      onError(err.message);
      setBusy(false);
    }
  };
  return (
    <form className="card source" onSubmit={submit}>
      <h2>Video online</h2>
      <p>A link from YouTube, Facebook, X, TikTok, Instagram, Vimeo and most video sites. Argus downloads it first.</p>
      <div className="field" style={{ marginBottom: 0 }}>
        <label htmlFor="url">Link</label>
        <input id="url" type="url" inputMode="url" placeholder="https://…" value={u} onChange={(e) => setU(e.target.value)} required />
      </div>
      <button className="btn primary" disabled={busy || !u.trim()}>{busy ? "Starting…" : "Download and analyse"}</button>
    </form>
  );
}

function WebcamSource({ onError, profile }: { onError: (m: string) => void; profile: string }) {
  const [cams, setCams] = useState<MediaDeviceInfo[]>([]);
  const [mics, setMics] = useState<MediaDeviceInfo[]>([]);
  const [cam, setCam] = useState("");
  const [mic, setMic] = useState("");
  const [busy, setBusy] = useState(false);
  const load = async () => {
    try {
      const d = await navigator.mediaDevices.enumerateDevices();
      setCams(d.filter((x) => x.kind === "videoinput"));
      setMics(d.filter((x) => x.kind === "audioinput"));
    } catch {
      /* nessun permesso ancora */
    }
  };
  useEffect(() => { load(); }, []);
  const start = async () => {
    setBusy(true);
    try {
      const s = await openCamera(cam || undefined, mic || undefined);
      await load();
      const p = await publish(s, { name: `Webcam ${new Date().toLocaleString()}`, source: "webcam",
        device: s.getVideoTracks()[0]?.label, profile: profile || undefined });
      localStreams.set(p.session, s);
      go(`s/${p.session}`);
    } catch (e: any) {
      onError(e.name === "NotAllowedError" ? "Camera or microphone blocked: allow them in the browser and retry." : e.message);
      setBusy(false);
    }
  };
  const secure = window.isSecureContext;
  return (
    <div className="card source">
      <h2>Webcam on this PC</h2>
      <p>Real-time analysis from a camera and microphone connected to the PC. The first minute builds the person's baseline.</p>
      {!secure && <p className="error">Open the radar on http://127.0.0.1 or localhost: browsers allow the camera only there.</p>}
      {cams.length > 1 && (
        <select aria-label="Camera" value={cam} onChange={(e) => setCam(e.target.value)}>
          <option value="">Default camera</option>
          {cams.map((c) => <option key={c.deviceId} value={c.deviceId}>{c.label || "Camera"}</option>)}
        </select>
      )}
      {mics.length > 1 && (
        <select aria-label="Microphone" value={mic} onChange={(e) => setMic(e.target.value)}>
          <option value="">Default microphone</option>
          {mics.map((c) => <option key={c.deviceId} value={c.deviceId}>{c.label || "Microphone"}</option>)}
        </select>
      )}
      <button className="btn primary" disabled={busy || !secure} onClick={start}>{busy ? "Connecting…" : "Start live analysis"}</button>
    </div>
  );
}

function WindowSource({ onError, profile }: { onError: (m: string) => void; profile: string }) {
  const [wins, setWins] = useState<Win[] | null>(null);
  const [audio, setAudio] = useState(true);
  const list = () => api.get("/api/windows").then(setWins).catch((e) => onError(e.message));
  const pick = async (w: Win) => {
    try {
      const r = await api.post("/api/sessions", { kind: "window", hwnd: w.hwnd, title: w.title, pid: w.pid,
        process: w.process, audio, profile: profile || undefined });
      go(`s/${r.id}`);
    } catch (e: any) {
      onError(e.message);
    }
  };
  return (
    <div className="card source">
      <h2>App window</h2>
      <p>Teams, Zoom, WhatsApp, Viber, Telegram, Skype, Meet in a browser: Argus captures the window and only that app's sound.</p>
      <label className="check"><input type="checkbox" checked={audio} onChange={(e) => setAudio(e.target.checked)} /> Capture the app's audio</label>
      {wins == null ? (
        <button className="btn" onClick={list}>Choose a window</button>
      ) : (
        <div className="win-list">
          {wins.map((w) => (
            <button key={w.hwnd} className="btn small win-item" onClick={() => pick(w)}>
              <span className="grow" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{w.title}</span>
              <span className="muted mono">{w.process}</span>
            </button>
          ))}
          <button className="btn small ghost" onClick={list}>Refresh</button>
        </div>
      )}
    </div>
  );
}

function PhoneSource() {
  const [urls, setUrls] = useState<string[]>([]);
  const [sel, setSel] = useState(0);
  useEffect(() => {
    api.get("/api/pairing").then((p) => {
      const list: string[] = p.urls.length ? p.urls : [location.origin];
      // Tailscale prima: funziona anche fuori casa
      list.sort((a, b) => Number(/\/\/100\./.test(b)) - Number(/\/\/100\./.test(a)));
      setUrls(list);
    }).catch(() => undefined);
  }, []);
  const target = urls[sel] ? `deceptionradar://pair?engine=${encodeURIComponent(urls[sel])}` : "";
  let svg = "";
  if (target) {
    const q = qrcode(0, "M");
    q.addData(target);
    q.make();
    svg = q.createSvgTag({ cellSize: 4, margin: 2, scalable: true });
  }
  return (
    <div className="card source">
      <h2>Phone (iPhone or Android)</h2>
      <p>Open the Deception Radar app and scan this code. The phone streams its camera to Argus, or analyses on its own.</p>
      {svg && <div className="qr" dangerouslySetInnerHTML={{ __html: svg }} aria-label={`Pairing code for ${urls[sel]}`} role="img" />}
      {urls.length > 1 && (
        <select aria-label="Network" value={sel} onChange={(e) => setSel(+e.target.value)}>
          {urls.map((u, i) => <option key={u} value={i}>{u}</option>)}
        </select>
      )}
      <p className="mono muted" style={{ fontSize: "0.8rem" }}>{urls[sel]}</p>
    </div>
  );
}

function MeetingSource() {
  return (
    <div className="card source">
      <h2>Meetings and browser calls</h2>
      <p>The browser extension analyses one participant's video in Google Meet, Teams, Zoom, Webex, Jitsi and Whereby. Zoom and the meeting bots are set up in Settings.</p>
      <div className="row">
        <a className="btn" href="#/settings/connectors">Extension and meeting apps</a>
      </div>
    </div>
  );
}

export function Home() {
  const toast = useToast();
  const [recent, setRecent] = useState<SessionRow[]>([]);
  useEffect(() => {
    api.get("/api/sessions").then((r) => setRecent(r.slice(0, 5))).catch(() => undefined);
  }, []);
  const err = (m: string) => toast.show(m, true);
  const [profile, setProfile] = useState(() => { try { return localStorage.getItem("radarProfile") || ""; } catch { return ""; } });
  const pick = (v: string) => { setProfile(v); try { localStorage.setItem("radarProfile", v); } catch { /* niente */ } };
  return (
    <div>
      <h1 className="h-page">What should Argus watch?</h1>
      <p className="lede">Face, gaze, voice and words, measured together against the person's own baseline. Every flag comes with its reasons.</p>
      <PersonPicker value={profile} onChange={pick} />
      <div className="sources">
        <FileSource onError={err} profile={profile} />
        <UrlSource onError={err} profile={profile} />
        <WebcamSource onError={err} profile={profile} />
        <WindowSource onError={err} profile={profile} />
        <PhoneSource />
        <MeetingSource />
      </div>
      {recent.length > 0 && (
        <section style={{ marginTop: 28 }}>
          <div className="row" style={{ marginBottom: 10 }}>
            <h2 className="eyebrow grow">Recent sessions</h2>
            <a href="#/sessions" className="btn small ghost">All sessions</a>
          </div>
          <div className="sess-list">
            {recent.map((s) => <SessionLink key={s.id} s={s} />)}
          </div>
        </section>
      )}
      {toast.el}
    </div>
  );
}

export function SessionLink({ s }: { s: SessionRow }) {
  return (
    <a className="card sess" href={s.source_kind?.startsWith("lips") ? `#/lips/${s.id}` : `#/s/${s.id}`}>
      <span className="sess-name">{s.name}</span>
      {s.running ? <span className="pill run">{s.phase} {s.progress ? Math.round(s.progress * 100) + "%" : ""}</span>
        : s.flagged ? <LabelPill label="LIE" p={null} /> : <span className="pill">{s.status}</span>}
      <span className="sess-meta">
        <span>{fmtDate(s.created)}</span>
        <span>{s.source_kind?.startsWith("lips") ? "lip reading only" : s.source_kind}</span>
        {s.duration ? <span>{Math.round(s.duration)} s</span> : null}
        {!s.source_kind?.startsWith("lips") && <span>{s.claims} claims · {s.flagged} flagged</span>}
      </span>
    </a>
  );
}
