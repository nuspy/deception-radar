// Vista compatta: pannello laterale dell'estensione, telefono, app dentro Zoom o Teams.
import { useEffect, useState } from "react";
import { Console } from "../components/Console";
import { useSession } from "../useSession";
import { api } from "../api";

export function Viewer({ sid }: { sid: string | null }) {
  const [id, setId] = useState<string | null>(sid && sid !== "latest" ? sid : null);
  useEffect(() => {
    if (id) return;
    // «latest»: la sessione dal vivo più recente
    const pick = () => api.get("/api/sessions").then((rows) => {
      const r = rows.find((x: any) => x.running) || rows[0];
      if (r) setId(r.id);
    }).catch(() => undefined);
    pick();
    const t = setInterval(pick, 3000);
    return () => clearInterval(t);
  }, [id]);
  const conn = useSession(id);
  if (!conn.tl) {
    return <main style={{ padding: 16 }}><p className="muted">Waiting for a session…</p></main>;
  }
  return (
    <main style={{ padding: 12, paddingBottom: 90 }}>
      <Console tl={conn.tl} sid={id!} running={conn.running} thumb={conn.thumb} live={conn.tl.live && conn.running} compact />
    </main>
  );
}
