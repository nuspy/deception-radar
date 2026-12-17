// Profili delle persone: linea di base da più video e, quando le etichette bastano, pesi personali.
import { useEffect, useState } from "react";
import { api } from "../api";
import { go } from "../router";
import { fmtDate, useToast } from "../components/common";

export interface ProfileRow {
  id: string;
  name: string;
  sessions: number;
  baseline_claims: number;
  false: number;
  true: number;
  weights_active: boolean;
  metrics: { auc_general: number | null; auc_personal: number | null; sessions: number } | null;
  has_face: boolean;
  has_voice: boolean;
}

export function People({ pid }: { pid?: string }) {
  return pid ? <ProfileDetail pid={pid} /> : <ProfileList />;
}

function ProfileList() {
  const [rows, setRows] = useState<ProfileRow[] | null>(null);
  const [name, setName] = useState("");
  const toast = useToast();
  const load = () => api.get("/api/profiles").then(setRows).catch((e) => toast.show(e.message, true));
  useEffect(() => { load(); }, []);
  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    await api.post("/api/profiles", { name });
    setName("");
    load();
  };
  return (
    <div>
      <h1 className="h-page">People</h1>
      <p className="lede">A profile gathers the analyses of one person: their usual voice, gaze, blinking and expressions build the baseline,
        and your ratings of their claims teach Argus which signals matter for them.</p>
      {rows == null ? <p className="muted">Loading…</p> : rows.length === 0 ? (
        <p className="muted">No profile yet. Open an analysis and choose “New profile from this person”, or create one here.</p>
      ) : (
        <div className="sess-list">
          {rows.map((p) => (
            <a key={p.id} className="card sess" href={`#/people/${p.id}`}>
              <span className="sess-name">{p.name}</span>
              <span className={`pill${p.weights_active ? " ok" : ""}`}>{p.weights_active ? "personal weights on" : "baseline only"}</span>
              <span className="sess-meta">
                <span>{p.sessions} videos</span><span>{p.baseline_claims} baseline claims</span>
                <span>{p.false} false · {p.true} true labelled</span>
                <span>{[p.has_face && "face", p.has_voice && "voice"].filter(Boolean).join(" + ") || "no identity yet"}</span>
              </span>
            </a>
          ))}
        </div>
      )}
      <form className="row" style={{ marginTop: 18 }} onSubmit={create}>
        <input type="text" aria-label="New profile name" placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} style={{ maxWidth: 320 }} />
        <button className="btn" disabled={!name.trim()}>Create profile</button>
      </form>
      {toast.el}
    </div>
  );
}

function ProfileDetail({ pid }: { pid: string }) {
  const [p, setP] = useState<any>(null);
  const toast = useToast();
  const load = () => api.get(`/api/profiles/${pid}`).then(setP).catch((e) => toast.show(e.message, true));
  useEffect(() => { load(); }, [pid]);
  if (!p) return <p className="muted">Loading…</p>;
  const w = p.weights || {};
  const mult = Object.entries((w.mult || {}) as Record<string, number>).filter(([, v]) => Math.abs(v - 1) >= 0.05)
    .sort((a, b) => Math.abs(b[1] - 1) - Math.abs(a[1] - 1));
  const lc = p.labels_count || {};
  return (
    <div>
      <a href="#/people" className="btn small ghost">All people</a>
      <h1 className="h-page">{p.name}</h1>
      <p className="lede">{p.sessions} videos · {p.baseline_claims} claims in the baseline · labels: {lc.false ?? 0} false, {lc.true ?? 0} true
        ({lc.human ?? 0} from your ratings, {lc.sources ?? 0} from online verification)</p>
      <div className="card" style={{ marginBottom: 14 }}>
        <div className="eyebrow">Personal weights</div>
        {w.active ? (
          <p>On: tested by leaving one video out at a time, they separate false from true claims better than the general weights
            (AUC {w.metrics?.auc_personal} vs {w.metrics?.auc_general}).</p>
        ) : w.enough ? (
          <p>Not used: with this person they do not beat the general weights
            {w.metrics ? ` (AUC ${w.metrics.auc_personal} vs ${w.metrics.auc_general})` : ""}.</p>
        ) : (
          <p>Not enough labelled claims yet: needed {w.needed?.false ?? 10} false and {w.needed?.true ?? 30} true
            (now {lc.false ?? 0} and {lc.true ?? 0}). Rate claims with the sliders in the evidence index.</p>
        )}
        {mult.length > 0 && (
          <table className="contribs">
            <thead><tr><th>Signal</th><th>Weight for this person</th></tr></thead>
            <tbody>{mult.slice(0, 12).map(([k, v]) => <tr key={k}><td>{k.replace(/_/g, " ")}</td><td className="num">×{v.toFixed(2)}</td></tr>)}</tbody>
          </table>
        )}
        <button className="btn small" style={{ marginTop: 10 }} onClick={() => api.post(`/api/profiles/${pid}/recompute`).then(load)}>Recompute</button>
      </div>
      <div className="card" style={{ marginBottom: 14 }}>
        <div className="eyebrow">Videos</div>
        {(p.session_rows || []).map((s: any) => (
          <div className="row" key={s.id} style={{ padding: "8px 0", borderBottom: "1px solid var(--line-soft)" }}>
            <a href={`#/s/${s.id}`} className="grow">{s.name}</a>
            <span className="muted mono">{fmtDate(s.created)}</span>
          </div>
        ))}
      </div>
      <div className="row">
        <button className="btn danger small" onClick={async () => {
          if (!window.confirm(`Delete the profile “${p.name}”? The analyses stay.`)) return;
          await api.del(`/api/profiles/${pid}`);
          go("people");
        }}>Delete profile</button>
      </div>
      {toast.el}
    </div>
  );
}

/** «Who is it?» per una nuova analisi: il profilo scelto va con la richiesta. */
export function PersonPicker({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const [rows, setRows] = useState<ProfileRow[]>([]);
  useEffect(() => { api.get("/api/profiles").then(setRows).catch(() => undefined); }, []);
  if (!rows.length) return null;
  return (
    <label className="row mono muted" style={{ fontSize: "0.85rem", marginBottom: 14 }}>
      Who is it?
      <select aria-label="Person profile for the next analysis" value={value} onChange={(e) => onChange(e.target.value)} style={{ maxWidth: 300 }}>
        <option value="">Unknown person</option>
        {rows.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
      </select>
    </label>
  );
}
