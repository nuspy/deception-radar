// Il profilo della persona analizzata: collegare, crearne uno nuovo, accettare un suggerimento.
import { useEffect, useState } from "react";
import { api } from "../api";
import type { ProfileRow } from "../pages/People";

export function ProfileControl({ sid, running, onToast }: { sid: string; running: boolean; onToast: (m: string, err?: boolean) => void }) {
  const [rows, setRows] = useState<ProfileRow[]>([]);
  const [meta, setMeta] = useState<any>(null);
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState("");
  const load = () => {
    api.get("/api/profiles").then(setRows).catch(() => undefined);
    api.get(`/api/sessions/${sid}`).then(setMeta).catch(() => undefined);
  };
  useEffect(load, [sid, running]);
  if (!meta) return null;
  const link = async (pid: string | null) => {
    try {
      await api.post(`/api/sessions/${sid}/profile`, { profile: pid });
      onToast(pid ? "Re-analysing with this person's baseline…" : "Profile removed: re-analysing…");
      setTimeout(load, 1500);
    } catch (e: any) {
      onToast(e.message, true);
    }
  };
  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/api/profiles", { name, session: sid });
      setNaming(false);
      onToast(`Profile “${name}” created from this person`);
      setTimeout(load, 1500);
    } catch (err: any) {
      onToast(err.message, true);
    }
  };
  const sug = meta.profile_suggestion;
  return (
    <>
      {sug && !meta.profile && !running && (
        <div className="card row" style={{ width: "100%", borderColor: "var(--cyan-deep)" }} role="status">
          <span className="grow">This looks like <b>{sug.name}</b> (similarity {Math.round(sug.score * 100)}%). Use their baseline?</span>
          <button className="btn small primary" onClick={() => link(sug.id)}>Yes, it is {sug.name}</button>
        </div>
      )}
      {naming ? (
        <form className="row" onSubmit={create}>
          <input type="text" aria-label="Profile name" placeholder="Name of this person" value={name} onChange={(e) => setName(e.target.value)} style={{ width: 220 }} autoFocus />
          <button className="btn small primary" disabled={!name.trim()}>Create</button>
          <button type="button" className="btn small ghost" onClick={() => setNaming(false)}>Cancel</button>
        </form>
      ) : (
        <label className="row mono muted" style={{ fontSize: "0.8rem" }}>
          Person
          <select aria-label="Person profile" value={meta.profile || ""} disabled={running}
            onChange={(e) => (e.target.value === "__new" ? setNaming(true) : link(e.target.value || null))} style={{ width: "auto", minWidth: 190 }}>
            <option value="">No profile</option>
            {rows.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            <option value="__new">New profile from this person…</option>
          </select>
        </label>
      )}
    </>
  );
}
