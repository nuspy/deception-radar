// La pagina di uno strumento del kit: modulo di ingresso, casi già fatti, risultato con le correzioni
// a mano (ordine delle strisce, nomi delle identità, misura dell'ombra) e le uscite.
import { useCallback, useEffect, useState } from "react";
import { api, url, type SessionRow } from "../api";
import { go } from "../router";
import { TOOLS } from "../tools";
import { fmtDate, fmtSize, useToast } from "../components/common";
import { ResultView, type OsintResult } from "../../osint/Result";
import type { CaseRow } from "./Dashboard";

interface Job { id: string; state: string; progress: number; message: string; error: string | null }
interface CaseData { id: string; name: string; status: string; error?: string | null; job: Job | null;
  options: Record<string, any>; result: OsintResult | null; exports: { name: string; size: number }[] }

const ACCEPT: Record<string, string> = {
  shred: "image/*", damaged: "image/*,video/*", where: "video/*,audio/*,image/*", meta: "image/*,video/*,audio/*", reverse: "image/*,video/*",
  forensics: "image/*,video/*", ocr: "image/*,video/*", faces: "image/*,video/*",
  pen: "video/*", fingers: "video/*", keysound: "video/*,audio/*", body: "video/*",
  micro: "video/*", vstress: "video/*,audio/*", gait: "video/*", screen: "image/*,video/*",
  docscan: "image/*,video/*", geoimg: "image/*,video/*",
};
const HINT: Record<string, string> = {
  shred: "Scans or photos of the pieces, laid out on a plain background that contrasts with the paper, not touching each other.",
  damaged: "One or more photos, or a short video, of the same writing. Several shots are combined.",
  where: "A video or audio recording; add a picture or a video to measure a shadow.",
  meta: "Original files say much more than copies from a chat or a social network.",
  reverse: "One picture or video; two pictures are also compared with each other.",
  forensics: "The best copy you have: every recompression hides traces and adds false ones.",
  ocr: "A video (every frame is read) or photos.",
  faces: "The videos or photos to search. Reference photos go in their own box.",
  pen: "A video of the hand writing, seen from above or the side, well lit.",
  fingers: "A video of the hand over the phone keyboard, from the side: the finger must go down on the keys.",
  keysound: "An audio or a video recording with the keyboard sounds close by.",
  body: "A video of the person with the upper body in frame.",
  micro: "A video of the face, well lit and close enough to see the eyes and mouth.",
  vstress: "An audio or video recording with the person's voice clearly.",
  gait: "A video of the person walking, seen from the side, with the whole body in frame.",
  screen: "A screenshot or a screen recording of the desktop.",
  docscan: "A photo or scan of the document, flat and well lit.",
  geoimg: "An image or video frame with the sky visible; add the declared position (lat, lon) to check the weather.",
};
const SESSIONS_OK = ["forensics", "ocr", "faces", "reverse", "meta", "where", "pen", "fingers", "keysound", "body", "micro", "vstress", "gait"];
const DEFAULTS: Record<string, Record<string, any>> = {
  shred: { mode: "auto", flips: true },
  damaged: { stack: true, llm: false },
  where: { sounds: true, language: true, writings: true, scene: true, segments: false, investigate: false, llm: false, web: true, shadow: {}, observations: [] },
  reverse: { blur_faces: true },
  forensics: { models: false },
  ocr: { texts: true, plates: true, every: 0.5 },
  faces: { every: 0.5 },
  meta: {},
  pen: { track: "tip", reconstruct_text: true },
  fingers: { prom: 0.35 },
  keysound: { gap: 0.35 },
  body: {},
  micro: {},
  vstress: {},
  gait: {},
  screen: {},
  docscan: {},
  geoimg: {},
};

function FilePick({ label, accept, files, onChange, help }: { label: string; accept: string; files: File[];
  onChange: (f: File[]) => void; help?: string }) {
  return (
    <div className="field">
      <label>
        {label}
        <input type="file" multiple accept={accept}
          onChange={(e) => {
            onChange([...files, ...Array.from(e.target.files || [])]);
            e.target.value = "";
          }} />
      </label>
      {help && <span className="help">{help}</span>}
      {files.length > 0 && (
        <ul className="file-list">
          {files.map((f, i) => (
            <li key={i}>
              <span>{f.name} <span className="muted mono">{fmtSize(f.size)}</span></span>
              <button type="button" className="btn small ghost" onClick={() => onChange(files.filter((_, k) => k !== i))}
                aria-label={`Remove ${f.name}`}>Remove</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Check({ label, value, onChange }: { label: string; value: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="check">
      <input type="checkbox" checked={value} onChange={(e) => onChange(e.target.checked)} />
      <span>{label}</span>
    </label>
  );
}

function Text({ label, value, onChange, type = "text", placeholder }: { label: string; value: any;
  onChange: (v: string) => void; type?: string; placeholder?: string }) {
  return (
    <div className="field">
      <label>
        {label}
        <input type={type} value={value ?? ""} placeholder={placeholder} inputMode={type === "text" && placeholder ? "decimal" : undefined}
          onChange={(e) => onChange(e.target.value)} />
      </label>
    </div>
  );
}

function Options({ tool, o, set }: { tool: string; o: Record<string, any>; set: (v: Record<string, any>) => void }) {
  const put = (k: string) => (v: any) => set({ ...o, [k]: v });
  const shadow = (k: string) => (v: any) => set({ ...o, shadow: { ...(o.shadow || {}), [k]: v } });
  if (tool === "shred")
    return (
      <>
        <div className="field">
          <label>
            Cut type
            <select value={o.mode} onChange={(e) => put("mode")(e.target.value)}>
              <option value="auto">Recognise it</option>
              <option value="strips">Strips</option>
              <option value="crosscut">Cross-cut (confetti)</option>
            </select>
          </label>
        </div>
        <Check label="Some strips may be upside down" value={o.flips} onChange={put("flips")} />
      </>
    );
  if (tool === "damaged")
    return (
      <>
        <Check label="Combine several photos or frames of the same text" value={o.stack} onChange={put("stack")} />
        <Check label="Ask a model for the missing parts (marked as guesses)" value={o.llm} onChange={put("llm")} />
        {o.llm && <Text label="What you know about this writing" value={o.known} onChange={put("known")} />}
      </>
    );
  if (tool === "pen")
    return (
      <>
        <div className="field">
          <label>
            What to follow
            <select value={o.track || "tip"} onChange={(e) => put("track")(e.target.value)}>
              <option value="tip">The pen tip (the fingertip)</option>
              <option value="grip">The top of the pen (the grip)</option>
            </select>
          </label>
        </div>
        <Check label="Rebuild the trajectory as an image and a 3D scene" value={o.reconstruct_text} onChange={put("reconstruct_text")} />
      </>
    );
  if (tool === "fingers")
    return (
      <Text label="Sensitivity of the taps (0..1: higher finds fewer, sure taps)" value={o.prom} onChange={put("prom")} placeholder="0.35" />
    );
  if (tool === "keysound")
    return (
      <Text label="Pause between word groups (seconds)" value={o.gap} onChange={put("gap")} placeholder="0.35" />
    );
  if (tool === "geoimg")
    return (
      <>
        <div className="field">
          <label>
            Declared position (optional)
            <div style={{ display: "flex", gap: 8 }}>
              <input type="number" placeholder="lat" value={o.lat ?? ""} onChange={(e) => put("lat")(e.target.value ? Number(e.target.value) : undefined)} style={{ width: 100 }} />
              <input type="number" placeholder="lon" value={o.lon ?? ""} onChange={(e) => put("lon")(e.target.value ? Number(e.target.value) : undefined)} style={{ width: 100 }} />
            </div>
          </label>
          <span className="help">The coordinates where the image is said to have been taken, to compare with the weather archive.</span>
        </div>
      </>
    );
  if (tool === "reverse")
    return <Check label="Blur faces in the frames to search (the search is for the scene's origin)" value={o.blur_faces} onChange={put("blur_faces")} />;
  if (tool === "forensics")
    return <Check label="Use the neural detectors (about 1 GB downloaded from Hugging Face the first time)" value={o.models} onChange={put("models")} />;
  if (tool === "ocr" || tool === "faces")
    return (
      <>
        {tool === "ocr" && <Check label="Signs and writings" value={o.texts} onChange={put("texts")} />}
        {tool === "ocr" && <Check label="Number plates" value={o.plates} onChange={put("plates")} />}
        <div className="field">
          <label>
            Look at one frame every
            <select value={o.every} onChange={(e) => put("every")(Number(e.target.value))}>
              <option value={0.2}>0.2 seconds (thorough)</option>
              <option value={0.5}>0.5 seconds</option>
              <option value={1}>1 second</option>
              <option value={3}>3 seconds (long videos)</option>
            </select>
          </label>
        </div>
      </>
    );
  if (tool === "where")
    return (
      <>
        <Text label="Date and time of the first second (UTC)" type="datetime-local" value={o.when} onChange={put("when")} />
        <Check label="The time is unknown (only the date is right): find the time from the shadow" value={!!o.time_unknown} onChange={put("time_unknown")} />
        <Text label="Search area: latitude" value={o.lat} onChange={put("lat")} placeholder="47.50" />
        <Text label="Search area: longitude" value={o.lon} onChange={put("lon")} placeholder="19.05" />
        <Text label="Search area: radius km" value={o.radius_km} onChange={put("radius_km")} placeholder="300" />
        <div className="field">
          <label>
            Weather seen in the scene
            <select value={o.weather || ""} onChange={(e) => put("weather")(e.target.value)}>
              <option value="">Not used</option>
              <option value="sunny">Sunny</option>
              <option value="overcast">Overcast</option>
              <option value="rain">Raining</option>
              <option value="snow">Snowing</option>
            </select>
          </label>
        </div>
        <Check label="Compare with the recorded weather (sends coordinates and date to open-meteo.com)" value={!!o.weather_lookup} onChange={put("weather_lookup")} />
        <Check label="Recognise sounds (350 MB downloaded from Hugging Face the first time)" value={o.sounds} onChange={put("sounds")} />
        <Check label="There is an aircraft passing: measure the Doppler fly-by" value={!!o.aircraft} onChange={put("aircraft")} />
        <Check label="Detect the spoken language" value={o.language} onChange={put("language")} />
        <Check label="Find position and start time from two or more aircraft (no search area needed: the whole world is searched)" value={!!o.solve} onChange={put("solve")} />
        {o.solve && (
          <>
            <Text label="Day of the recording (UTC)" type="date" value={o.flight_day} onChange={put("flight_day")} />
            <Text label="Or up to this day (7 days at most)" type="date" value={o.flight_day_to} onChange={put("flight_day_to")} />
            <Text label="Between hour (UTC, optional)" value={o.hour_from} onChange={put("hour_from")} placeholder="8" />
            <Text label="And hour (UTC, optional)" value={o.hour_to} onChange={put("hour_to")} placeholder="18" />
            <p className="muted wide">Without a CSV of tracks, the flights of each day are read from the public adsb.lol archive: about 3 GB downloaded per day. Three or more aircraft give far fewer false places than two.</p>
          </>
        )}
        <div className="field wide">
          <label>
            What you already know (one clue per line)
            <textarea value={(o.observations || []).map((x: { text: string }) => x.text).join("\n")}
              placeholder={"Cars drive on the left\nThe church bell rings every quarter\nI think it is near a river"}
              onChange={(e) => put("observations")(e.target.value.split("\n").map((text) => ({ text })))} />
          </label>
        </div>
        <Check label="Investigate by itself: brighten, find the reference objects, search the map, compare (needs a model on the route “Location hypotheses”; it gets text, not pictures)" value={!!o.investigate} onChange={put("investigate")} />
        <Check label="Match the skyline with the terrain (mountains or hills; needs the search area)" value={!!o.skyline} onChange={put("skyline")} />
        <Check label="Cut out every object to search it by picture (SAM2, about 900 MB the first time)" value={!!o.segments} onChange={put("segments")} />
        <Check label="Segment the picture and list what is in it (about 1.6 GB downloaded the first time)" value={o.scene} onChange={put("scene")} />
        <Text label="Area you already suspect (city, district)" value={o.area_name} onChange={put("area_name")} />
        <Check label="Read signs and writings in a few frames" value={o.writings} onChange={put("writings")} />
        <Check label="Ask a model for hypotheses (route “Location hypotheses” in Settings)" value={o.llm} onChange={put("llm")} />
        {o.llm && <Check label="Let it search the web to check them" value={o.web} onChange={put("web")} />}
        <Text label="Shadow: height of the object" value={o.shadow?.height} onChange={shadow("height")} placeholder="1.0" />
        <Text label="Shadow: length of the shadow (same unit)" value={o.shadow?.length} onChange={shadow("length")} placeholder="1.7" />
        <Text label="Shadow points towards (compass degrees, if known)" value={o.shadow?.shadow_bearing} onChange={shadow("shadow_bearing")} placeholder="45" />
      </>
    );
  return null;
}

function NewCase({ tool, onError }: { tool: string; onError: (m: string) => void }) {
  const [files, setFiles] = useState<File[]>([]);
  const [refs, setRefs] = useState<File[]>([]);
  const [tracks, setTracks] = useState<File[]>([]);
  const [name, setName] = useState("");
  const [options, setOptions] = useState<Record<string, any>>(DEFAULTS[tool]);
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    if (SESSIONS_OK.includes(tool)) api.get("/api/sessions").then((s: SessionRow[]) => setSessions(s.filter((x) => x.status === "done"))).catch(() => undefined);
  }, [tool]);

  const run = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!files.length && !picked.length) return onError("Add at least one file.");
    if (tool === "faces" && !refs.length) return onError("Add at least one reference photo.");
    try {
      const inputs: Record<string, unknown>[] = [];
      for (const [list, role] of [[refs, "reference"], [files, null], [tracks, null]] as const) {
        for (const f of list) {
          setBusy(`Uploading ${f.name}…`);
          const up = await api.upload(f, (p) => setBusy(`Uploading ${f.name} ${Math.round(p * 100)}%`));
          inputs.push({ path: up.path, name: up.name, role });
        }
      }
      for (const s of picked) inputs.push({ session: s });
      setBusy("Starting…");
      const r = await api.post("/api/osint/cases", { tool, name, inputs, options });
      go(`t/${tool}/${r.id}`);
    } catch (err: any) {
      onError(err.message);
    } finally {
      setBusy(null);
    }
  };

  return (
    <form className="card tool-form" onSubmit={run}>
      {tool === "faces" && (
        <div className="wide">
          <FilePick label="Reference photos" accept="image/*" files={refs} onChange={setRefs}
            help="One photo or more; a photo may show several people: each becomes an identity, matched across the photos." />
        </div>
      )}
      <div className="wide">
        <FilePick label={tool === "faces" ? "Videos and photos to search" : "Files"} accept={ACCEPT[tool]} files={files} onChange={setFiles} help={HINT[tool]} />
      </div>
      {SESSIONS_OK.includes(tool) && sessions.length > 0 && (
        <div className="field wide">
          <label>
            Add a video already analysed by the radar
            <select value="" onChange={(e) => e.target.value && !picked.includes(e.target.value) && setPicked([...picked, e.target.value])}>
              <option value="">Choose…</option>
              {sessions.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
          <ul className="file-list">
            {picked.map((id) => (
              <li key={id}>
                <span>{sessions.find((s) => s.id === id)?.name}</span>
                <button type="button" className="btn small ghost" onClick={() => setPicked(picked.filter((x) => x !== id))}>Remove</button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {tool === "where" && (
        <div className="wide">
          <FilePick label="Flight tracks (CSV, optional)" accept=".csv,text/csv" files={tracks} onChange={setTracks}
            help="Columns time, lat, lon, alt (metres) or alt_ft, callsign: from your own ADS-B receiver or an export of a flight tracking site." />
        </div>
      )}
      <Options tool={tool} o={options} set={setOptions} />
      <div className="wide"><Text label="Case name (optional)" value={name} onChange={setName} /></div>
      <div className="wide row">
        <button className="btn primary" disabled={!!busy}>Run analysis</button>
        {busy && <span className="muted" role="status">{busy}</span>}
      </div>
    </form>
  );
}

/** Misura di un'ombra con tre tocchi sull'immagine: piede dell'oggetto, cima, punta dell'ombra. */
function useShadowMarks(data: CaseData | null) {
  const [on, setOn] = useState(false);
  const [pts, setPts] = useState<number[][]>([]);
  const image = data?.result?.media.find((m) => m.kind === "image");
  const [size, setSize] = useState<[number, number]>([1, 1]);
  useEffect(() => {
    if (!image || !data) return;
    const i = new Image();
    i.onload = () => setSize([i.naturalWidth, i.naturalHeight]);
    i.src = url(`/api/osint/cases/${data.id}/files/${image.file}`);
  }, [image?.file, data?.id]);
  const dist = (a: number[], b: number[]) => Math.hypot((a[0] - b[0]) * size[0], (a[1] - b[1]) * size[1]);
  const measure = pts.length === 3 ? { height: Math.round(dist(pts[0], pts[1])), length: Math.round(dist(pts[0], pts[2])) } : null;
  return { on, setOn, pts, setPts, measure, image };
}

function ShredEditor({ data, onDone, onError }: { data: CaseData; onDone: () => void; onError: (m: string) => void }) {
  const res = data.result!;
  const ordered = () => [...res.layout!].sort((a, b) => a.row - b.row || a.col - b.col);
  const [layout, setLayout] = useState(ordered);
  const [locks, setLocks] = useState<number[][]>(res.locks || []);
  const [open, setOpen] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setLayout(ordered());
    setLocks(res.locks || []);
  }, [res]);
  const strips = res.mode === "strips";
  const src = (i: number) => url(`/api/osint/cases/${data.id}/files/${res.pieces![i]}`);
  const locked = (a: number, b: number) => locks.some((l) => l[0] === a && l[1] === b);
  const lock = (a: number, b: number) =>
    setLocks(locked(a, b) ? locks.filter((l) => !(l[0] === a && l[1] === b)) : [...locks.filter((l) => l[0] !== a && l[1] !== b), [a, b]]);
  const move = (k: number, d: number) => {
    const j = k + d;
    if (j < 0 || j >= layout.length) return;
    const next = layout.map((x) => ({ ...x }));
    // si scambiano i pezzi, le caselle della griglia restano dove sono
    [next[k].i, next[j].i] = [next[j].i, next[k].i];
    [next[k].flip, next[j].flip] = [next[j].flip, next[k].flip];
    setLayout(next);
  };
  /** Mette il pezzo `i` subito dopo quello in posizione `k` e blocca la coppia. */
  const putNext = (k: number, i: number, flip: boolean) => {
    const seq = layout.map((x) => ({ i: x.i, flip: x.flip })).filter((x) => x.i !== i);
    const at = seq.findIndex((x) => x.i === layout[k].i);
    seq.splice(at + 1, 0, { i, flip });
    setLayout(layout.map((slot, n) => ({ ...slot, ...seq[n] })));
    if (!locked(layout[k].i, i)) lock(layout[k].i, i);
    setOpen(null);
  };
  const send = async (solve: boolean) => {
    setBusy(true);
    try {
      await api.post(`/api/osint/cases/${data.id}/order`, { layout, locks, solve });
      onDone();
    } catch (e: any) {
      onError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const cur = open != null ? layout[open] : null;
  return (
    <section className="card" aria-label="Correct the order">
      <div className="eyebrow">Correct the order by hand</div>
      {strips && <p className="muted">Tap a strip to see its likely neighbours. Lock the pairs that read well, then let Argus arrange the rest.</p>}
      <div className="pieces">
        {layout.map((x, k) => (
          <div className="piece" key={x.i} data-piece={x.i}>
            <button className="piece-img" onClick={() => setOpen(open === k ? null : k)} aria-expanded={open === k}
              aria-label={`Likely neighbours of piece ${x.i + 1}`} disabled={!strips}>
              <img src={src(x.i)} alt={`Piece ${x.i + 1}`} className={x.flip ? "flipped" : ""} />
            </button>
            <span className="mono muted">{k + 1}</span>
            <div className="row">
              <button className="btn small" onClick={() => move(k, -1)} aria-label={`Move piece ${x.i + 1} earlier`}>←</button>
              <button className="btn small" onClick={() => setLayout(layout.map((y, i) => (i === k ? { ...y, flip: !y.flip } : y)))}
                aria-label={`Turn piece ${x.i + 1} upside down`}>↻</button>
              <button className="btn small" onClick={() => move(k, 1)} aria-label={`Move piece ${x.i + 1} later`}>→</button>
            </div>
            {strips && k < layout.length - 1 && (
              <button className="btn small" aria-pressed={locked(x.i, layout[k + 1].i)} onClick={() => lock(x.i, layout[k + 1].i)}>
                {locked(x.i, layout[k + 1].i) ? "Locked to next" : "Lock to next"}
              </button>
            )}
          </div>
        ))}
      </div>
      {cur && res.neighbours && (
        <div aria-label="Likely neighbours">
          <p className="muted">Likely right neighbours of piece {cur.i + 1}:</p>
          <div className="pieces">
            {(res.neighbours[`${cur.i}:${cur.flip ? 1 : 0}`] || []).map(([i, f]) => (
              <div className="piece" key={`${i}-${f}`}>
                <div className="pair">
                  <img src={src(cur.i)} alt="" className={cur.flip ? "flipped" : ""} />
                  <img src={src(i)} alt={`Piece ${i + 1}`} className={f ? "flipped" : ""} />
                </div>
                <button className="btn small" onClick={() => putNext(open!, i, !!f)}>Put {i + 1} next</button>
              </div>
            ))}
          </div>
        </div>
      )}
      <div className="row">
        <button className="btn primary" disabled={busy} onClick={() => send(false)}>
          {busy ? "Rebuilding the page…" : "Rebuild with this order"}
        </button>
        {strips && <button className="btn" disabled={busy} onClick={() => send(true)}>Keep the locked pairs and solve the rest</button>}
      </div>
    </section>
  );
}

function Identities({ data, onRun }: { data: CaseData; onRun: (o: Record<string, any>) => void }) {
  const ids = data.result!.identities!;
  const [names, setNames] = useState<Record<string, string>>({});
  return (
    <section className="card" aria-label="Identities">
      <div className="eyebrow">Identities from the reference photos</div>
      <div className="pieces">
        {ids.map((i) => (
          <div className="piece" key={i.id}>
            <img src={url(`/api/osint/cases/${data.id}/files/${i.image}`)} alt={i.name} />
            <input type="text" aria-label={`Name of ${i.name}`} value={names[i.id] ?? i.name} onChange={(e) => setNames({ ...names, [i.id]: e.target.value })} />
            <span className="muted">in {i.photos.join(", ")}</span>
          </div>
        ))}
      </div>
      <button className="btn" onClick={() => onRun({ names: { ...(data.options.names || {}), ...names } })}>Save names and search again</button>
    </section>
  );
}

/** Le osservazioni della persona e i suggerimenti, aggiungibili in qualsiasi momento: poi si ricerca di nuovo. */
function Clues({ data, onRun }: { data: CaseData; onRun: (o: Record<string, any>) => void }) {
  const o = data.options;
  const [list, setList] = useState<{ text: string; at?: number }[]>((o.observations || []).filter((x: any) => x.text.trim()));
  const [text, setText] = useState("");
  const [area, setArea] = useState({ lat: o.lat ?? "", lon: o.lon ?? "", radius_km: o.radius_km ?? "" });
  const [llm, setLlm] = useState(!!o.llm);
  const [web, setWeb] = useState(o.web !== false);
  const add = () => {
    if (!text.trim()) return;
    setList([...list, { text: text.trim(), at: Date.now() / 1000 }]);
    setText("");
  };
  const questions: string[] = (data.result as any)?.ai?.questions || [];
  return (
    <section className="card" aria-label="Your clues">
      <div className="eyebrow">Your clues and hints</div>
      {questions.length > 0 && (
        <p className="muted">The model asks: {questions.join(" · ")}</p>
      )}
      <ul className="file-list">
        {list.map((x, i) => (
          <li key={i}>
            <span>{x.text}</span>
            <button className="btn small ghost" onClick={() => setList(list.filter((_, k) => k !== i))} aria-label={`Remove “${x.text}”`}>Remove</button>
          </li>
        ))}
      </ul>
      <div className="row">
        <input type="text" className="grow" aria-label="New observation" value={text} placeholder="What you noticed or know"
          onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === "Enter" && (e.preventDefault(), add())} />
        <button className="btn" onClick={add}>Add observation</button>
      </div>
      <div className="tool-form">
        <Text label="Search area: latitude" value={area.lat} onChange={(v) => setArea({ ...area, lat: v })} placeholder="47.50" />
        <Text label="Search area: longitude" value={area.lon} onChange={(v) => setArea({ ...area, lon: v })} placeholder="19.05" />
        <Text label="Search area: radius km" value={area.radius_km} onChange={(v) => setArea({ ...area, radius_km: v })} placeholder="300" />
        <Check label="Ask the model for hypotheses" value={llm} onChange={setLlm} />
        {llm && <Check label="Let it search the web" value={web} onChange={setWeb} />}
      </div>
      <button className="btn primary" onClick={() => {
        const all = text.trim() ? [...list, { text: text.trim(), at: Date.now() / 1000 }] : list;
        onRun({ observations: all, ...area, llm, web });
      }}>Search again with these clues</button>
    </section>
  );
}

const KINDS = ["school", "kindergarten", "hospital", "church", "mosque", "wide_road", "street", "garages", "water",
  "open_ground", "forest", "railway", "tram", "stadium", "industrial", "bridge", "tower"];
type Feature = { kind: string; min: number; max: number; weight: number };

/** La scena tradotta in vincoli sulla cartina: un punto di partenza e quello che si vede oltre. */
function MapQuery({ data, onRun }: { data: CaseData; onRun: (o: Record<string, any>) => void }) {
  const q = (data.result?.query || data.options.query || {}) as any;
  const [anchor, setAnchor] = useState<string>(q.anchor || "school");
  const [area, setArea] = useState<string>(data.options.area_name || q.area_name || "");
  const [rows, setRows] = useState<Feature[]>(q.features?.length ? q.features : [{ kind: "wide_road", min: 100, max: 500, weight: 1 }]);
  const set = (i: number, k: keyof Feature, v: string) =>
    setRows(rows.map((r, n) => (n === i ? { ...r, [k]: k === "kind" ? v : Number(v) } : r)));
  return (
    <section className="card" aria-label="Search the map">
      <div className="eyebrow">Search the map for this scene</div>
      <p className="muted">Name what is near the camera and what you see beyond it, with rough distances. The direction is found by the search.</p>
      <div className="tool-form">
        <div className="field"><label>Near the camera
          <select value={anchor} onChange={(e) => setAnchor(e.target.value)}>{KINDS.map((k) => <option key={k}>{k}</option>)}</select>
        </label></div>
        <Text label="Area (city, district)" value={area} onChange={setArea} />
      </div>
      {rows.map((r, i) => (
        <div className="row query-row" key={i}>
          <select className="grow" aria-label={`Feature ${i + 1}`} value={r.kind} onChange={(e) => set(i, "kind", e.target.value)}>
            {KINDS.map((k) => <option key={k}>{k}</option>)}
          </select>
          <input type="number" aria-label={`Feature ${i + 1} from metres`} value={r.min} onChange={(e) => set(i, "min", e.target.value)} />
          <input type="number" aria-label={`Feature ${i + 1} to metres`} value={r.max} onChange={(e) => set(i, "max", e.target.value)} />
          <select aria-label={`Feature ${i + 1} weight`} value={r.weight} onChange={(e) => set(i, "weight", e.target.value)}>
            <option value={0.5}>may be</option><option value={1}>seen</option><option value={2}>certain</option>
          </select>
          <button className="btn small ghost" onClick={() => setRows(rows.filter((_, n) => n !== i))} aria-label={`Remove feature ${i + 1}`}>×</button>
        </div>
      ))}
      <div className="row">
        <button className="btn" onClick={() => setRows([...rows, { kind: "water", min: 300, max: 1500, weight: 0.5 }])}>Add a feature</button>
        <button className="btn primary" onClick={() => onRun({ query: { anchor, features: rows }, area_name: area })}>Search the map</button>
      </div>
    </section>
  );
}

/** Punto di scatto: si tocca un punto sulla foto e si scrive dove sta sulla mappa (lat, lon, altezza). */
function Vantage({ data, onRun }: { data: CaseData; onRun: (o: Record<string, any>) => void }) {
  const image = data.result!.media.find((m) => m.kind === "image");
  const [points, setPoints] = useState<any[]>(data.options.resection?.points || []);
  const [pending, setPending] = useState<{ u: number; v: number } | null>(null);
  const [where, setWhere] = useState("");
  const [height, setHeight] = useState("0");
  if (!image) return null;
  const add = () => {
    const [lat, lon] = where.split(/[ ,;]+/).map(Number);
    if (!pending || Number.isNaN(lat) || Number.isNaN(lon)) return;
    setPoints([...points, { ...pending, lat, lon, h: Number(height) || 0 }]);
    setPending(null);
    setWhere("");
    setHeight("0");
  };
  return (
    <section className="card" aria-label="Camera position">
      <div className="eyebrow">Where the picture was taken from</div>
      <p className="muted">Tap a point on the picture below (a roof corner, a lamp, a tower), then paste its coordinates from the map. Four or more points.</p>
      <div className="osint-frame">
        <img src={url(`/api/osint/cases/${data.id}/files/${image.file}`)} alt="Mark points on the picture"
          onClick={(e) => {
            const r = e.currentTarget.getBoundingClientRect();
            setPending({ u: (e.clientX - r.left) / r.width, v: (e.clientY - r.top) / r.height });
          }} />
        {[...points, ...(pending ? [pending] : [])].map((p, i) => (
          <span key={i} className="mark" style={{ left: `${p.u * 100}%`, top: `${p.v * 100}%` }}>{i + 1}</span>
        ))}
      </div>
      {pending && (
        <div className="row">
          <input type="text" className="grow" aria-label="Coordinates of the point on the map" placeholder="55.7712, 37.8421"
            value={where} onChange={(e) => setWhere(e.target.value)} />
          <input type="number" aria-label="Height of the point above ground, metres" value={height} onChange={(e) => setHeight(e.target.value)} />
          <button className="btn" onClick={add}>Add point</button>
        </div>
      )}
      <ul className="file-list">
        {points.map((p, i) => (
          <li key={i}>
            <span className="mono">{i + 1}: {p.lat}, {p.lon}, h {p.h} m</span>
            <button className="btn small ghost" onClick={() => setPoints(points.filter((_, n) => n !== i))} aria-label={`Remove point ${i + 1}`}>Remove</button>
          </li>
        ))}
      </ul>
      <button className="btn primary" disabled={points.length < 4} onClick={() => onRun({ resection: { points } })}>Compute the camera position</button>
    </section>
  );
}

/** La conferma finale: la persona apre la street view, salva una schermata e la aggiunge al caso. */
function StreetView({ id, onDone, onError }: { id: string; onDone: () => void; onError: (m: string) => void }) {
  const [busy, setBusy] = useState(false);
  return (
    <section className="card" aria-label="Confirm with street view">
      <div className="eyebrow">Final check with street view</div>
      <p className="muted">Open a street view link of a candidate (below), take a screenshot and add it here: it is put next to your picture and compared.</p>
      <label className="field">
        Street view screenshot
        <input type="file" accept="image/*" disabled={busy}
          onChange={async (e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (!f) return;
            setBusy(true);
            try {
              const up = await api.upload(f, () => undefined);
              await api.post(`/api/osint/cases/${id}/inputs`, { path: up.path, name: up.name, role: "streetview" });
              onDone();
            } catch (err: any) {
              onError(err.message);
            } finally {
              setBusy(false);
            }
          }} />
      </label>
    </section>
  );
}

/** Lo skyline segnato a mano, quando il programma non lo separa bene dal cielo. */
function Skyline({ data, onRun }: { data: CaseData; onRun: (o: Record<string, any>) => void }) {
  const image = data.result!.media.find((m) => m.kind === "image");
  const [pts, setPts] = useState<{ u: number; v: number }[]>(data.options.skyline_points || []);
  if (!image) return null;
  return (
    <section className="card" aria-label="Skyline">
      <details>
        <summary>Trace the skyline by hand</summary>
        <p className="muted">Tap along the line between sky and land, from left to right. Needs the search area.</p>
        <div className="osint-frame">
          <img src={url(`/api/osint/cases/${data.id}/files/${image.file}`)} alt="Trace the skyline"
            onClick={(e) => {
              const r = e.currentTarget.getBoundingClientRect();
              setPts([...pts, { u: (e.clientX - r.left) / r.width, v: (e.clientY - r.top) / r.height }]);
            }} />
          {pts.map((p, i) => <span key={i} className="mark" style={{ left: `${p.u * 100}%`, top: `${p.v * 100}%` }}>{i + 1}</span>)}
        </div>
        <div className="row">
          <button className="btn small ghost" onClick={() => setPts([])}>Clear</button>
          <button className="btn primary" disabled={pts.length < 3} onClick={() => onRun({ skyline: true, skyline_points: pts })}>
            Search with this skyline
          </button>
        </div>
      </details>
    </section>
  );
}

const CLUES: Record<string, string> = { brand: "Chain or shop", transit_line: "Bus or tram line", name: "Name of a place",
  street: "Street name", hydrant: "Fire hydrant type (pillar, underground, wall)" };

/** Gli indizi con un nome: si cercano sulla mappa e si incrociano. */
function NamedClues({ data, onRun }: { data: CaseData; onRun: (o: Record<string, any>) => void }) {
  const [list, setList] = useState<{ kind: string; value: string }[]>(data.options.clues || []);
  const [kind, setKind] = useState("brand");
  const [value, setValue] = useState("");
  const all = value.trim() ? [...list, { kind, value: value.trim() }] : list;
  return (
    <section className="card" aria-label="Named clues">
      <div className="eyebrow">What has a name: where is it, and where are they together?</div>
      <ul className="file-list">
        {list.map((c, i) => (
          <li key={i}>
            <span>{CLUES[c.kind]}: <b>{c.value}</b></span>
            <button className="btn small ghost" onClick={() => setList(list.filter((_, n) => n !== i))} aria-label={`Remove clue ${c.value}`}>Remove</button>
          </li>
        ))}
      </ul>
      <div className="row">
        <select aria-label="Kind of clue" value={kind} onChange={(e) => setKind(e.target.value)} style={{ width: "auto" }}>
          {Object.entries(CLUES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <input type="text" className="grow" aria-label="Value of the clue" value={value} onChange={(e) => setValue(e.target.value)} />
        <button className="btn" onClick={() => { if (value.trim()) { setList(all); setValue(""); } }}>Add clue</button>
      </div>
      <button className="btn primary" disabled={!all.length} onClick={() => { setList(all); setValue(""); onRun({ clues: all }); }}>Look them up</button>
    </section>
  );
}

const KEY_NAMES: Record<string, string> = { google_streetview: "Google Street View Static API key",
  mapillary: "Mapillary access token", google_vision: "Google Vision API key" };

/** Le chiavi dei servizi di immagini: restano sul PC, la pagina sa solo se ci sono. */
function ImageKeys({ onError }: { onError: (m: string) => void }) {
  const [have, setHave] = useState<Record<string, boolean>>({});
  const [val, setVal] = useState<Record<string, string>>({});
  useEffect(() => {
    api.get("/api/osint/keys").then(setHave).catch(() => undefined);
  }, []);
  const save = (name: string) =>
    api.put("/api/osint/keys", { name, value: val[name] || "" }).then((h) => { setHave(h); setVal({ ...val, [name]: "" }); })
      .catch((e) => onError(e.message));
  return (
    <details className="card" aria-label="Image service keys">
      <summary>Image service keys (optional)</summary>
      <p className="muted">Street-level pictures are compared automatically when a key is there; you can always add screenshots by hand.</p>
      {Object.entries(KEY_NAMES).map(([k, label]) => (
        <div className="row" key={k}>
          <input type="password" className="grow" aria-label={label} placeholder={have[k] ? `${label}: saved` : label}
            value={val[k] || ""} onChange={(e) => setVal({ ...val, [k]: e.target.value })} />
          <button className="btn small" onClick={() => save(k)}>{val[k] ? "Save" : have[k] ? "Remove" : "Save"}</button>
        </div>
      ))}
    </details>
  );
}

const EXPORTS = [["html", "Create html page"], ["video", "Create side-by-side video"], ["clips", "Create clips video"], ["data", "Create data package"]];

function CasePage({ tool, id }: { tool: string; id: string }) {
  const [data, setData] = useState<CaseData | null>(null);
  const [jobs, setJobs] = useState<Record<string, Job>>({});
  const toast = useToast();
  const load = useCallback(() => api.get(`/api/osint/cases/${id}`).then(setData).catch((e) => toast.show(e.message, true)), [id]);

  useEffect(() => {
    load();
  }, [load]);
  useEffect(() => {
    if (!data?.job) return;
    const t = setTimeout(load, 1000);
    return () => clearTimeout(t);
  }, [data, load]);

  const marks = useShadowMarks(data);

  const rerun = async (options: Record<string, any>) => {
    try {
      await api.post(`/api/osint/cases/${id}/run`, { options });
      load();
    } catch (e: any) {
      toast.show(e.message, true);
    }
  };

  const make = async (kind: string) => {
    try {
      const { job } = await api.post(`/api/osint/cases/${id}/exports`, { kind });
      const poll = async () => {
        const j: Job = await api.get(`/api/jobs/${job}`);
        setJobs((x) => ({ ...x, [kind]: j }));
        if (j.state === "queued" || j.state === "running") setTimeout(poll, 800);
        else if (j.state === "done") load();
        else toast.show(j.error || "export failed", true);
      };
      poll();
    } catch (e: any) {
      toast.show(e.message, true);
    }
  };

  if (!data) return <>{toast.el}<p className="muted">Loading…</p></>;
  const res = data.result;
  const video = res?.media.some((m) => m.kind === "video");
  const fileUrl = (f: string) => url(`/api/osint/cases/${id}/files/${f}`);
  return (
    <>
      {toast.el}
      <div className="console-head">
        <h1 className="grow">{data.name}</h1>
        <a className="btn small" href={`#/t/${tool}`}>New case</a>
        {!data.job && <button className="btn small" onClick={() => rerun({})}>Run again</button>}
        <button className="btn small danger" disabled={!!data.job}
          onClick={async () => {
            await api.del(`/api/osint/cases/${id}`);
            go(`t/${tool}`);
          }}>Delete</button>
      </div>
      {data.job && (
        <div className="card" role="status">
          <div className="row"><span className="grow">{data.job.message || "working…"}</span><span className="mono">{Math.round(data.job.progress * 100)}%</span></div>
          <div className="bar"><span style={{ width: `${data.job.progress * 100}%` }} /></div>
        </div>
      )}
      {!data.job && data.status === "error" && <p className="error" role="alert">{data.error}</p>}
      {res && !data.job && (
        <ResultView key={data.id + JSON.stringify([res.layout || null, res.version || 0]) + (res.identities?.map((i) => i.name).join() || "")}
          res={res} fileUrl={fileUrl}
          onPick={marks.on ? (x, y) => marks.pts.length < 3 && marks.setPts([...marks.pts, [x, y]]) : undefined}
          marks={tool === "where" && marks.image ? (
            <div className="card">
              <div className="row">
                <button className="btn small" aria-pressed={marks.on} onClick={() => { marks.setOn(!marks.on); marks.setPts([]); }}>
                  {marks.on ? "Cancel measuring" : "Measure a shadow on the picture"}
                </button>
                {marks.on && !marks.measure && (
                  <span role="status">Tap {["the foot of an upright object", "its top", "the tip of its shadow"][marks.pts.length]}.</span>
                )}
                {marks.measure && (
                  <>
                    <span className="mono">height {marks.measure.height}px · shadow {marks.measure.length}px</span>
                    <button className="btn primary small" onClick={() => {
                      marks.setOn(false);
                      rerun({ shadow: { ...(data.options.shadow || {}), ...marks.measure } });
                    }}>Use this measure</button>
                  </>
                )}
              </div>
            </div>
          ) : undefined}>
          {res.layout && <ShredEditor data={data} onDone={load} onError={(m) => toast.show(m, true)} />}
          {res.identities && <Identities data={data} onRun={rerun} />}
          {tool === "where" && <Clues data={data} onRun={rerun} />}
          {tool === "where" && res.media.some((m) => m.kind !== "audio") && <MapQuery data={data} onRun={rerun} />}
          {tool === "where" && <NamedClues data={data} onRun={rerun} />}
          {tool === "where" && <Skyline data={data} onRun={rerun} />}
          {tool === "where" && <Vantage data={data} onRun={rerun} />}
          {tool === "where" && <ImageKeys onError={(m) => toast.show(m, true)} />}
          {tool === "where" && res.media.some((m) => m.kind !== "audio") && <StreetView id={id} onDone={load} onError={(m) => toast.show(m, true)} />}
        </ResultView>
      )}
      {res && !data.job && (
        <section className="card" aria-label="Verify and export">
          <div className="eyebrow">Outputs</div>
          <div className="row">
            {EXPORTS.filter(([k]) => video || (k !== "video" && k !== "clips")).map(([k, label]) => (
              <button key={k} className="btn" disabled={jobs[k]?.state === "running"} onClick={() => make(k)}>
                {jobs[k]?.state === "running" ? `${label} ${Math.round(jobs[k].progress * 100)}%` : label}
              </button>
            ))}
          </div>
          <ul className="file-list">
            {data.exports.map((e) => (
              <li key={e.name}>
                <a href={url(`/api/osint/cases/${id}/exports/${e.name}`)} target="_blank" rel="noreferrer">{e.name}</a>
                <span className="muted mono">{fmtSize(e.size)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

export function ToolPage({ tool, id }: { tool: string; id?: string }) {
  const info = TOOLS.find((t) => t.id === tool);
  const [cases, setCases] = useState<CaseRow[]>([]);
  const toast = useToast();
  useEffect(() => {
    if (!id) api.get(`/api/osint/cases?tool=${tool}`).then(setCases).catch(() => undefined);
  }, [tool, id]);
  if (!info || !DEFAULTS[tool]) return <p>Unknown tool. <a href="#/">Back to the dashboard</a></p>;
  return (
    <>
      {toast.el}
      <span className="eyebrow">{info.name}</span>
      {id ? (
        <CasePage key={id} tool={tool} id={id} />
      ) : (
        <>
          <h1 className="h-page">{info.name}</h1>
          <p className="lede">{info.text}</p>
          <NewCase key={tool} tool={tool} onError={(m) => toast.show(m, true)} />
          {cases.length > 0 && (
            <section aria-label="Previous cases">
              <h2 className="eyebrow dash-group">Previous cases</h2>
              <div className="sess-list">
                {cases.map((c) => (
                  <a key={c.id} className="card sess" href={`#/t/${tool}/${c.id}`}>
                    <span className="sess-name">{c.name}</span>
                    <span className="pill">{c.summary || c.status}</span>
                    <span className="sess-meta"><span>{fmtDate(c.created)}</span></span>
                  </a>
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </>
  );
}
