// Chiamate al motore. Stesso indirizzo della pagina, oppure `?engine=` (estensione, telefono).
const params = new URLSearchParams(location.search);
function savedEngine(): string {
  try {
    return localStorage.getItem("radarEngine") || "";
  } catch {
    return "";
  }
}
export let ENGINE: string = (params.get("engine") || (window as any).RADAR_ENGINE || savedEngine()).replace(/\/$/, "");

/** Abbinamento fatto dalla pagina (telefono): da qui in poi le chiamate vanno a quel PC. */
export function setEngine(u: string): void {
  ENGINE = u.replace(/\/$/, "");
  try {
    localStorage.setItem("radarEngine", ENGINE);
  } catch {
    /* niente memoria locale: vale fino alla chiusura */
  }
}

export function url(path: string): string {
  return ENGINE + path;
}

export function wsUrl(path: string): string {
  const base = ENGINE || location.origin;
  return base.replace(/^http/, "ws") + path;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function handle(r: Response) {
  if (!r.ok) {
    let msg = r.statusText;
    try {
      const j = await r.json();
      msg = j.detail || j.error || msg;
    } catch {
      /* risposta non JSON */
    }
    throw new ApiError(r.status, typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  const ct = r.headers.get("content-type") || "";
  return ct.includes("json") ? r.json() : r.text();
}

export const api = {
  get: (p: string) => fetch(url(p)).then(handle),
  post: (p: string, body?: unknown) =>
    fetch(url(p), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) }).then(handle),
  put: (p: string, body?: unknown) =>
    fetch(url(p), { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) }).then(handle),
  patch: (p: string, body?: unknown) =>
    fetch(url(p), { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) }).then(handle),
  del: (p: string) => fetch(url(p), { method: "DELETE" }).then(handle),
  /** caricamento del file come corpo della richiesta, con avanzamento */
  upload(file: File, onProgress: (f: number) => void): Promise<{ path: string; name: string }> {
    return new Promise((resolve, reject) => {
      const x = new XMLHttpRequest();
      x.open("PUT", url(`/api/upload?name=${encodeURIComponent(file.name)}`));
      x.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
      x.onload = () => (x.status < 300 ? resolve(JSON.parse(x.responseText)) : reject(new ApiError(x.status, x.responseText)));
      x.onerror = () => reject(new ApiError(0, "upload failed: engine not reachable"));
      x.send(file);
    });
  },
};

export interface SessionRow {
  id: string;
  name: string;
  created: number;
  source_kind: string;
  source: string;
  status: string;
  duration: number;
  claims: number;
  flagged: number;
  running?: boolean;
  phase?: string;
  progress?: number;
}
