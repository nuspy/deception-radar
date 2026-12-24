// Il risultato di uno strumento del kit, con lo stesso aspetto del radar: a sinistra il materiale con
// i riquadri, a destra stato e segnali; sotto la ricostruzione 3D, le prove e il resto. La stessa vista
// è usata dalla GUI e dalla pagina HTML esportata.
import { useEffect, useRef, useState } from "react";
import type { Scene } from "../render/scene3d";
import { Scene3D } from "./Scene3D";
import "./osint.css";

export interface Box { t: number; t1: number; box: number[]; label: string; tone: string }
export interface Item { id: number; media?: string; t?: number; t1?: number; title: string; text?: string; tone: string;
  image?: string; box?: number[]; download?: boolean; person?: number }
export interface Media { id: string; name: string; kind: string; file: string }
export interface OsintResult {
  tool: string;
  status: { label: string; tone: string; summary: string; score: number | null };
  signals: { name: string; value: string; level: number; tone: string; note: string }[];
  media: Media[];
  items: Item[];
  overlays: Record<string, Box[]>;
  scenes: Scene[];
  images: { file: string; caption: string }[];
  links: { label: string; url: string }[];
  tables: { name: string; head: string[]; rows: (string | number | null)[][] }[];
  texts: { name: string; text: string }[];
  notes: string[];
  disclaimer: string;
  mode?: string;
  layout?: { i: number; flip: boolean; col: number; row: number }[];
  pieces?: string[];
  locks?: number[][];
  neighbours?: Record<string, number[][]> | null;
  query?: { anchor: string; area_name?: string; features: { kind: string; min: number; max: number; weight: number }[] } | null;
  places?: { lat: number; lon: number; bearing: number; score: number; name: string }[];
  version?: number;
  crops?: { file: string; label: string; web?: { guess: string[]; entities: string[]; pages: string[] } | null }[];
  identities?: { id: number; name: string; image: string; photos: string[] }[];
}

const mmss = (t: number) => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, "0")}`;
const COLORS: Record<string, string> = { ok: "#5CD6F0", warn: "#FF9F43", alert: "#FF4D6A", info: "#86A0B6" };

function Viewer({ res, media, item, fileUrl, onPick }: { res: OsintResult; media: Media; item: Item | null;
  fileUrl: (f: string) => string; onPick?: (x: number, y: number) => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [t, setT] = useState(0);

  useEffect(() => {
    const v = video.current;
    if (v && item && item.media === media.id && item.t != null) {
      v.currentTime = item.t;
      setT(item.t);
    }
  }, [item, media]);

  useEffect(() => {
    let id = 0;
    const tick = () => {
      if (video.current) setT(video.current.currentTime);
      id = requestAnimationFrame(tick);
    };
    if (media.kind === "video") id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [media]);

  const all = res.overlays[media.id] || [];
  let boxes = media.kind === "video" ? all.filter((b) => t >= b.t - 0.02 && t < b.t1) : all;
  if (item?.box && item.media === media.id && media.kind === "image") {
    boxes = [...boxes.filter((b) => String(b.box) !== String(item.box)),
      { t: 0, t1: 0, box: item.box, label: item.title, tone: item.tone }];
  }
  if (media.kind === "audio")
    return <audio key={media.id} className="osint-audio" src={`${fileUrl(media.file)}#t=${item?.media === media.id ? item.t ?? 0 : 0}`} controls aria-label={media.name} />;
  return (
    <div className="osint-stage">
      <div className="osint-frame">
        {media.kind === "video" ? (
          <video ref={video} src={`${fileUrl(media.file)}#t=0.1`} controls playsInline preload="metadata" />
        ) : (
          <img src={fileUrl(media.file)} alt={media.name}
            onClick={(e) => {
              const r = e.currentTarget.getBoundingClientRect();
              onPick?.((e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height);
            }} />
        )}
        {boxes.map((b, i) => (
          <span key={i} className="osint-box" style={{ left: `${b.box[0] * 100}%`, top: `${b.box[1] * 100}%`,
            width: `${(b.box[2] - b.box[0]) * 100}%`, height: `${(b.box[3] - b.box[1]) * 100}%`,
            borderColor: COLORS[b.tone] }}>
            <em style={{ background: COLORS[b.tone] }}>{b.label}</em>
          </span>
        ))}
      </div>
    </div>
  );
}

/** I ritagli degli oggetti: si copiano e si incollano (Ctrl+V) nel motore di ricerca per immagini. */
function Crops({ crops, fileUrl }: { crops: NonNullable<OsintResult["crops"]>; fileUrl: (f: string) => string }) {
  const [msg, setMsg] = useState("");
  const search = async (file: string, engine: string) => {
    window.open(engine, "_blank", "noopener");
    try {
      const blob = await (await fetch(fileUrl(file))).blob();
      await navigator.clipboard.write([new ClipboardItem({ "image/png": blob })]);
      setMsg("Picture copied: paste it (Ctrl+V) in the page that opened.");
    } catch {
      setMsg("The picture could not be copied here: save it and drop it on the page that opened.");
    }
  };
  return (
    <section className="card" aria-label="Search each object">
      <div className="eyebrow">Search each object by picture · {crops.length}</div>
      <p className="muted" role="status">{msg || "Each button copies the cut-out and opens the engine. Write what you learn as a clue below."}</p>
      <div className="pieces">
        {crops.map((c, i) => (
          <div className="piece" key={i}>
            <img src={fileUrl(c.file)} alt={c.label} loading="lazy" />
            <span className="muted">{c.label}</span>
            {c.web && <small>{[...c.web.guess, ...c.web.entities].slice(0, 4).join(", ")}</small>}
            <div className="row">
              <button className="btn small" onClick={() => search(c.file, "https://yandex.com/images/")}>Yandex</button>
              <button className="btn small" onClick={() => search(c.file, "https://lens.google.com/")}>Lens</button>
              <a className="btn small" href={fileUrl(c.file)} download={`object_${i + 1}.png`}>Save</a>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

export function ResultView({ res, fileUrl, children, onPick, marks }: { res: OsintResult; fileUrl: (f: string) => string;
  children?: React.ReactNode; onPick?: (x: number, y: number) => void; marks?: React.ReactNode }) {
  const [mid, setMid] = useState(res.media[0]?.id);
  const [item, setItem] = useState<Item | null>(null);
  const [sc, setSc] = useState(0);
  const media = res.media.find((m) => m.id === mid) || res.media[0];
  const scene = res.scenes[Math.min(sc, res.scenes.length - 1)];
  const top = useRef<HTMLDivElement>(null);

  const select = (it: Item) => {
    setItem({ ...it });
    if (it.media) setMid(it.media);
    if (it.media) top.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  };

  return (
    <div className="osint-result">
      <div className="console" ref={top}>
        <div className="osint-left">
          {res.media.length > 1 && (
            <div className="tabs" role="tablist" aria-label="Files">
              {res.media.map((m) => (
                <button key={m.id} role="tab" aria-selected={m.id === media?.id} onClick={() => setMid(m.id)}>{m.name}</button>
              ))}
            </div>
          )}
          {media && <Viewer res={res} media={media} item={item} fileUrl={fileUrl} onPick={onPick} />}
          {marks}
        </div>
        <section className="card osint-panel" aria-label="Result">
          <div className={`osint-status ${res.status.tone}`}>
            <span className="eyebrow">Status</span>
            <strong>{res.status.label}</strong>
            {res.status.score != null && <span className="mono">{Math.round(res.status.score * 100)}%</span>}
            <p>{res.status.summary}</p>
          </div>
          <ul className="osint-signals">
            {res.signals.map((s, i) => (
              <li key={i} className={s.tone}>
                <div className="osint-sig"><span>{s.name}</span><b>{s.value}</b></div>
                <div className="bar"><span style={{ width: `${s.level * 100}%`, background: COLORS[s.tone] }} /></div>
                {s.note && <small>{s.note}</small>}
              </li>
            ))}
          </ul>
        </section>
      </div>

      {children}

      {scene && (
        <section className="card" aria-label="3D reconstruction">
          <div className="eyebrow">3D reconstruction</div>
          {res.scenes.length > 1 && (
            <div className="tabs" role="tablist" aria-label="3D views">
              {res.scenes.map((s, i) => (
                <button key={i} role="tab" aria-selected={s === scene} onClick={() => setSc(i)}>{s.name}</button>
              ))}
            </div>
          )}
          <Scene3D scene={scene} fileUrl={fileUrl} />
        </section>
      )}

      {res.items.length > 0 && (
        <section className="card" aria-label="Findings">
          <div className="eyebrow">Findings · {res.items.length}</div>
          <ul className="osint-items">
            {res.items.map((it) => (
              <li key={it.id}>
                <button className={`osint-item ${it.tone}`} aria-pressed={item?.id === it.id} onClick={() => select(it)}>
                  {it.image && <img src={fileUrl(it.image)} alt="" loading="lazy" />}
                  <span>
                    <b>{it.title}</b>
                    {it.t != null && it.media && res.media.find((m) => m.id === it.media)?.kind === "video" &&
                      <span className="mono muted"> {mmss(it.t)}</span>}
                    {it.text && <small>{it.text}</small>}
                  </span>
                </button>
                {it.download && it.image && (
                  <a className="btn small" href={fileUrl(it.image)} download={`frame_${it.id}.jpg`} target="_blank" rel="noreferrer">
                    Save frame
                  </a>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      {res.crops && res.crops.length > 0 && <Crops crops={res.crops} fileUrl={fileUrl} />}

      {res.images.length > 0 && (
        <section className="card" aria-label="Pictures to check">
          <div className="eyebrow">Pictures to check</div>
          <div className="osint-gallery">
            {res.images.map((im, i) => (
              <figure key={i}>
                <a href={fileUrl(im.file)} target="_blank" rel="noreferrer"><img src={fileUrl(im.file)} alt={im.caption} loading="lazy" /></a>
                <figcaption>{im.caption}</figcaption>
              </figure>
            ))}
          </div>
        </section>
      )}

      {res.texts.map((x, i) => (
        <section className="card" key={i} aria-label={x.name}>
          <div className="eyebrow">{x.name}</div>
          <pre className="osint-text">{x.text || "(nothing readable)"}</pre>
        </section>
      ))}

      {res.tables.map((tb, i) => (
        <details className="card" key={i} open={tb.rows.length <= 12}>
          <summary>{tb.name}</summary>
          <div className="osint-table">
            <table>
              <thead><tr>{tb.head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
              <tbody>
                {tb.rows.map((r, k) => <tr key={k}>{r.map((c, j) => <td key={j}>{c ?? "—"}</td>)}</tr>)}
              </tbody>
            </table>
          </div>
        </details>
      ))}

      {(res.links.length > 0 || res.notes.length > 0) && (
        <section className="card" aria-label="Where to check next">
          <div className="eyebrow">Where to check next</div>
          <div className="row">
            {res.links.map((l) => <a key={l.url + l.label} className="btn small" href={l.url} target="_blank" rel="noreferrer">{l.label}</a>)}
          </div>
          {res.notes.map((n, i) => <p key={i} className="muted">{n}</p>)}
        </section>
      )}
    </div>
  );
}
