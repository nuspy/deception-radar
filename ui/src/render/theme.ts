// Colori e caratteri: gli stessi per GUI (variabili CSS), pagina HTML e video esportati.
export const C = {
  ink: "#07131F",
  panel: "#0B1B2B",
  panel2: "#0F2336",
  line: "#1D3A54",
  lineSoft: "#16304A",
  text: "#E4F0F9",
  muted: "#86A0B6",
  dim: "#6F8AA2",
  cyan: "#5CD6F0",
  cyanDeep: "#2A8FB0",
  red: "#FF4D6A",
  redDeep: "#B8233F",
  amber: "#FF9F43",
  green: "#3DDC97",
  white: "#F4FAFF",
  // azzurro elettrico chiaro: i tratti di chi dice il vero
  truth: "#6FE6FF",
};

export const TONE: Record<string, string> = { red: C.red, amber: C.amber, green: C.green, cyan: C.cyan };

export const FONT = {
  display: '"Archivo Variable", "Archivo", "Arial Narrow", system-ui, sans-serif',
  body: '"IBM Plex Sans", system-ui, sans-serif',
  mono: '"IBM Plex Mono", ui-monospace, Consolas, monospace',
};

export function rgba(hex: string, a: number): string {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}

export function mix(a: string, b: string, k: number): string {
  const na = parseInt(a.slice(1), 16);
  const nb = parseInt(b.slice(1), 16);
  const ch = (s: number) => Math.round(((na >> s) & 255) * (1 - k) + ((nb >> s) & 255) * k);
  return `rgb(${ch(16)},${ch(8)},${ch(0)})`;
}

export const LEVEL_COLOR: Record<string, string> = { lie: C.red, warn: C.amber, ok: C.green, na: C.dim, note: C.muted };
