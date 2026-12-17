import { useEffect, useState } from "react";

export function BrandMark() {
  return (
    <svg className="brand-mark" viewBox="0 0 64 64" aria-hidden="true">
      <circle cx="32" cy="32" r="28" fill="none" stroke="#5CD6F0" strokeWidth="3" />
      <circle cx="32" cy="32" r="17" fill="none" stroke="#5CD6F0" strokeOpacity="0.4" strokeWidth="2" />
      <path d="M32 32 L54 19" stroke="#FF4D6A" strokeWidth="4" strokeLinecap="round" />
      <circle cx="32" cy="32" r="4" fill="#5CD6F0" />
    </svg>
  );
}

/** La scritta fissa: sempre visibile in fondo; su telefono si apre al tocco. */
export function Disclaimer({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  return (
    <aside className={`disclaimer${open ? " open" : ""}`} aria-label="Disclaimer" lang="en">
      <button onClick={() => setOpen(!open)} aria-expanded={open}>
        <strong>NOT EVIDENCE</strong>
        {text}
      </button>
    </aside>
  );
}

export function Toast({ msg, err, onDone }: { msg: string; err?: boolean; onDone: () => void }) {
  useEffect(() => {
    const t = setTimeout(onDone, err ? 7000 : 3500);
    return () => clearTimeout(t);
  }, [msg, err, onDone]);
  return (
    <div className={`toast${err ? " err" : ""}`} role={err ? "alert" : "status"}>
      {msg}
    </div>
  );
}

export function useToast() {
  const [t, setT] = useState<{ msg: string; err?: boolean } | null>(null);
  const el = t ? <Toast msg={t.msg} err={t.err} onDone={() => setT(null)} /> : null;
  return { show: (msg: string, err = false) => setT({ msg, err }), el };
}

export function LabelPill({ label, p }: { label?: string | null; p?: number | null }) {
  if (!label) return <span className="pill">pending</span>;
  const cls = label === "LIE" ? "lie" : label === "FABRICATED" ? "fab" : label === "GENUINE" ? "ok" : "run";
  return (
    <span className={`pill ${cls}`}>
      {label}
      {p != null ? ` ${(p * 100).toFixed(1)}%` : ""}
    </span>
  );
}

export function fmtDate(ts?: number): string {
  if (!ts) return "";
  const d = new Date(ts * 1000);
  return d.toLocaleString(undefined, { year: "numeric", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}

export function fmtSize(n: number): string {
  if (n > 1e9) return (n / 1e9).toFixed(1) + " GB";
  if (n > 1e6) return (n / 1e6).toFixed(1) + " MB";
  return Math.round(n / 1e3) + " KB";
}
