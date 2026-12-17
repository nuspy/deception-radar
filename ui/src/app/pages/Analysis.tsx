import { useEffect, useRef, useState } from "react";
import { Console, type ConsoleHandle } from "../components/Console";
import { Evidence, Processes, Transcript } from "../components/Evidence";
import { Outputs } from "../components/Outputs";
import { ProfileControl } from "../components/ProfileControl";
import { useSession } from "../useSession";
import { api } from "../api";
import { localStreams } from "../webrtc";
import { useToast } from "../components/common";
import { go } from "../router";

const TABS = [["evidence", "Evidence index"], ["transcript", "Transcript"], ["processes", "Processes"], ["outputs", "Verify & export"]] as const;

export function Analysis({ sid }: { sid: string }) {
  const conn = useSession(sid);
  const handle = useRef<ConsoleHandle | null>(null);
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("evidence");
  const [t, setT] = useState(0);
  const [persons, setPersons] = useState<Record<string, number>>({});
  const toast = useToast();
  const tl = conn.tl;

  useEffect(() => {
    const p = (tl?.status?.persons as Record<string, number>) || null;
    if (p) setPersons(p);
  }, [tl, conn.tick]);

  useEffect(() => {
    api.get(`/api/sessions/${sid}`).then((m) => m.persons && setPersons(m.persons)).catch(() => undefined);
  }, [sid, conn.running]);

  if (conn.error && !tl) return <p className="error" role="alert">{conn.error}</p>;
  if (!tl) {
    return (
      <div>
        <h1 className="h-page">Connecting to Argus…</h1>
        <p className="lede">{conn.phase === "downloading" ? "Downloading the video." : "Loading the session."}</p>
      </div>
    );
  }
  const live = tl.live && conn.running;
  const seek = (tt: number) => {
    handle.current?.seek(tt, true);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const stop = async () => {
    await api.post(`/api/sessions/${sid}/stop`);
    const s = localStreams.get(sid);
    s?.getTracks().forEach((x) => x.stop());
    localStreams.delete(sid);
    toast.show("Stopping: Argus closes the last claims and saves the session.");
  };
  const setSubject = async (v: string) => {
    try {
      const r = await api.post(`/api/sessions/${sid}/subject`, { person: v === "auto" ? null : Number(v) });
      toast.show(r.job ? "Re-analysing with the new subject…" : "Subject changed.");
    } catch (e: any) {
      toast.show(e.message, true);
    }
  };
  const progress = conn.progress && conn.progress.duration ? conn.progress.t / conn.progress.duration : null;

  return (
    <div>
      <div className="console-head">
        <h1>{tl.meta.name}</h1>
        {conn.running && !live && (
          <span className="pill run">{conn.phase}{progress != null ? ` ${Math.round(progress * 100)}%` : ""}</span>
        )}
        {conn.error && <span className="pill lie">{conn.error}</span>}
        <span className="grow" />
        {Object.keys(persons).length > 1 && (
          <label className="row mono muted" style={{ fontSize: "0.8rem" }}>
            Subject
            <select aria-label="Subject" value={tl.meta.subject == null ? "auto" : String(tl.meta.subject)}
              onChange={(e) => setSubject(e.target.value)} style={{ width: "auto", minWidth: 170 }}>
              <option value="auto">Automatic (most on screen)</option>
              {Object.entries(persons).map(([pid, secs]) => (
                <option key={pid} value={pid}>Person {Number(pid) + 1} · {Math.round(Number(secs))} s</option>
              ))}
            </select>
          </label>
        )}
        <ProfileControl sid={sid} running={conn.running} onToast={toast.show} />
        {conn.running && <button className="btn danger small" onClick={stop}>Stop</button>}
        {!conn.running && <button className="btn small ghost" onClick={() => go("sessions")}>All sessions</button>}
      </div>
      <Console tl={tl} sid={sid} running={conn.running} thumb={conn.thumb} live={live} handleRef={handle} onTime={setT} />
      <section className="below" style={{ marginTop: 16 }} aria-label="Details">
        <div className="tabs" role="tablist">
          {TABS.map(([k, l]) => (
            <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>
          ))}
        </div>
        <div role="tabpanel">
          {tab === "evidence" && <Evidence tl={tl} sid={sid} onSeek={seek} />}
          {tab === "transcript" && <Transcript tl={tl} t={t} onSeek={seek} />}
          {tab === "processes" && <Processes tl={tl} />}
          {tab === "outputs" && <Outputs sid={sid} done={!conn.running} liveJobs={conn.jobs} onToast={toast.show} />}
        </div>
      </section>
      {toast.el}
    </div>
  );
}
