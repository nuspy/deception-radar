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
  const video = useRef<HTMLVideoElement>(null);

  useEffect(() => {
    api.get("/api/sessions").then((r: SessionRow[]) => setSessions(r.filter((s) => !s.running && s.status === "done")))
      .catch(() => undefined);
  }, []);
  useEffect(() => {
    setPersons({});
    setPerson(null);
    setRes(null);
    if (!sid) return;
    api.get(`/api/sessions/${sid}`).then((m) => {
      const p: Record<string, number> = m.persons || {};
      setPersons(p);
      const top = Object.entries(p).sort((a, b) => b[1] - a[1])[0];
      if (top) setPerson(Number(m.subject ?? top[0]));
    }).catch((e) => toast.show(e.message, true));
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
          setRes(await api.get(`/api/sessions/${sid}/lipread/${person}`));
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
      <div className="card lips-setup">
        <div className="field">
          <label htmlFor="lsess">Video</label>
          <select id="lsess" value={sid || ""} onChange={(e) => go(e.target.value ? `lips/${e.target.value}` : "lips")}>
            <option value="">Choose an analysed video…</option>
            {sessions.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <span className="help">A new video? Analyse it first from <a href="#/">New analysis</a>: the faces found there are the ones you can read.</span>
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
                    ) : <span className="pill">no sound heard</span>}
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
