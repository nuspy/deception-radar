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

export function useLipModels() {
  const [models, setModels] = useState<Record<string, { label: string; wer: number }> | null>(null);
  useEffect(() => {
    api.get("/api/lipreading").then((r) => setModels(r.installed)).catch(() => setModels({}));
  }, []);
  return models;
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
        <p className="muted mono">No lip reading model installed: run <code>python tools/install_lipreading.py</code>.</p>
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
