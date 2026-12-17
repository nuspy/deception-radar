import { useEffect, useState } from "react";
import { api } from "../api";
import { go } from "../router";
import { useToast } from "../components/common";

const SECTIONS = [
  ["general", "Analysis"], ["routing", "Routing"], ["providers", "LLM providers"], ["harnesses", "External harnesses"],
  ["search", "Search & reading"], ["connectors", "Connectors"],
] as const;

export function Settings({ section }: { section?: string }) {
  const sec = section && SECTIONS.some(([k]) => k === section) ? section : "general";
  const toast = useToast();
  return (
    <div>
      <h1 className="h-page">Settings</h1>
      <p className="lede">Changes apply to the next analysis or request, without restarting.</p>
      <div className="settings">
        <nav className="settings-nav" aria-label="Settings sections">
          {SECTIONS.map(([k, l]) => (
            <button key={k} className="btn small" aria-current={sec === k} onClick={() => go(`settings/${k}`)}>{l}</button>
          ))}
        </nav>
        <div className="card">
          {sec === "general" && <General toast={toast.show} />}
          {sec === "routing" && <Routing toast={toast.show} />}
          {sec === "providers" && <Providers toast={toast.show} />}
          {sec === "harnesses" && <Harnesses toast={toast.show} />}
          {sec === "search" && <Search toast={toast.show} />}
          {sec === "connectors" && <Connectors toast={toast.show} />}
        </div>
      </div>
      {toast.el}
    </div>
  );
}

type T = { toast: (m: string, err?: boolean) => void };

function General({ toast }: T) {
  const [s, setS] = useState<any>(null);
  const [health, setHealth] = useState<any>(null);
  useEffect(() => {
    api.get("/api/settings").then(setS);
    api.get("/api/health").then(setHealth);
  }, []);
  if (!s) return <p className="muted">Loading…</p>;
  const set = (k: string, v: unknown) => setS({ ...s, [k]: v });
  const save = () => api.put("/api/settings", s).then((x) => { setS(x); toast("Saved"); }).catch((e) => toast(e.message, true));
  return (
    <div>
      <h2 className="eyebrow" style={{ marginBottom: 14 }}>Analysis</h2>
      <div className="field">
        <label htmlFor="wm">Speech-to-text model (Whisper on this PC)</label>
        <select id="wm" value={s.whisper_model} onChange={(e) => set("whisper_model", e.target.value)}>
          {(health?.whisper?.installed ?? [s.whisper_model]).map((m: string) => <option key={m}>{m}</option>)}
        </select>
        <span className="help">Only models already in ~/.cache/whisper are listed: nothing is downloaded.</span>
      </div>
      <div className="field">
        <label htmlFor="lang">Language</label>
        <select id="lang" value={s.language ?? ""} onChange={(e) => set("language", e.target.value || null)}>
          <option value="">Detect automatically</option>
          {["en", "it", "es", "fr", "de", "pt", "hu", "ro", "nl", "pl", "ru", "zh", "ja", "ar"].map((l) => <option key={l} value={l}>{l}</option>)}
        </select>
      </div>
      <div className="field">
        <label htmlFor="bm">Baseline</label>
        <select id="bm" value={s.baseline_mode} onChange={(e) => set("baseline_mode", e.target.value)}>
          <option value="session">The whole video, per speaking context (live: grows claim by claim)</option>
          <option value="start">Only the first seconds of the subject</option>
        </select>
      </div>
      <div className="field">
        <label htmlFor="bs">Baseline length: {Math.round(s.baseline_seconds)} s</label>
        <input id="bs" type="range" min={20} max={180} step={5} value={s.baseline_seconds} onChange={(e) => set("baseline_seconds", +e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="at">“Attention raised” from {Math.round(s.attention_threshold * 100)}%</label>
        <input id="at" type="range" min={0.3} max={0.9} step={0.01} value={s.attention_threshold} onChange={(e) => set("attention_threshold", +e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="lt">“LIE” verdict from {Math.round(s.lie_threshold * 100)}%</label>
        <input id="lt" type="range" min={0.5} max={0.99} step={0.01} value={s.lie_threshold} onChange={(e) => set("lie_threshold", +e.target.value)} />
      </div>
      <div className="field">
        <label htmlFor="rw">HTML page: replay starts {s.rewind_seconds} s before the claim</label>
        <input id="rw" type="range" min={0} max={10} step={0.5} value={s.rewind_seconds} onChange={(e) => set("rewind_seconds", +e.target.value)} />
      </div>
      <label className="check"><input type="checkbox" checked={s.hands} onChange={(e) => set("hands", e.target.checked)} /> Track hands (hand to face)</label>
      <label className="check"><input type="checkbox" checked={s.rppg} onChange={(e) => set("rppg", e.target.checked)} /> Estimate pulse from skin colour (experimental)</label>
      <div className="field" style={{ marginTop: 10 }}>
        <label htmlFor="fm">Video files</label>
        <select id="fm" value={s.file_mode} onChange={(e) => set("file_mode", e.target.value)}>
          <option value="fast">Analyse as fast as possible</option>
          <option value="paced">Analyse at playback speed</option>
        </select>
      </div>
      <h2 className="eyebrow" style={{ margin: "22px 0 14px" }}>Video links</h2>
      <div className="field">
        <label htmlFor="ck">Sites that want you signed in (Instagram, private Facebook posts)</label>
        <select id="ck" value={s.cookies_browser ?? ""} onChange={(e) => set("cookies_browser", e.target.value)}>
          <option value="">Don't use any sign-in</option>
          <option value="firefox">Use my sign-in in Firefox (works best)</option>
          <option value="edge">Use my sign-in in Edge</option>
          <option value="chrome">Use my sign-in in Chrome</option>
          <option value="brave">Use my sign-in in Brave</option>
        </select>
        <span className="help">Argus reads that browser's session only to download the video you give it, on this PC. Edge and Chrome must be closed while it reads.</span>
      </div>
      <button className="btn primary" onClick={save}>Save settings</button>
      {health && (
        <p className="muted mono" style={{ fontSize: "0.8rem", marginTop: 16 }}>
          GPU {health.gpu ?? "none"} · Whisper {health.whisper.available ? "ready" : "missing"} · face model {health.models.face ? "ready" : "missing"}
        </p>
      )}
    </div>
  );
}

function Routing({ toast }: T) {
  const [r, setR] = useState<any>(null);
  const [llm, setLlm] = useState<any>(null);
  const [levels, setLevels] = useState<{ value: string; label: string }[]>([]);
  const load = () => {
    api.get("/api/routing").then(setR);
    api.get("/llm/providers").then(setLlm).catch(() => setLlm({ providers: [], assignments: {} }));
    api.get("/llm/reasoning-levels?lang=en").then((x) => setLevels(x.levels)).catch(() => undefined);
  };
  useEffect(load, []);
  if (!r || !llm) return <p className="muted">Loading…</p>;
  const setFn = (f: string, patch: Record<string, unknown>) =>
    setR({ ...r, functions: { ...r.functions, [f]: { ...r.functions[f], ...patch } } });
  const save = async () => {
    try {
      await api.put("/api/routing", { functions: r.functions, factcheck: r.factcheck, search: r.search, reader: r.reader });
      toast("Routing saved");
      load();
    } catch (e: any) {
      toast(e.message, true);
    }
  };
  const assign = async (consumer: string, provider: string) => {
    try {
      await api.post("/llm/assign", { consumer, provider: provider || null });
      load();
    } catch (e: any) {
      toast(e.message, true);
    }
  };
  return (
    <div>
      <h2 className="eyebrow">Each function, its route</h2>
      <p className="muted">Direct: a provider from llmswitch. Through an agent: an external harness answers with its own model and tools.</p>
      {Object.entries(r.function_info as Record<string, any>).map(([f, info]) => {
        const fr = r.functions[f];
        const d = r.describe[f] || {};
        const prov = llm.providers.find((p: any) => p.id === llm.assignments[f]);
        return (
          <div className="route" key={f}>
            <div>
              <div className="route-name">{info.label}{info.live && <span className="slow" style={{ color: "var(--cyan)" }}>LIVE</span>}</div>
              <div className="route-help">{info.help}</div>
            </div>
            <select aria-label={`${info.label} route`} value={fr.mode} onChange={(e) => setFn(f, { mode: e.target.value })}>
              <option value="direct">Direct (llmswitch)</option>
              <option value="harness">Through an agent</option>
            </select>
            {fr.mode === "direct" ? (
              <div className="row">
                <select aria-label={`${info.label} provider`} value={llm.assignments[f] || ""} onChange={(e) => assign(f, e.target.value)} className="grow">
                  <option value="">Not assigned</option>
                  {llm.providers.map((p: any) => <option key={p.id} value={p.id}>{p.name}{p.model ? ` · ${p.model}` : ""}</option>)}
                </select>
                {prov && !prov.realtime && info.live && <span className="slow">SLOW</span>}
              </div>
            ) : (
              <select aria-label={`${info.label} harness`} value={fr.harness || ""} onChange={(e) => setFn(f, { harness: e.target.value })}>
                <option value="">Choose a harness</option>
                {r.harnesses.map((h: any) => <option key={h.id} value={h.id}>{h.name}</option>)}
              </select>
            )}
            {fr.mode === "direct" ? (
              <select aria-label={`${info.label} reasoning`} value={fr.level} onChange={(e) => setFn(f, { level: e.target.value })}
                disabled={prov?.reasoning_dialect === "none"}>
                {levels.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
              </select>
            ) : <span className="slow">SLOW</span>}
            {!d.configured && <span className="muted mono" style={{ fontSize: "0.75rem" }}>not configured: the radar uses fixed explanations and word counts</span>}
          </div>
        );
      })}
      <button className="btn primary" style={{ marginTop: 16 }} onClick={save}>Save routing</button>
    </div>
  );
}

function Providers({ toast }: T) {
  const [llm, setLlm] = useState<any>(null);
  const [form, setForm] = useState<any>({ type: "lmstudio", name: "", base_url: "", api_key: "", model: "" });
  const [models, setModels] = useState<Record<string, any[]>>({});
  const load = () => api.get("/llm/providers").then(setLlm).catch((e) => toast(e.message, true));
  useEffect(() => { load(); }, []);
  if (!llm) return <p className="muted">Loading…</p>;
  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.post("/llm/providers", Object.fromEntries(Object.entries(form).filter(([, v]) => v)));
      setForm({ ...form, name: "", api_key: "" });
      toast("Provider added");
      load();
    } catch (err: any) {
      toast(err.message, true);
    }
  };
  const listModels = async (id: string) => {
    try {
      const r = await api.get(`/llm/providers/${id}/models?refresh=1`);
      setModels({ ...models, [id]: r.models });
    } catch (err: any) {
      toast(err.message, true);
    }
  };
  const test = async (id: string) => {
    const r = await api.post(`/llm/providers/${id}/test`);
    toast(r.ok ? `Reachable: ${r.models} models` : `Not reachable: ${r.error}`, !r.ok);
  };
  const type = llm.types.find((t: any) => t.type === form.type);
  return (
    <div>
      <h2 className="eyebrow">LLM providers (llmswitch)</h2>
      <p className="muted">Keys are stored outside the project, in llmswitch's registry. A local model already in memory is used as it is: the radar never loads one on its own.</p>
      {llm.providers.length === 0 && <p className="muted">No provider yet.</p>}
      {llm.providers.map((p: any) => (
        <div className="prov" key={p.id}>
          <div>
            <strong>{p.name}</strong> <span className="muted mono">{p.type}{p.has_key ? " · key set" : ""}</span>
            <div className="muted mono" style={{ fontSize: "0.8rem" }}>{p.base_url} {p.model && `· ${p.model}`}</div>
            {models[p.id] && (
              <select aria-label={`${p.name} model`} value={p.model} style={{ marginTop: 8 }}
                onChange={(e) => api.put(`/llm/providers/${p.id}`, { model: e.target.value }).then(load)}>
                <option value="">Default</option>
                {models[p.id].map((m: any) => <option key={m.id} value={m.id}>{m.label || m.id}</option>)}
              </select>
            )}
          </div>
          <div className="row">
            <button className="btn small" onClick={() => listModels(p.id)}>Models</button>
            <button className="btn small" onClick={() => test(p.id)}>Test</button>
            <button className="btn small danger" onClick={() => api.del(`/llm/providers/${p.id}`).then(load)}>Remove</button>
          </div>
        </div>
      ))}
      <form onSubmit={add} style={{ marginTop: 18 }}>
        <h3 className="eyebrow" style={{ marginBottom: 10 }}>Add a provider</h3>
        <div className="field">
          <label htmlFor="pt">Type</label>
          <select id="pt" value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })}>
            {llm.types.map((t: any) => <option key={t.type} value={t.type}>{t.label}{t.realtime ? "" : " (slow, subscription CLI)"}</option>)}
          </select>
          {type?.note && <span className="help">{type.note}</span>}
        </div>
        <div className="field"><label htmlFor="pn">Name</label><input id="pn" type="text" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
        <div className="field"><label htmlFor="pu">Address</label><input id="pu" type="url" placeholder={type?.base_url || "http://127.0.0.1:1234/v1"} value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} /></div>
        {type?.auth !== "none" && type?.auth !== "cli" && (
          <div className="field"><label htmlFor="pk">API key</label><input id="pk" type="password" autoComplete="off" value={form.api_key} onChange={(e) => setForm({ ...form, api_key: e.target.value })} /></div>
        )}
        <div className="field"><label htmlFor="pm">Model</label><input id="pm" type="text" value={form.model} onChange={(e) => setForm({ ...form, model: e.target.value })} /></div>
        <button className="btn primary">Add provider</button>
      </form>
    </div>
  );
}

function Harnesses({ toast }: T) {
  const [r, setR] = useState<any>(null);
  const [keys, setKeys] = useState<Record<string, string>>({});
  const load = () => api.get("/api/routing").then(setR);
  useEffect(() => { load(); }, []);
  if (!r) return <p className="muted">Loading…</p>;
  const setH = (i: number, patch: Record<string, unknown>) => {
    const hs = r.harnesses.slice();
    hs[i] = { ...hs[i], ...patch };
    setR({ ...r, harnesses: hs });
  };
  const save = async () => {
    try {
      await api.put("/api/routing", { harnesses: r.harnesses });
      for (const [id, k] of Object.entries(keys)) if (k !== undefined) await api.put(`/api/harnesses/${id}/key`, { key: k });
      setKeys({});
      toast("Harnesses saved");
      load();
    } catch (e: any) {
      toast(e.message, true);
    }
  };
  const test = async (id: string) => {
    const x = await api.post(`/api/harnesses/${id}/test`);
    toast(x.ok ? `Reachable${x.name ? ": " + x.name : ""}${x.skills ? " · skills " + x.skills.join(", ") : ""}${x.models ? " · " + x.models.join(", ") : ""}` : `Not reachable: ${x.error}`, !x.ok);
  };
  const addNew = () => setR({ ...r, harnesses: [...r.harnesses, { id: `harness-${r.harnesses.length + 1}`, name: "New harness",
    protocol: "a2a", url: "http://127.0.0.1:", timeout: 600, poll: 10, concurrency: 1 }] });
  return (
    <div>
      <h2 className="eyebrow">External harnesses</h2>
      <p className="muted">Agents outside the app that can search, read and reason on the radar's behalf: A2A (Agent2Agent) or any OpenAI-style API. Keys are optional and stored outside the project.</p>
      {r.harnesses.map((h: any, i: number) => (
        <div key={h.id} style={{ borderBottom: "1px solid var(--line-soft)", padding: "14px 0" }}>
          <div className="row">
            <input type="text" aria-label="Name" value={h.name} onChange={(e) => setH(i, { name: e.target.value })} className="grow" style={{ maxWidth: 320 }} />
            <select aria-label="Protocol" value={h.protocol} onChange={(e) => setH(i, { protocol: e.target.value })} style={{ maxWidth: 200 }}>
              <option value="a2a">A2A</option>
              <option value="openai">OpenAI-style API</option>
            </select>
            <button className="btn small" onClick={() => test(h.id)}>Test</button>
            <button className="btn small danger" onClick={() => setR({ ...r, harnesses: r.harnesses.filter((_: any, j: number) => j !== i) })}>Remove</button>
          </div>
          <div className="row" style={{ marginTop: 8 }}>
            <input type="url" aria-label="Address" value={h.url} onChange={(e) => setH(i, { url: e.target.value })} className="grow" />
            {h.protocol === "a2a" ? (
              <input type="text" aria-label="Skill" placeholder="skill (e.g. ricerca)" value={h.skill || ""} onChange={(e) => setH(i, { skill: e.target.value })} style={{ maxWidth: 200 }} />
            ) : (
              <>
                <input type="text" aria-label="Model" placeholder="model" value={h.model || ""} onChange={(e) => setH(i, { model: e.target.value })} style={{ maxWidth: 200 }} />
                <select aria-label="API" value={h.api || "chat"} onChange={(e) => setH(i, { api: e.target.value })} style={{ maxWidth: 200 }}>
                  <option value="chat">/chat/completions</option>
                  <option value="responses">/responses</option>
                  <option value="messages">/messages</option>
                </select>
              </>
            )}
          </div>
          <div className="row" style={{ marginTop: 8 }}>
            <input type="password" autoComplete="off" aria-label="Key" placeholder={h.has_key ? "key set (type to replace, empty to keep)" : "key (optional)"}
              value={keys[h.id] ?? ""} onChange={(e) => setKeys({ ...keys, [h.id]: e.target.value })} className="grow" />
            <label className="mono muted" style={{ fontSize: "0.8rem" }}>timeout s
              <input type="number" min={30} max={3600} value={h.timeout} onChange={(e) => setH(i, { timeout: +e.target.value })} style={{ width: 110, marginLeft: 6 }} /></label>
            <label className="mono muted" style={{ fontSize: "0.8rem" }}>at once
              <input type="number" min={1} max={8} value={h.concurrency} onChange={(e) => setH(i, { concurrency: +e.target.value })} style={{ width: 80, marginLeft: 6 }} /></label>
          </div>
        </div>
      ))}
      <div className="row" style={{ marginTop: 16 }}>
        <button className="btn" onClick={addNew}>Add a harness</button>
        <button className="btn primary" onClick={save}>Save harnesses</button>
      </div>
    </div>
  );
}

function Search({ toast }: T) {
  const [r, setR] = useState<any>(null);
  const [fc, setFc] = useState<any>(null);
  const load = () => {
    api.get("/api/routing").then(setR);
    api.get("/api/firecrawl").then(setFc).catch(() => undefined);
  };
  useEffect(load, []);
  if (!r) return <p className="muted">Loading…</p>;
  const save = async () => {
    try {
      await api.put("/api/routing", { factcheck: r.factcheck, search: r.search, reader: r.reader, firecrawl: r.firecrawl });
      toast("Saved");
      load();
    } catch (e: any) {
      toast(e.message, true);
    }
  };
  const fcAct = async (a: string) => {
    toast(a === "start" ? "Starting Firecrawl (Docker)…" : "Stopping Firecrawl…");
    try {
      const x = await api.post(`/api/firecrawl/${a}`);
      toast(x.message || (x.ok ? "Done" : "Failed"), !x.ok);
    } catch (e: any) {
      toast(e.message, true);
    }
    load();
  };
  const H = (v: string, set: (x: string) => void, label: string) => (
    <select aria-label={label} value={v || ""} onChange={(e) => set(e.target.value)}>
      {r.harnesses.map((h: any) => <option key={h.id} value={h.id}>{h.name}</option>)}
    </select>
  );
  return (
    <div>
      <h2 className="eyebrow">Other reports (reference only, never in the index)</h2>
      <div className="field">
        <label htmlFor="fcm">Who searches, reads and judges</label>
        <select id="fcm" value={r.factcheck.mode} onChange={(e) => setR({ ...r, factcheck: { ...r.factcheck, mode: e.target.value } })}>
          <option value="harness">An external harness does all of it</option>
          <option value="direct">The radar: search and reading below, comparison by the “Other reports comparison” route</option>
        </select>
      </div>
      {r.factcheck.mode === "harness" && <div className="field"><label>Harness</label>{H(r.factcheck.harness, (x) => setR({ ...r, factcheck: { ...r.factcheck, harness: x } }), "Fact check harness")}</div>}
      <div className="field">
        <label htmlFor="fcs">Claims checked by default</label>
        <select id="fcs" value={r.factcheck.scope} onChange={(e) => setR({ ...r, factcheck: { ...r.factcheck, scope: e.target.value } })}>
          <option value="flagged">Flagged claims only</option>
          <option value="all">All checkable claims</option>
        </select>
      </div>
      <h2 className="eyebrow" style={{ marginTop: 20 }}>Direct route</h2>
      <div className="field">
        <label htmlFor="sm">Search with</label>
        <select id="sm" value={r.search.mode} onChange={(e) => setR({ ...r, search: { ...r.search, mode: e.target.value } })}>
          <option value="duckduckgo">DuckDuckGo (no key, nothing to start)</option>
          <option value="firecrawl">Firecrawl on this PC (SearXNG behind it)</option>
          <option value="harness">An external harness</option>
        </select>
      </div>
      {r.search.mode === "harness" && <div className="field"><label>Search harness</label>{H(r.search.harness, (x) => setR({ ...r, search: { ...r.search, harness: x } }), "Search harness")}</div>}
      <div className="field">
        <label htmlFor="rm">Read pages with</label>
        <select id="rm" value={r.reader.mode} onChange={(e) => setR({ ...r, reader: { ...r.reader, mode: e.target.value } })}>
          <option value="plain">Plain download</option>
          <option value="firecrawl">Firecrawl on this PC (for JavaScript sites)</option>
          <option value="harness">An external harness</option>
        </select>
      </div>
      {r.reader.mode === "harness" && <div className="field"><label>Reading harness</label>{H(r.reader.harness, (x) => setR({ ...r, reader: { ...r.reader, harness: x } }), "Reading harness")}</div>}
      <h2 className="eyebrow" style={{ marginTop: 20 }}>Firecrawl on this PC</h2>
      <p className="muted">Started when a check needs it and stopped after {r.firecrawl.idle_minutes} quiet minutes. If it is already running, the radar uses it and leaves it on.
        {fc && <> Now: <strong>{fc.up ? "answering" : "off"}</strong>{fc.docker === false ? " (Docker Desktop closed)" : ""}.</>}</p>
      <div className="field"><label htmlFor="fu">Address</label><input id="fu" type="url" value={r.firecrawl.url} onChange={(e) => setR({ ...r, firecrawl: { ...r.firecrawl, url: e.target.value } })} /></div>
      <div className="field"><label htmlFor="fcf">Compose file</label><input id="fcf" type="text" value={r.firecrawl.compose_file} onChange={(e) => setR({ ...r, firecrawl: { ...r.firecrawl, compose_file: e.target.value } })} /></div>
      <div className="field"><label htmlFor="fst">Start command (empty: docker compose with the file above)</label><input id="fst" type="text" value={r.firecrawl.start} onChange={(e) => setR({ ...r, firecrawl: { ...r.firecrawl, start: e.target.value } })} /></div>
      <div className="field"><label htmlFor="fsp">Stop command (empty: docker compose stop of its services)</label><input id="fsp" type="text" value={r.firecrawl.stop} onChange={(e) => setR({ ...r, firecrawl: { ...r.firecrawl, stop: e.target.value } })} /></div>
      <div className="field"><label htmlFor="fid">Stop after quiet minutes</label><input id="fid" type="number" min={1} max={120} value={r.firecrawl.idle_minutes} onChange={(e) => setR({ ...r, firecrawl: { ...r.firecrawl, idle_minutes: +e.target.value } })} /></div>
      <label className="check"><input type="checkbox" checked={r.firecrawl.start_for_harness} onChange={(e) => setR({ ...r, firecrawl: { ...r.firecrawl, start_for_harness: e.target.checked } })} /> Start Firecrawl for the harness too (when the harness reads pages with it)</label>
      <div className="row" style={{ marginTop: 14 }}>
        <button className="btn primary" onClick={save}>Save</button>
        <button className="btn" onClick={() => fcAct("start")}>Start Firecrawl now</button>
        <button className="btn" onClick={() => fcAct("stop")}>Stop Firecrawl now</button>
      </div>
    </div>
  );
}

function Connectors({ toast }: T) {
  const [c, setC] = useState<any>(null);
  const load = () => api.get("/api/connectors").then(setC).catch(() => setC({}));
  useEffect(() => { load(); }, []);
  if (!c) return <p className="muted">Loading…</p>;
  const save = () => api.put("/api/connectors", c).then((x) => { setC(x); toast("Saved"); }).catch((e) => toast(e.message, true));
  const z = c.zoom || {};
  const b = c.bots || {};
  return (
    <div>
      <h2 className="eyebrow">Browser extension</h2>
      <p>Chrome or Edge → Extensions → turn on Developer mode → <em>Load unpacked</em> → choose <code className="mono">{c.extension_path || "connectors/extension"}</code>.
        On a Meet, Teams, Zoom, Webex, Jitsi or Whereby call, press “Argus” on a participant's tile; the side panel shows the radar.</p>
      <h2 className="eyebrow" style={{ marginTop: 22 }}>Zoom (Realtime Media Streams)</h2>
      <p className="muted">Per-participant audio and video without a bot in the call. Needs a Zoom app with RTMS approved by the account admin, and a public address for Zoom's webhook (for example through Tailscale Funnel or the server).</p>
      <label className="check"><input type="checkbox" checked={!!z.enabled} onChange={(e) => setC({ ...c, zoom: { ...z, enabled: e.target.checked } })} /> Enabled</label>
      <div className="field"><label htmlFor="zid">Client ID</label><input id="zid" type="text" value={z.client_id || ""} onChange={(e) => setC({ ...c, zoom: { ...z, client_id: e.target.value } })} /></div>
      <div className="field"><label htmlFor="zsec">Client secret</label><input id="zsec" type="password" placeholder={z.has_secret ? "set" : ""} value={z.client_secret || ""} onChange={(e) => setC({ ...c, zoom: { ...z, client_secret: e.target.value } })} /></div>
      <div className="field"><label htmlFor="ztok">Webhook secret token</label><input id="ztok" type="password" placeholder={z.has_token ? "set" : ""} value={z.webhook_token || ""} onChange={(e) => setC({ ...c, zoom: { ...z, webhook_token: e.target.value } })} /></div>
      <p className="muted mono" style={{ fontSize: "0.8rem" }}>Webhook address to give Zoom: https://&lt;public address&gt;/api/connectors/zoom/webhook · SDK: {c.zoom_sdk ? "installed" : "not installed (pip install rtms)"}</p>
      <h2 className="eyebrow" style={{ marginTop: 22 }}>Meeting bots (Attendee, self-hosted)</h2>
      <p className="muted">A bot joins Google Meet, Teams or Zoom as a participant and streams each person's audio and video to Argus.</p>
      <div className="field"><label htmlFor="bu">Attendee address</label><input id="bu" type="url" placeholder="http://127.0.0.1:8000" value={b.url || ""} onChange={(e) => setC({ ...c, bots: { ...b, url: e.target.value } })} /></div>
      <div className="field"><label htmlFor="bk">Attendee API key</label><input id="bk" type="password" placeholder={b.has_key ? "set" : ""} value={b.api_key || ""} onChange={(e) => setC({ ...c, bots: { ...b, api_key: e.target.value } })} /></div>
      <div className="field"><label htmlFor="bpub">Public address of this radar (for the bot's stream)</label><input id="bpub" type="url" value={b.public_url || ""} onChange={(e) => setC({ ...c, bots: { ...b, public_url: e.target.value } })} /></div>
      <BotLauncher toast={toast} enabled={!!b.url} />
      <button className="btn primary" style={{ marginTop: 14 }} onClick={save}>Save connectors</button>
    </div>
  );
}

function BotLauncher({ toast, enabled }: T & { enabled: boolean }) {
  const [link, setLink] = useState("");
  const send = async () => {
    try {
      const r = await api.post("/api/connectors/bots/join", { meeting_url: link });
      toast("Bot sent to the meeting");
      if (r.session) go(`s/${r.session}`);
    } catch (e: any) {
      toast(e.message, true);
    }
  };
  return (
    <div className="row">
      <input type="url" aria-label="Meeting link" placeholder="Meeting link (Meet, Teams, Zoom)" value={link} onChange={(e) => setLink(e.target.value)} className="grow" />
      <button className="btn" disabled={!enabled || !link} onClick={send}>Send the bot</button>
    </div>
  );
}
