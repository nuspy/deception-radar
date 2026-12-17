// Riscontro in rete e uscite, con l'avanzamento dei lavori.
import { useCallback, useEffect, useState } from "react";
import { api, url } from "../api";
import { fmtSize } from "./common";

interface Job {
  id: string;
  kind: string;
  state: string;
  progress: number;
  message: string;
  result?: Record<string, unknown> | null;
  error?: string | null;
  created: number;
}

const KIND_LABEL: Record<string, string> = {
  factcheck: "Other reports", "export-video": "Side-by-side video", "export-html": "HTML page",
  "export-clips": "Clips video", reanalyze: "Re-analysis", plausibility: "Content plausibility",
  lipreading: "Lip reading", "lipread-person": "Lip reading (one person)",
};

const LIP_USES: [string, string, string][] = [
  ["voice", "Check lips against voice", "What the lips say beside what was heard; a note where they disagree far more than usual (dubbing, editing, another speaker)."],
  ["speaker", "Use lips to find the speaker", "With several faces, the one whose lips say the words heard; the others never count for the claim."],
  ["offmic", "Read other people off-mic", "People in view who speak away from the microphone: their words as a caption above their face."],
  ["silent", "Transcribe where there is no sound", "Where the person's lips move and nothing was heard, the lip-read words become a claim marked “lip-read”."],
];

type LipModels = Record<string, { label: string; wer: number }>;
const lipListeners = new Set<() => void>();

/** I modelli di lettura labiale installati; si ricaricano da soli quando uno scaricamento finisce. */
export function useLipModels(): LipModels | null {
  const [models, setModels] = useState<LipModels | null>(null);
  useEffect(() => {
    const load = () => api.get("/api/lipreading").then((r) => setModels(r.installed)).catch(() => setModels({}));
    load();
    lipListeners.add(load);
    return () => { lipListeners.delete(load); };
  }, []);
  return models;
}

/** Scarica i modelli dalle fonti dei loro autori, dopo che l'utente ne accetta i termini. */
export function LipModelsDownload({ compact }: { compact?: boolean }) {
  const [info, setInfo] = useState<any>(null);
  const [langs, setLangs] = useState<string[]>([]);
  const [accept, setAccept] = useState(false);
  const [job, setJob] = useState<{ id: string; progress: number; message: string } | null>(null);
  const [error, setError] = useState("");
  const load = () => api.get("/api/lipreading").then((r) => {
    setInfo(r);
    const missing = Object.keys(r.available).filter((k) => !r.installed[k]);
    setLangs((cur) => (cur.length ? cur.filter((k) => missing.includes(k)) : missing.filter((k) => ["en", "it"].includes(k))));
    if (r.installing) setJob({ id: r.installing.id, progress: r.installing.progress, message: r.installing.message });
  }).catch(() => undefined);
  useEffect(() => { load(); }, []);
  useEffect(() => {
    if (!job) return;
    const t = window.setInterval(async () => {
      try {
        const j = await api.get(`/api/jobs/${job.id}`);
        if (j.state === "done" || j.state === "error" || j.state === "canceled") {
          setJob(null);
          if (j.state !== "done") setError(j.error || j.state);
          load();
          lipListeners.forEach((f) => f());
        } else setJob({ id: j.id, progress: j.progress, message: j.message });
      } catch { /* si riprova */ }
    }, 1000);
    return () => clearInterval(t);
  }, [job?.id]);
  if (!info) return null;
  const missing = Object.entries(info.available as Record<string, { label: string; wer: number; mb: number }>)
    .filter(([k]) => !info.installed[k]);
  if (!missing.length && !job) return null;
  const mb = missing.filter(([k]) => langs.includes(k)).reduce((s, [, m]) => s + (m.mb || 0), 0);
  const start = async () => {
    setError("");
    try {
      const r = await api.post("/api/lipreading/install", { langs, accept: true });
      setJob({ id: r.job, progress: 0, message: "starting" });
    } catch (e: any) {
      setError(e.message);
    }
  };
  return (
    <div className={compact ? "lip-dl" : "card lip-dl"}>
      <div className="eyebrow">Lip reading models</div>
      <h3 style={{ margin: "6px 0" }}>{Object.keys(info.installed).length ? "Download more languages" : "Download the lip reading models"}</h3>
      {job ? (
        <>
          <p className="muted mono" role="status" style={{ margin: "4px 0" }}>{job.message}</p>
          <div className="bar"><span style={{ width: `${job.progress * 100}%` }} /></div>
        </>
      ) : (
        <>
          <p className="muted" style={{ marginTop: 0 }}>{info.terms}</p>
          <p className="muted" style={{ fontSize: "0.85rem" }}>Licenses: {Object.entries(info.sources.licenses as Record<string, string>).map(([k, u], i) => (
            <span key={k}>{i ? " · " : ""}<a href={u} target="_blank" rel="noreferrer">{k}</a></span>))}</p>
          <div className="lip-dl-langs" role="group" aria-label="Languages to download">
            {missing.map(([k, m]) => (
              <label className="check" key={k}>
                <input type="checkbox" checked={langs.includes(k)}
                  onChange={() => setLangs((c) => (c.includes(k) ? c.filter((x) => x !== k) : [...c, k]))} />
                {m.label} · ~{Math.round(m.wer)}% words wrong · {(m.mb / 1000).toFixed(1)} GB
              </label>
            ))}
          </div>
          <label className="check"><input type="checkbox" checked={accept} onChange={(e) => setAccept(e.target.checked)} />
            I accept the authors' terms (research, private study, non-commercial use)</label>
          <button className="btn primary" disabled={!accept || !langs.length} onClick={start}>
            Download from the authors ({(mb / 1000).toFixed(1)} GB)</button>
          {error && <p className="error">{error}</p>}
        </>
      )}
    </div>
  );
}

function LipReadingCard({ sid, done, busy, start }: { sid: string; done: boolean; busy: boolean;
  start: (path: string, body: Record<string, unknown>, label: string) => Promise<void> }) {
  const models = useLipModels();
  const [uses, setUses] = useState<string[]>(LIP_USES.map((u) => u[0]));
  const [lang, setLang] = useState("");
  const toggle = (k: string) => setUses((u) => (u.includes(k) ? u.filter((x) => x !== k) : [...u, k]));
  const none = models != null && Object.keys(models).length === 0;
  return (
    <div className="card">
      <div className="eyebrow">Lips, not counted</div>
      <h3 style={{ margin: "6px 0" }}>Read lips</h3>
      <p className="muted" style={{ marginTop: 0 }}>A lip reading model reads the mouth of each face. It gets about 1 word in 5 wrong in
        English and 1 in 2 in other languages, so it is a second witness, never part of the index.</p>
      {none ? (
        <LipModelsDownload compact />
      ) : (
        <>
          <div className="lip-uses">
            {LIP_USES.map(([k, l, d]) => (
              <label className="check" key={k}>
                <input type="checkbox" checked={uses.includes(k)} onChange={() => toggle(k)} />
                <span><strong>{l}</strong><br /><span className="muted" style={{ fontSize: "0.85rem" }}>{d}</span></span>
              </label>
            ))}
          </div>
          <div className="row">
            <select aria-label="Lip reading language" value={lang} onChange={(e) => setLang(e.target.value)} style={{ maxWidth: 300 }}>
              <option value="">The session's language</option>
              {Object.entries(models ?? {}).map(([k, m]) => <option key={k} value={k}>{m.label} · ~{Math.round(m.wer)}% words wrong</option>)}
            </select>
            <button className="btn primary" disabled={!done || busy || !uses.length || !models}
              onClick={() => start(`/api/sessions/${sid}/lipreading`, { uses, ...(lang ? { lang } : {}) }, "Lip reading")}>Read lips</button>
          </div>
          <p className="muted" style={{ fontSize: "0.85rem", margin: "10px 0 0" }}>
            One person, the whole video, with a transcript: <a href={`#/lips/${sid}`}>Lip reading page</a></p>
        </>
      )}
    </div>
  );
}

export function Outputs({ sid, done, liveJobs, onToast }: { sid: string; done: boolean; liveJobs: Record<string, Job>;
  onToast: (m: string, err?: boolean) => void }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [exports, setExports] = useState<{ name: string; size: number }[]>([]);
  const [scope, setScope] = useState("flagged");
  const [route, setRoute] = useState<string>("");

  const refresh = useCallback(() => {
    api.get(`/api/sessions/${sid}/jobs`).then(setJobs).catch(() => undefined);
    api.get(`/api/sessions/${sid}/exports`).then(setExports).catch(() => undefined);
  }, [sid]);

  useEffect(() => {
    refresh();
    api.get("/api/routing").then((r) => {
      const fc = r.factcheck;
      if (fc.mode === "harness") {
        const h = r.harnesses.find((x: any) => x.id === fc.harness);
        setRoute(`via ${h ? h.name : fc.harness}`);
      } else setRoute(`direct: search ${r.search.mode}, read ${r.reader.mode}`);
      setScope(fc.scope || "flagged");
    }).catch(() => undefined);
  }, [refresh]);

  useEffect(() => {
    const vals = Object.values(liveJobs);
    if (!vals.length) return;
    setJobs((cur) => {
      const m = new Map(cur.map((j) => [j.id, j]));
      for (const j of vals) m.set(j.id, j);
      return [...m.values()].sort((a, b) => a.created - b.created);
    });
    if (vals.some((j) => j.state === "done" || j.state === "error")) refresh();
  }, [liveJobs, refresh]);

  const start = async (path: string, body: Record<string, unknown>, label: string) => {
    try {
      await api.post(path, body);
      onToast(`${label} started`);
      refresh();
    } catch (e: any) {
      onToast(`${label}: ${e.message}`, true);
    }
  };

  const active = (kind: string) => jobs.some((j) => j.kind === kind && (j.state === "running" || j.state === "queued"));

  return (
    <div className="exports">
      {!done && <p className="muted">Outputs and online verification become available when the analysis has finished.</p>}
      <div className="card">
        <div className="eyebrow">After the analysis</div>
        <h3 style={{ margin: "6px 0" }}>Find other reports</h3>
        <p className="muted" style={{ marginTop: 0 }}>Looks for other reports about each claim and lists them as references: whether they agree, disagree or say nothing. They never change the index, which comes only from voice and expressions. Runs {route}.</p>
        <div className="row">
          <select aria-label="Claims to verify" value={scope} onChange={(e) => setScope(e.target.value)} style={{ maxWidth: 260 }}>
            <option value="flagged">Flagged claims only</option>
            <option value="all">All checkable claims</option>
          </select>
          <button className="btn primary" disabled={!done || active("factcheck")}
            onClick={() => start(`/api/sessions/${sid}/factcheck`, { scope }, "Search for other reports")}>Find other reports</button>
        </div>
      </div>
      <div className="card">
        <div className="eyebrow">Content, not counted</div>
        <h3 style={{ margin: "6px 0" }}>Check content plausibility</h3>
        <p className="muted" style={{ marginTop: 0 }}>An LLM reasons only on technical, historical and contextual grounds, without news or web searches,
          and gives each claim a plausibility from 0 to 100 with its assumptions. A note beside the claim: it never changes the index.</p>
        <button className="btn" disabled={!done || active("plausibility")}
          onClick={() => start(`/api/sessions/${sid}/plausibility`, { scope: "all" }, "Plausibility check")}>Check content plausibility</button>
      </div>
      <LipReadingCard sid={sid} done={done} busy={active("lipreading")} start={start} />
      <div className="exp-actions">
        {([
          ["video", "Side-by-side video", "The original with the analysis panel and explanations beside it."],
          ["html", "HTML page", "Video, transcript with deceptive sentences in red; click to replay and read why."],
          ["clips", "Clips video", "Only the flagged moments, each with the analysis and its explanation."],
        ] as const).map(([k, l, d]) => (
          <div className="card" key={k}>
            <h3 style={{ margin: "0 0 6px", fontSize: "1rem" }}>{l}</h3>
            <p className="muted" style={{ margin: "0 0 12px", fontSize: "0.9rem" }}>{d}</p>
            <button className="btn" disabled={!done || active(`export-${k}`)}
              onClick={() => start(`/api/sessions/${sid}/exports`, { kind: k }, l)}>Create {l.toLowerCase()}</button>
          </div>
        ))}
      </div>
      {jobs.length > 0 && (
        <div>
          <div className="eyebrow" style={{ marginBottom: 8 }}>Jobs</div>
          <div className="exports">
            {[...jobs].reverse().slice(0, 12).map((j) => (
              <div className="job" key={j.id}>
                <div>
                  <strong>{KIND_LABEL[j.kind] ?? j.kind}</strong>
                  <div className="muted mono" style={{ fontSize: "0.78rem" }}>{j.state} · {j.error || j.message}</div>
                  {(j.state === "running" || j.state === "queued") && (
                    <div className="bar" style={{ marginTop: 6 }}><span style={{ width: `${j.progress * 100}%` }} /></div>
                  )}
                </div>
                {(j.state === "running" || j.state === "queued") && (
                  <button className="btn small ghost" onClick={() => api.post(`/api/jobs/${j.id}/cancel`).then(refresh)}>Cancel</button>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
      {exports.length > 0 && (
        <div>
          <div className="eyebrow" style={{ marginBottom: 8 }}>Files</div>
          <div className="exports">
            {exports.map((x) => (
              <div className="job" key={x.name}>
                <div>
                  <a href={url(`/api/sessions/${sid}/exports/${x.name}`)} target="_blank" rel="noreferrer">{x.name}</a>
                  <div className="muted mono" style={{ fontSize: "0.78rem" }}>{fmtSize(x.size)}</div>
                </div>
                <button className="btn small" onClick={() => api.post(`/api/sessions/${sid}/exports/${x.name}/open`)}>Open on PC</button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
