// L'indice delle evidenze: le affermazioni con esito, filtrabili, da rivedere e annotare.
import { useMemo, useRef, useState } from "react";
import type { Claim, HumanKey } from "../../core/types";
import type { Timeline } from "../../core/timeline";
import { EXT_TEXT, fmtTime } from "../../core/derive";
import { api } from "../api";
import { LabelPill } from "./common";

const ROWS = [
  ["", "All signals"], ["voice", "Voice"], ["rhythm", "Speech rhythm"], ["gaze", "Gaze"], ["blink", "Blink"],
  ["micro", "Micro-expression"], ["face", "Expression"], ["head", "Head"], ["hands", "Hands"], ["pulse", "Pulse"],
  ["language", "Language"], ["consistency", "Consistency"],
];

const OUTCOME_LABEL = EXT_TEXT;

const HUMAN: [HumanKey, string, string][] = [
  ["truthful", "Truthful", "says what they believe is true"],
  ["lie", "Knowing lie", "knows it is false and says it anyway"],
  ["invented", "Made up on the spot", "builds details they do not know"],
  ["unconvinced", "Unconvinced or in doubt", "says it without really believing it"],
  ["uninformed", "Not informed", "reads or repeats something they do not know about"],
];

/** La percezione di chi rivede: cinque cursori 0-100, ognuno attivo solo se lo si tocca. */
export function HumanRating({ c, sid, readOnly }: { c: Claim; sid?: string; readOnly?: boolean }) {
  const [vals, setVals] = useState<Partial<Record<HumanKey, number | null>>>(() => ({ ...(c.human ?? {}) }));
  const saved = useRef(JSON.stringify(Object.fromEntries(HUMAN.map(([k]) => [k, c.human?.[k] ?? null]))));
  const save = (next: Partial<Record<HumanKey, number | null>>) => {
    if (!sid) return;
    const body = Object.fromEntries(HUMAN.map(([k]) => [k, next[k] ?? null]));
    const key = JSON.stringify(body);
    // si salva solo se qualcosa è cambiato (lasciare il cursore non deve rimandare gli stessi valori)
    if (key === saved.current) return;
    saved.current = key;
    api.patch(`/api/sessions/${sid}/claims/${c.id}`, { human: body }).catch(() => undefined);
  };
  const any = HUMAN.some(([k]) => vals[k] != null);
  if (readOnly && !any) return null;
  return (
    <fieldset className="human">
      <legend>{readOnly ? "Reviewer's perception" : "Your perception (0–100)"}</legend>
      {HUMAN.map(([k, label, help]) => {
        const v = vals[k];
        const on = v != null;
        return (
          <div className="human-row" key={k}>
            {!readOnly && (
              <input type="checkbox" aria-label={`Rate “${label}”`} checked={on}
                onChange={(e) => { const n = { ...vals, [k]: e.target.checked ? 50 : null }; setVals(n); save(n); }} />
            )}
            <div className="human-label"><span>{label}</span><small>{help}</small></div>
            {readOnly ? (
              <span className="human-bar"><span style={{ width: `${v ?? 0}%` }} /></span>
            ) : (
              <input type="range" min={0} max={100} step={1} value={v ?? 50} disabled={!on} aria-label={`${label}, 0 to 100`}
                onChange={(e) => setVals({ ...vals, [k]: +e.target.value })}
                onPointerUp={() => save(vals)} onKeyUp={() => save(vals)} onBlur={() => save(vals)} />
            )}
            <span className="human-val mono">{on ? v : "—"}</span>
          </div>
        );
      })}
    </fieldset>
  );
}

export function ClaimDetail({ c, sid, onSeek, rewind, readOnly, contexts }: { c: Claim; sid?: string; onSeek?: (t: number) => void;
  rewind: number; readOnly?: boolean; contexts?: Record<string, string> }) {
  const [note, setNote] = useState(c.note ?? "");
  const [judgement, setJudgement] = useState(c.judgement ?? null);
  const contribs = (c.contribs ?? []).filter((x) => x.e > 0).sort((a, b) => (b.w ?? 0) - (a.w ?? 0));
  const maxW = Math.max(0.01, ...contribs.map((x) => x.w ?? 0));
  const save = (fields: Record<string, unknown>) => sid && api.patch(`/api/sessions/${sid}/claims/${c.id}`, fields).catch(() => undefined);
  const ext = c.external_check;
  return (
    <div className="ev-body">
      {onSeek && (
        <div className="row">
          <button className="btn small" onClick={() => onSeek(Math.max(0, c.start - rewind))}>
            Replay from {rewind}s before
          </button>
          <span className="muted mono">{fmtTime(c.start)}–{fmtTime(c.end)} · profile control {c.verdict?.profile.control.toFixed(2)} / improvised {c.verdict?.profile.improv.toFixed(2)}</span>
        </div>
      )}
      {c.explanation_detail && <p style={{ margin: 0, whiteSpace: "pre-line" }}>{c.explanation_detail}</p>}
      {c.explanation_llm && <p style={{ margin: 0 }}>{c.explanation_llm}</p>}
      <p style={{ margin: 0 }} className={c.explanation_llm ? "muted" : undefined}>{c.explanation}</p>
      {c.context?.id && (
        <div className="ctx-line">
          <span className="mono">Context: {c.context.label} · sensitivity ×{c.context.gain.toFixed(1)}</span>
          {c.context.gain > 1 && <span className="muted"> · read or rehearsed delivery flattens the scale at the centre, hiding both deceptive and sincere cues: deviations from this person's usual level are widened both ways</span>}
          {!readOnly && sid && contexts && (
            <label className="ctx-pick">
              <span>Speaking context</span>
              <select aria-label="Speaking context" value={c.context_set ?? ""} onChange={(e) => save({ context_set: e.target.value || null })}>
                <option value="">Automatic ({c.context.label})</option>
                {Object.entries(contexts).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </label>
          )}
        </div>
      )}
      {contribs.length > 0 && (
        <table className="contribs">
          <thead>
            <tr><th>Signal</th><th>Measured</th><th>Baseline</th><th>Weight</th></tr>
          </thead>
          <tbody>
            {contribs.map((x) => (
              <tr key={x.id}>
                <td>{x.text}<div className="muted mono" style={{ fontSize: "0.72rem" }}>{x.row} · {x.profile}{x.zones.length ? " · " + x.zones.join(", ") : ""}</div></td>
                <td className="num">{fmtNum(x.value)}</td>
                <td className="num">{fmtNum(x.base)}{x.n_base ? <span className="muted"> (n={x.n_base})</span> : null}</td>
                <td className="num"><span className="wbar" style={{ width: `${Math.round(((x.w ?? 0) / maxW) * 56)}px` }} /> {(x.w ?? 0).toFixed(2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {(c.llm?.llm_language_why || c.llm?.contradiction_why) && (
        <div className="muted" style={{ fontSize: "0.9rem" }}>
          {c.llm?.llm_language_why && <div>Language model: {String(c.llm.llm_language_why)}</div>}
          {c.llm?.contradiction_why && <div>Consistency: {String(c.llm.contradiction_why)}</div>}
        </div>
      )}
      {(c.llm as any)?.plausibility != null && (
        <div className="ext-box">
          <h4>Content plausibility · {(c.llm as any).plausibility}/100 · not in index</h4>
          <div>{String((c.llm as any).implausibility_why || "").replace(/^content plausibility \d+\/100:\s*/, "")}</div>
          {((c.llm as any).plausibility_parts || []).length > 1 && (
            <ul className="plaus-parts">
              {((c.llm as any).plausibility_parts as { text: string; plausibility: number }[]).map((p, i) => (
                <li key={i}><span className="mono">{p.plausibility}/100</span> {p.text}</li>
              ))}
            </ul>
          )}
          {((c.llm as any).plausibility_assumptions || []).length > 0 && (
            <div className="muted" style={{ fontSize: "0.85rem", marginTop: 6 }}>
              Assumptions: {((c.llm as any).plausibility_assumptions as string[]).join("; ")}</div>
          )}
          {(c.llm as any).plausibility_would_need && (
            <div className="muted" style={{ fontSize: "0.85rem" }}>Would need: {(c.llm as any).plausibility_would_need}</div>
          )}
          <div className="muted mono" style={{ fontSize: "0.72rem", marginTop: 6 }}>
            Reasoning only ({((c.llm as any).plausibility_basis || []).join(", ") || "technical, historical, contextual"}), no news, no web.</div>
        </div>
      )}
      {(c.lipread || c.lip_speaker) && (
        <div className="ext-box lip-box">
          <h4>Lip reading · not in index{c.lipread ? ` · ${c.lipread.lang} model, ~${Math.round(c.lipread.wer)}% words wrong` : ""}</h4>
          {c.lipread_only && <div className="muted" style={{ fontSize: "0.85rem" }}>No sound was heard here: the claim comes only from the lips, and its verdict only from the face.</div>}
          {c.lipread && (
            <>
              <div className="lip-line"><span className="mono muted">LIPS</span><span>{c.lipread.text}</span></div>
              {!c.lipread_only && <div className="lip-line"><span className="mono muted">HEARD</span><span>{c.lipread.heard || c.text}</span></div>}
            </>
          )}
          {c.lip_match && (
            <div className="muted mono" style={{ fontSize: "0.8rem", marginTop: 6 }}>
              {Math.round(c.lip_match.score * 100)}% alike{c.lip_match.usual != null ? ` · usual in this video ${Math.round(c.lip_match.usual * 100)}%` : ""}
              {c.lipread ? ` · face read ${Math.round(c.lipread.coverage * 100)}% of the claim` : ""}</div>
          )}
          {c.lip_match?.mismatch && (
            <div className="tag-mismatch" style={{ padding: "6px 8px", borderRadius: 6, marginTop: 6 }}>
              Lips and voice disagree far more than usual here: dubbing, editing, or another person speaking?</div>
          )}
          {c.lip_speaker && (
            <div className="muted" style={{ fontSize: "0.85rem", marginTop: 6 }}>
              Speaker by lip reading: person {c.lip_speaker.person} ({Object.entries(c.lip_speaker.scores)
                .map(([p, v]) => `person ${p} ${Math.round(v * 100)}%`).join(", ")})</div>
          )}
        </div>
      )}
      {(c.llm as any)?.second_opinion && (
        <div className="muted" style={{ fontSize: "0.9rem" }}>
          Second opinion (vision model, agreement {Math.round(((c.llm as any).second_opinion.agree ?? 0) * 100)}%):{" "}
          {(c.llm as any).second_opinion.notes}
        </div>
      )}
      {ext && (
        <div className="ext-box">
          <h4>Other reports · {OUTCOME_LABEL[ext.outcome] ?? ext.outcome}</h4>
          <div className="muted" style={{ fontSize: "0.8rem" }}>Reference only: other reports do not change the index, which comes only from voice and expressions.</div>
          {ext.reason && <div>{ext.reason}</div>}
          {(ext.sources ?? []).map((s, i) => (
            <div key={i} style={{ marginTop: 8 }}>
              <a href={s.url} target="_blank" rel="noreferrer">{s.title || s.url}</a>
              <span className="muted"> {[s.publisher, s.date].filter(Boolean).join(" · ")}</span>
              {(s as any).alignment && <span className={`pill${(s as any).alignment === "aligned" ? " fab" : " ok"}`} style={{ marginLeft: 6 }}>{(s as any).alignment}</span>}
              {s.excerpt && <blockquote>{s.excerpt}</blockquote>}
            </div>
          ))}
          <div className="muted mono" style={{ fontSize: "0.72rem", marginTop: 6 }}>
            Checked {ext.checked_at ? new Date(ext.checked_at * 1000).toLocaleString() : ""} via {routeName(ext.route)}
          </div>
        </div>
      )}
      <HumanRating c={c} sid={sid} readOnly={readOnly || !sid} />
      {!readOnly && sid && (
        <>
          <div className="judge" role="group" aria-label="Your judgement">
            {([["confirm", "I agree"], ["dismiss", "Not a concern"], ["review", "Review again"]] as const).map(([k, l]) => (
              <button key={k} className="btn small" aria-pressed={judgement === k}
                onClick={() => { const v = judgement === k ? null : k; setJudgement(v); save({ judgement: v }); }}>{l}</button>
            ))}
          </div>
          <div className="field" style={{ marginBottom: 0 }}>
            <label htmlFor={`note-${c.id}`}>Your note</label>
            <textarea id={`note-${c.id}`} value={note} onChange={(e) => setNote(e.target.value)} onBlur={() => save({ note })} />
          </div>
        </>
      )}
    </div>
  );
}

function routeName(r: unknown): string {
  const x = (r ?? {}) as Record<string, string>;
  if (x.mode === "harness") return `harness ${x.harness}`;
  if (x.mode === "direct") return `direct search (${x.search ?? "?"}) + ${x.provider ?? "LLM"}`;
  return "—";
}

function fmtNum(v: number): string {
  if (Math.abs(v) >= 100) return v.toFixed(0);
  if (Math.abs(v) >= 10) return v.toFixed(1);
  return v.toFixed(2);
}

export function Evidence({ tl, sid, onSeek }: { tl: Timeline; sid: string; onSeek: (t: number) => void }) {
  const [filter, setFilter] = useState<"flagged" | "attention" | "all">("flagged");
  const [row, setRow] = useState("");
  const [minP, setMinP] = useState(0);
  const [open, setOpen] = useState<number | null>(null);
  const items = useMemo(() => tl.claims.filter((c) => {
    if (c.role !== "subject" || !c.verdict) return false;
    const l = c.verdict.label;
    if (filter === "flagged" && l !== "LIE" && l !== "FABRICATED") return false;
    if (filter === "attention" && l === "GENUINE") return false;
    if (c.verdict.p < minP) return false;
    if (row && !(c.rows ?? []).some((r) => r.id === row && (r.level === "lie" || r.level === "warn"))) return false;
    return true;
  }), [tl, tl.version, filter, row, minP]);
  const counts = {
    flagged: tl.flagged().length,
    attention: tl.claims.filter((c) => c.verdict && c.verdict.label !== "GENUINE").length,
    all: tl.subjectClaims().length,
  };
  return (
    <div>
      <div className="row" style={{ marginBottom: 12 }}>
        <div className="judge" role="group" aria-label="Show">
          {(["flagged", "attention", "all"] as const).map((k) => (
            <button key={k} className="btn small" aria-pressed={filter === k} onClick={() => setFilter(k)}>
              {k === "flagged" ? "Lies & fabrications" : k === "attention" ? "With attention" : "All claims"} ({counts[k]})
            </button>
          ))}
        </div>
        <select aria-label="Signal" value={row} onChange={(e) => setRow(e.target.value)} style={{ maxWidth: 220 }}>
          {ROWS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <label className="row mono muted" style={{ fontSize: "0.8rem", minWidth: 200 }}>
          min {Math.round(minP * 100)}%
          <input type="range" min={0} max={0.99} step={0.01} value={minP} onChange={(e) => setMinP(+e.target.value)} style={{ width: 120 }} />
        </label>
      </div>
      {items.length === 0 && (
        <p className="muted">{tl.done ? "No claim matches these filters." : "Claims appear here as Argus locks each verdict."}</p>
      )}
      <div className="evidence">
        {items.map((c) => (
          <article key={c.id} className="ev" data-label={c.verdict?.label}>
            <button className="ev-head" aria-expanded={open === c.id} onClick={() => setOpen(open === c.id ? null : c.id)}>
              <span className="ev-time">{fmtTime(c.start)}</span>
              <span className="ev-text">{c.text}
                {c.lipread_only && <span className="pill tag-lip" style={{ marginLeft: 6 }}>lip-read</span>}
                {c.lip_match?.mismatch && <span className="pill tag-mismatch" style={{ marginLeft: 6 }}>lips ≠ voice</span>}</span>
              <LabelPill label={c.verdict?.label} p={c.verdict?.p} />
            </button>
            {open === c.id && <ClaimDetail c={c} sid={sid} onSeek={onSeek} rewind={tl.meta.rewind ?? 3} contexts={tl.meta.contexts} />}
          </article>
        ))}
      </div>
    </div>
  );
}

export function Transcript({ tl, t, onSeek }: { tl: Timeline; t: number; onSeek: (t: number) => void }) {
  const groups = useMemo(() => {
    const out: { spk: number; claims: Claim[] }[] = [];
    for (const c of tl.claims) {
      const last = out[out.length - 1];
      if (last && last.spk === c.spk) last.claims.push(c);
      else out.push({ spk: c.spk, claims: [c] });
    }
    return out;
  }, [tl, tl.version]);
  if (!groups.length) return <p className="muted">The transcript appears as speech is recognised.</p>;
  return (
    <div className="transcript">
      {groups.map((g, i) => {
        const subj = g.claims.some((c) => c.role === "subject") || tl.speakers[String(g.spk)];
        return (
          <p key={i} style={{ margin: 0 }}>
            <span className="who">{subj ? "Subject" : `Speaker ${g.spk + 1}`}</span>
            {g.claims.map((c) => {
              const l = c.verdict?.label;
              const cls = l === "LIE" ? " lie" : l === "FABRICATED" ? " fab" : "";
              const now = t >= c.start && t <= c.end ? " now" : "";
              return (
                <span key={c.id} className={`tc${cls}${now}`} role="button" tabIndex={0}
                  onClick={() => onSeek(Math.max(0, c.start - (tl.meta.rewind ?? 3)))}
                  onKeyDown={(e) => e.key === "Enter" && onSeek(Math.max(0, c.start - (tl.meta.rewind ?? 3)))}>
                  {c.lipread_only ? <em title="read from the lips: no sound was heard">[lips] {c.text}</em> : c.text}{" "}
                </span>
              );
            })}
          </p>
        );
      })}
    </div>
  );
}

const PIPELINE = [
  ["Face detection", "MediaPipe Face Landmarker, up to 4 faces, persons kept across camera cuts"],
  ["Landmarks (478)", "478 points per face, 127 shown in the mesh"],
  ["Gaze", "iris position inside the eye + head yaw/pitch vs this person's usual direction"],
  ["Blink", "eyelid blendshapes with hysteresis: rate, suppression, rebound after the claim"],
  ["Expressions (52 blendshapes)", "lip press, brow lowerer/raiser, asymmetry, smiles without the eyes"],
  ["Micro-expressions", "activations that rise and fall in under 0.5 s"],
  ["Head pose", "rigidity, nods and shakes, incongruent with yes/no"],
  ["Hands", "MediaPipe Hand Landmarker: hand to face"],
  ["Pulse (rPPG)", "POS on forehead and cheeks colour, shown only when the signal is clean"],
  ["Voice activity (Silero)", "speech segments"],
  ["Pitch & voice quality (Praat)", "pitch, intensity, jitter, shimmer, harmonics-to-noise"],
  ["Speakers (WavLM)", "voice prints; the subject is the voice that moves the subject's lips"],
  ["Speech-to-text (Whisper)", "local Whisper large-v3 with word timings"],
  ["Language", "hedges, boosters, vague words, self-corrections, distancing; LLM if configured"],
  ["Fusion", "weighted, transparent score against the personal baseline"],
  ["LLM", "language cues, contradictions, explanations through the configured route"],
];

export function Processes({ tl }: { tl: Timeline }) {
  const procs = tl.processes;
  if (!procs.length) {
    return (
      <div className="procs">
        {PIPELINE.map(([n, d]) => (
          <div className="proc" key={n}>
            <span className="proc-dot" data-state="done" />
            <div><div className="proc-name">{n}</div><div className="proc-detail">{d}</div></div>
            <span />
          </div>
        ))}
      </div>
    );
  }
  return (
    <div className="procs">
      {procs.map((p) => (
        <div className="proc" key={p.id}>
          <span className="proc-dot" data-state={p.state} aria-label={p.state} />
          <div>
            <div className="proc-name">{p.label}</div>
            <div className="proc-detail">{p.state}{p.detail ? ` · ${p.detail}` : ""}{p.queue ? ` · queue ${p.queue}` : ""}</div>
          </div>
          <span className="proc-rate">
            {p.rate ? `${p.rate}/s` : ""}
            <br />
            {p.latency_ms != null ? `${p.latency_ms} ms` : ""}
          </span>
        </div>
      ))}
    </div>
  );
}
