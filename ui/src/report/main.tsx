// La pagina HTML delle uscite: video originale con l'analisi, trascrizione con le frasi percepite come
// inganno in rosso; un clic porta il video a pochi secondi prima e apre la spiegazione dettagliata.
// I dati arrivano dentro la pagina (window.RADAR_DATA): si apre con un doppio clic, senza server.
import "@fontsource-variable/archivo/wdth.css";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource/ibm-plex-mono/600.css";
import "../app/styles.css";
import "./report.css";
import "../osint/osint.css";
import { ResultView, type OsintResult } from "../osint/Result";
import { useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { Timeline } from "../core/timeline";
import type { Claim, TimelineJSON } from "../core/types";
import { EXT_TEXT, fmtTime } from "../core/derive";
import { Console, type ConsoleHandle } from "../app/components/Console";
import { ClaimDetail, Transcript } from "../app/components/Evidence";
import { BrandMark, Disclaimer, LabelPill } from "../app/components/common";

const OUT: Record<string, string> = EXT_TEXT;

function Report({ data, video }: { data: TimelineJSON; video: string }) {
  const tl = useMemo(() => new Timeline(data), [data]);
  const handle = useRef<ConsoleHandle | null>(null);
  const [t, setT] = useState(0);
  const [open, setOpen] = useState<Claim | null>(null);
  const [filter, setFilter] = useState("all");
  const rewind = tl.meta.rewind ?? 3;
  const subj = tl.claims.filter((c) => c.role === "subject" && c.verdict);
  const flagged = tl.flagged();
  const checked = subj.filter((c) => c.external_check);
  const rows = subj.filter((c) => {
    const l = c.verdict!.label;
    const o = c.external_check?.outcome;
    if (filter === "flagged") return l === "LIE" || l === "FABRICATED";
    if (filter === "lie-confirmed") return (l === "LIE" || l === "FABRICATED") && o === "confirmed";
    if (filter === "genuine-contradicted") return l === "GENUINE" && o === "contradicted";
    if (filter === "fab-notrace") return l === "FABRICATED" && (o === "appears invented" || o === "no public record");
    if (filter === "checked") return !!o;
    return true;
  });
  const seekTo = (c: Claim) => {
    setOpen(c);
    handle.current?.seek(Math.max(0, c.start - rewind), true);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const onTranscript = (tt: number) => {
    const c = tl.claims.find((x) => Math.abs(Math.max(0, x.start - rewind) - tt) < 0.01) ?? null;
    if (c && c.verdict) setOpen(c);
    handle.current?.seek(tt, true);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const created = tl.meta.created ? new Date(tl.meta.created * 1000).toLocaleString() : "";
  return (
    <div className="shell">
      <header className="topbar">
        <span className="brand"><BrandMark /><span><span className="brand-name">Deception Radar</span><br />
          <span className="brand-sub">{(tl.meta.engine?.name ?? "Argus").toUpperCase()} {tl.meta.engine?.version} · REPORT</span></span></span>
      </header>
      <main>
        <h1 className="h-page">{tl.meta.name}</h1>
        <p className="lede">{created} · {fmtTime(tl.meta.duration)} · {subj.length} claims analysed · {flagged.length} flagged
          {checked.length ? ` · other reports for ${checked.length} (reference only)` : ""}</p>
        <div className="report-warning" role="note">{tl.meta.disclaimer}</div>
        <Console tl={tl} sid={tl.meta.id} running={false} thumb={null} live={false} handleRef={handle} onTime={setT} src={video} />
        {open && open.verdict && (
          <section className="card" style={{ marginTop: 16 }} aria-label="Selected claim">
            <div className="row" style={{ marginBottom: 8 }}>
              <span className="mono muted">{fmtTime(open.start)}</span>
              <LabelPill label={open.verdict.label} p={open.verdict.p} />
              <span className="grow" />
              <button className="btn small ghost" onClick={() => setOpen(null)}>Close</button>
            </div>
            <p className="claim-text" style={{ marginTop: 0 }}>“{open.text}”</p>
            <ClaimDetail c={open} rewind={rewind} readOnly onSeek={(x) => handle.current?.seek(x, true)} />
          </section>
        )}
        <section style={{ marginTop: 24 }} aria-label="Transcript">
          <h2 className="eyebrow" style={{ marginBottom: 6 }}>Transcript · deceptive sentences in red, click to replay</h2>
          <div className="card"><Transcript tl={tl} t={t} onSeek={onTranscript} /></div>
        </section>
        <section style={{ marginTop: 24 }} aria-label="Summary">
          <div className="row" style={{ marginBottom: 10 }}>
            <h2 className="eyebrow grow">Radar index and other reports (reference only), claim by claim</h2>
            <select aria-label="Filter" value={filter} onChange={(e) => setFilter(e.target.value)} style={{ maxWidth: 300 }}>
              <option value="all">All claims</option>
              <option value="flagged">Flagged by the radar</option>
              <option value="checked">With other reports</option>
              <option value="lie-confirmed">Flagged, other reports agree</option>
              <option value="genuine-contradicted">Genuine, other reports disagree</option>
              <option value="fab-notrace">Fabricated, nothing found elsewhere</option>
            </select>
          </div>
          <div className="report-table" role="table" aria-label="Claims">
            <div className="rt-row rt-head" role="row">
              <span role="columnheader">Time</span><span role="columnheader">Claim</span>
              <span role="columnheader">Radar</span><span role="columnheader">Other reports</span>
            </div>
            {rows.map((c) => (
              <button key={c.id} className="rt-row" role="row" onClick={() => seekTo(c)}>
                <span className="mono muted" role="cell">{fmtTime(c.start)}</span>
                <span role="cell">{c.text}</span>
                <span role="cell"><LabelPill label={c.verdict!.label} p={c.verdict!.p} /></span>
                <span role="cell" className="mono">{c.external_check ? OUT[c.external_check.outcome] ?? c.external_check.outcome : "—"}</span>
              </button>
            ))}
          </div>
        </section>
      </main>
      <Disclaimer text={tl.meta.disclaimer} />
    </div>
  );
}

function OsintReport({ data }: { data: { result: OsintResult; name: string; tool: string } }) {
  return (
    <div className="shell">
      <header className="topbar">
        <BrandMark />
        <span>
          <span className="brand-name">{data.name}</span>
          <br />
          <span className="brand-sub">DECEPTION RADAR · {data.tool.toUpperCase()}</span>
        </span>
      </header>
      <main>
        <ResultView res={data.result} fileUrl={(f) => f} />
      </main>
      <Disclaimer text={data.result.disclaimer} />
    </div>
  );
}

const osint = (window as any).RADAR_OSINT;
const root = createRoot(document.getElementById("root")!);
if (osint) root.render(<OsintReport data={osint} />);
else {
  const data = (window as any).RADAR_DATA as TimelineJSON;
  const video = ((window as any).RADAR_VIDEO as string) || "original.mp4";
  root.render(<Report data={data} video={video} />);
}
