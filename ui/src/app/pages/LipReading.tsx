// Lettura labiale di una persona, su tutto il video o su un intervallo: trascrizione con i tempi,
// riproduzione al clic, sottotitoli da scaricare. Mai nell'indice.
import { useEffect, useRef, useState } from "react";
import { api, url, type SessionRow } from "../api";
import { go } from "../router";
import { useToast } from "../components/common";
import { useLipModels } from "../components/Outputs";

interface Segment { start: number; end: number; text: string; heard: string; match: number | null }
interface Result { person: number; lang: string; model: string; wer: number; segments: Segment[] }

function mmss(t: number): string {
  const m = Math.floor(t / 60);
  const s = t - m * 60;
  return `${m}:${s.toFixed(1).padStart(4, "0")}`;
}

function parseTime(v: string): number | null {
  if (!v.trim()) return null;
  const p = v.split(":").map(Number);
  if (p.some((x) => Number.isNaN(x))) return null;
  return p.length === 2 ? p[0] * 60 + p[1] : p[0];
}

function srt(segs: Segment[]): string {
  const ts = (t: number) => {
    const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = Math.floor(t % 60), ms = Math.round((t % 1) * 1000);
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")},${String(ms).padStart(3, "0")}`;
  };
  return segs.map((x, i) => `${i + 1}\n${ts(x.start)} --> ${ts(x.end)}\n${x.text}\n`).join("\n");
}

function download(name: string, text: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

/** Un video nuovo, solo per la lettura labiale: nessuna analisi della voce, nessun indice. */
function NewLipVideo({ lang, onStarted, onError }: { lang: string; onStarted: (id: string, job: string) => void;
  onError: (m: string) => void }) {
  const [link, setLink] = useState("");
  const [prog, setProg] = useState<number | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const start = async (body: Record<string, unknown>) => {
    try {
      const r = await api.post("/api/lips", { ...body, ...(lang ? { lang } : {}) });
      setProg(null);
      setLink("");
      onStarted(r.id, r.job);
    } catch (e: any) {
      setProg(null);
      onError(e.message);
    }
  };
  const upload = async (f: File) => {
    try {
      setProg(0);
      const up = await api.upload(f, setProg);
      await start({ kind: "file", path: up.path, name: up.name });
    } catch (e: any) {
      setProg(null);
      onError(e.message);
    }
  };
  return (
    <div className="card lips-new">
      <div className="eyebrow">Lip reading only</div>
      <h2 style={{ margin: "6px 0" }}>Read the lips in a new video</h2>
      <p className="muted" style={{ marginTop: 0 }}>Only the faces are tracked and the lips read: no voice analysis, no deception index.
        The person on screen the longest is read first; choose the others below.</p>
      <div className="lips-new-row">
        <button className="btn" disabled={prog != null} onClick={() => file.current?.click()}>
          {prog == null ? "Choose a video" : `Uploading ${Math.round(prog * 100)}%`}</button>
        <input ref={file} type="file" accept="video/*" hidden aria-label="Video for lip reading"
          onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
        <form className="lips-new-link" onSubmit={(e) => { e.preventDefault(); if (link.trim()) start({ kind: "url", url: link.trim() }); }}>
          <input type="url" inputMode="url" aria-label="Video link for lip reading" placeholder="https://… (YouTube, Facebook, Instagram…)"
            value={link} onChange={(e) => setLink(e.target.value)} />
          <button className="btn primary" disabled={!link.trim()}>Read lips from link</button>
        </form>
      </div>
    </div>
  );
}

export function LipReading({ sid }: { sid?: string }) {
  const toast = useToast();
  const models = useLipModels();
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [persons, setPersons] = useState<Record<string, number>>({});
  const [person, setPerson] = useState<number | null>(null);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [lang, setLang] = useState("");
  const [job, setJob] = useState<{ id: string; progress: number; message: string } | null>(null);
  const [res, setRes] = useState<Result | null>(null);
  // sessione di sola lettura labiale (senza il rilevatore di menzogne): niente audio trascritto
  const [lipsOnly, setLipsOnly] = useState(false);
  const video = useRef<HTMLVideoElement>(null);

  const loadSessions = () => api.get("/api/sessions")
    .then((r: SessionRow[]) => setSessions(r.filter((s) => s.status === "done" || s.id === sid))).catch(() => undefined);
  const loadMeta = () => {
    if (!sid) return;
    api.get(`/api/sessions/${sid}`).then((m) => {
      const p: Record<string, number> = m.persons || {};
      setPersons(p);
      setLipsOnly(String(m.source?.kind || "").startsWith("lips"));
      const top = Object.entries(p).sort((a, b) => b[1] - a[1])[0];
      if (top) setPerson((cur) => cur ?? Number(m.subject ?? top[0]));
    }).catch((e) => toast.show(e.message, true));
  };
  useEffect(() => { loadSessions(); }, [sid]);
  useEffect(() => {
    setPersons({});
    setPerson(null);
    setRes(null);
    if (!sid) return;
    loadMeta();
    // un lavoro già in corso su questa sessione (aperta da un'altra pagina o dal telefono)
    api.get(`/api/sessions/${sid}/jobs`).then((all) => {
      const j = [...all].reverse().find((x: any) => ["lips", "lipread-person"].includes(x.kind)
        && (x.state === "running" || x.state === "queued"));
      if (j) setJob({ id: j.id, progress: j.progress, message: j.message });
    }).catch(() => undefined);
  }, [sid]);
  useEffect(() => {
    if (!sid || person == null) return;
    api.get(`/api/sessions/${sid}/lipread/${person}`).then(setRes).catch(() => setRes(null));
  }, [sid, person]);

  // avanzamento del lavoro: si chiede al motore finché finisce
  useEffect(() => {
    if (!job || !sid) return;
    const t = window.setInterval(async () => {
      try {
        const all = await api.get(`/api/sessions/${sid}/jobs`);
        const j = all.find((x: any) => x.id === job.id);
        if (!j) return;
        if (j.state === "done") {
          setJob(null);
          loadMeta();
          loadSessions();
          const p = person ?? (j.result?.person as number | undefined);
          if (p != null) {
            setPerson(p);
            setRes(await api.get(`/api/sessions/${sid}/lipread/${p}`));
          }
        } else if (j.state === "error" || j.state === "canceled") {
          setJob(null);
          toast.show(j.error || j.state, true);
        } else setJob({ id: j.id, progress: j.progress, message: j.message });
      } catch { /* si riprova */ }
    }, 1200);
    return () => clearInterval(t);
  }, [job?.id, sid, person]);

  const read = async () => {
    if (!sid || person == null) return;
    try {
      const r = await api.post(`/api/sessions/${sid}/lipread-person`, {
        person, start: parseTime(from), end: parseTime(to), ...(lang ? { lang } : {}) });
      setJob({ id: r.job, progress: 0, message: "starting" });
    } catch (e: any) {
      toast.show(e.message, true);
    }
  };
  const seek = (t: number) => {
    const v = video.current;
    if (!v) return;
    v.currentTime = Math.max(0, t - 0.3);
    v.play().catch(() => undefined);
  };
  const none = models != null && Object.keys(models).length === 0;
  const name = sessions.find((s) => s.id === sid)?.name || sid || "";

  return (
    <div className="lips">
      <h1 className="h-page">Lip reading</h1>
      <p className="lede">What a person's lips say, with or without sound. A second witness: the models get about 1 word in 5
        wrong in English and 1 in 2 in other languages, and nothing here enters the deception index.</p>
      {none && <p className="error">No lip reading model installed: run <code>python tools/install_lipreading.py</code>.</p>}
      {!none && <NewLipVideo lang={lang} onStarted={(id, jobId) => {
        go(`lips/${id}`);
        setJob({ id: jobId, progress: 0, message: "starting" });
      }} onError={(m) => toast.show(m, true)} />}
      <div className="card lips-setup">
        <div className="field">
          <label htmlFor="lsess">Video</label>
          <select id="lsess" value={sid || ""} onChange={(e) => go(e.target.value ? `lips/${e.target.value}` : "lips")}>
            <option value="">Choose a video already read or analysed…</option>
            {sessions.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          {job && !Object.keys(persons).length && (
            <span className="help">{job.message || "working"} · {Math.round(job.progress * 100)}%</span>
          )}
        </div>
        {sid && Object.keys(persons).length > 0 && (
          <div className="field">
            <span className="label-like">Person</span>
            <div className="lips-persons" role="radiogroup" aria-label="Person">
              {Object.entries(persons).sort((a, b) => b[1] - a[1]).map(([pid, secs]) => (
                <button key={pid} role="radio" aria-checked={person === Number(pid)} className="lips-person"
                  onClick={() => setPerson(Number(pid))}>
                  <img src={url(`/api/sessions/${sid}/persons/${pid}/face.jpg`)} alt={`Person ${pid}`} loading="lazy" />
                  <span className="mono">Person {pid} · {Math.round(secs)} s</span>
                </button>
              ))}
            </div>
          </div>
        )}
        {sid && (
          <div className="row lips-range">
            <div className="field">
              <label htmlFor="lfrom">From (m:ss)</label>
              <input id="lfrom" type="text" inputMode="decimal" placeholder="start" value={from} onChange={(e) => setFrom(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="lto">To (m:ss)</label>
              <input id="lto" type="text" inputMode="decimal" placeholder="end" value={to} onChange={(e) => setTo(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="llang">Language</label>
              <select id="llang" value={lang} onChange={(e) => setLang(e.target.value)}>
                <option value="">The video's language</option>
                {Object.entries(models ?? {}).map(([k, m]) => <option key={k} value={k}>{m.label}</option>)}
              </select>
            </div>
          </div>
        )}
        {sid && (
          <button className="btn primary" disabled={person == null || !!job || none} onClick={read}>
            {job ? `Reading… ${Math.round(job.progress * 100)}%` : "Read lips"}</button>
        )}
        {job && <div className="bar" style={{ marginTop: 8 }}><span style={{ width: `${job.progress * 100}%` }} /></div>}
      </div>
      {sid && res && (
        <div className="lips-result">
          <video ref={video} src={url(`/api/sessions/${sid}/media`)} controls playsInline preload="metadata" />
          <div className="card">
            <div className="row" style={{ marginBottom: 8 }}>
              <span className="eyebrow grow">{name} · person {res.person} · {res.model}</span>
              <button className="btn small" onClick={() => download(`lips-p${res.person}.srt`, srt(res.segments))}>Subtitles (.srt)</button>
              <button className="btn small" onClick={() => download(`lips-p${res.person}.txt`,
                res.segments.map((x) => `[${mmss(x.start)}–${mmss(x.end)}] ${x.text}`).join("\n"))}>Text</button>
            </div>
            {res.segments.length === 0 && <p className="muted">No stretch where this person's lips move like speech.</p>}
            <ol className="lips-segs">
              {res.segments.map((x, i) => (
                <li key={i}>
                  <button className="lips-seg" onClick={() => seek(x.start)}>
                    <span className="mono muted">{mmss(x.start)}–{mmss(x.end)}</span>
                    <span className="lips-text">{x.text}</span>
                    {x.heard ? (
                      <span className="muted lips-heard">Heard: {x.heard}{x.match != null ? ` · ${Math.round(x.match * 100)}% alike` : ""}</span>
                    ) : !lipsOnly && <span className="pill">no sound heard</span>}
                  </button>
                </li>
              ))}
            </ol>
          </div>
        </div>
      )}
      {toast.el}
    </div>
  );
}
