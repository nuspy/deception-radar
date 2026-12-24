// Cruscotto iniziale: tutte le funzioni, raggruppate, e gli ultimi lavori del kit.
import { useEffect, useState } from "react";
import { api } from "../api";
import { TOOLS, ToolIcon } from "../tools";
import { fmtDate } from "../components/common";
import "../../osint/osint.css";

export interface CaseRow { id: string; tool: string; name: string; created: number; status: string; summary?: string | null }

export function Dashboard() {
  const [cases, setCases] = useState<CaseRow[]>([]);
  useEffect(() => {
    api.get("/api/osint/cases").then(setCases).catch(() => undefined);
  }, []);
  const groups = [...new Set(TOOLS.map((t) => t.group))];
  return (
    <>
      <h1 className="h-page">What do you want to verify?</h1>
      <p className="lede">Every tool gives indications for a human review, with the material and a 3D view to check them.</p>
      {groups.map((g) => (
        <section key={g} aria-label={g}>
          <h2 className="eyebrow dash-group">{g}</h2>
          <div className="dash">
            {TOOLS.filter((t) => t.group === g).map((t) => (
              <a key={t.id} className="card" href={t.href}>
                <ToolIcon d={t.icon} />
                <span>
                  <h2>{t.name}</h2>
                  <p>{t.text}</p>
                </span>
              </a>
            ))}
          </div>
        </section>
      ))}
      {cases.length > 0 && (
        <section aria-label="Latest cases">
          <h2 className="eyebrow dash-group">Latest cases</h2>
          <div className="sess-list">
            {cases.slice(0, 8).map((c) => (
              <a key={c.id} className="card sess" href={`#/t/${c.tool}/${c.id}`}>
                <span className="sess-name">{c.name}</span>
                <span className="pill">{c.summary || c.status}</span>
                <span className="sess-meta">
                  <span>{TOOLS.find((t) => t.id === c.tool)?.name}</span>
                  <span>{fmtDate(c.created)}</span>
                </span>
              </a>
            ))}
          </div>
        </section>
      )}
    </>
  );
}
