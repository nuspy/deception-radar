import { useEffect, useState } from "react";
import { api, type SessionRow } from "../api";
import { SessionLink } from "./Home";
import { useToast } from "../components/common";

export function Sessions() {
  const [rows, setRows] = useState<SessionRow[] | null>(null);
  const [q, setQ] = useState("");
  const [onlyFlagged, setOnlyFlagged] = useState(false);
  const toast = useToast();
  const load = () => api.get("/api/sessions").then(setRows).catch((e) => toast.show(e.message, true));
  useEffect(() => {
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);
  const list = (rows ?? []).filter((s) => (!q || s.name.toLowerCase().includes(q.toLowerCase())) && (!onlyFlagged || s.flagged > 0));
  const remove = async (s: SessionRow) => {
    if (!window.confirm(`Delete “${s.name}” and all its files?`)) return;
    try {
      await api.del(`/api/sessions/${s.id}`);
      load();
    } catch (e: any) {
      toast.show(e.message, true);
    }
  };
  return (
    <div>
      <h1 className="h-page">Evidence</h1>
      <p className="lede">Every analysis is kept with its video, transcript and flagged claims, ready to review and export.</p>
      <div className="row" style={{ marginBottom: 14 }}>
        <input type="text" placeholder="Search by name" aria-label="Search sessions" value={q} onChange={(e) => setQ(e.target.value)} style={{ maxWidth: 360 }} />
        <label className="check"><input type="checkbox" checked={onlyFlagged} onChange={(e) => setOnlyFlagged(e.target.checked)} /> Only with flagged claims</label>
      </div>
      {rows == null ? <p className="muted">Loading…</p> : list.length === 0 ? (
        <p className="muted">No sessions yet. <a href="#/radar">Start an analysis</a>.</p>
      ) : (
        <div className="sess-list">
          {list.map((s) => (
            <div key={s.id} style={{ display: "grid", gridTemplateColumns: "1fr auto", gap: 8, alignItems: "stretch" }}>
              <SessionLink s={s} />
              <button className="btn ghost small" onClick={() => remove(s)} aria-label={`Delete ${s.name}`}>Delete</button>
            </div>
          ))}
        </div>
      )}
      {toast.el}
    </div>
  );
}
