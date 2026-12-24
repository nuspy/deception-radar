// Il formato del «timeline» del motore (radar/timeline.py) e degli eventi dal vivo.

export type Label = "LIE" | "FABRICATED" | "UNCERTAIN" | "GENUINE";
export type Level = "lie" | "warn" | "ok" | "na" | "note";

export interface Row {
  id: string;
  label: string;
  value: string;
  level: Level;
  e?: number;
  /** riga fuori dall'indice (parole, plausibilità): solo nota */
  info?: boolean;
}

export interface Contrib {
  id: string;
  row: string;
  feature: string;
  value: number;
  base: number;
  z: number;
  e: number;
  w?: number;
  n_base: number;
  profile: string;
  zones: string[];
  text: string;
}

export interface Verdict {
  p: number;
  S: number;
  label: Label;
  profile: { control: number; improv: number; neutral: number };
}

export interface Source {
  title?: string;
  publisher?: string;
  date?: string;
  url?: string;
  excerpt?: string;
}

export interface ExternalCheck {
  outcome: "contradicted" | "confirmed" | "mixed" | "no public record" | "appears invented" | "error" | string;
  summary?: string;
  reason?: string;
  sources?: Source[];
  checked_at?: number;
  route?: Record<string, unknown>;
  query?: string;
}

export interface Word {
  w: string;
  s: number;
  e: number;
  p?: number;
  spk?: number;
  seg?: number;
}

/** Un'altra persona inquadrata: riquadro (×10000) ed emozione visibile. Mai nell'indice. */
export interface GazeLook {
  t: number;
  person: number;
  bbox: number[];
  dir: number[];
  label: string;
  away: boolean;
  facing: string;
  at_camera: boolean;
}

export interface GazePerson {
  person: number;
  facing: string;
  at_camera: boolean;
  away_share: number;
  mostly_glances: string;
  samples: number;
}

export interface OtherFace {
  t: number;
  p: number;
  bbox: number[];
  label: string;
  score: number;
}

export interface MicroEvt {
  start: number;
  end: number;
  apex: number;
  kind: string;
  zone: string;
  amp: number;
  dur: number;
}

export type HumanKey = "truthful" | "lie" | "invented" | "unconvinced" | "uninformed";

export interface Claim {
  id: number;
  seg: number;
  spk: number;
  start: number;
  end: number;
  text: string;
  status: "pending" | "locked" | "error";
  role: "subject" | "other" | null;
  verdict: Verdict | null;
  rows?: Row[];
  zones?: string[];
  explanation?: string;
  explanation_llm?: string;
  /** spiegazione lunga scritta per le uscite (funzione «spiegazione_dettagliata») */
  explanation_detail?: string;
  progress?: [number, number][];
  latency?: number | null;
  in_baseline?: boolean;
  llm?: Record<string, unknown> & { llm_language_why?: string; contradiction_why?: string };
  micro?: MicroEvt[];
  external_check?: ExternalCheck;
  note?: string;
  judgement?: "confirm" | "dismiss" | "review" | null;
  /** la percezione di chi rivede, 0-100 per voce (null = non data) */
  human?: Partial<Record<HumanKey, number | null>> & { at?: number };
  contribs?: Contrib[];
  features?: Record<string, number>;
  details?: Record<string, unknown>;
  /** situazione in cui parla (letto, discorso, comizio, risposta…) con la sensibilità usata */
  context?: { id: string | null; label: string; gain: number };
  /** contesto scelto a mano (null = automatico) */
  context_set?: string | null;
  /** fuga a metà frase: la finestra di 3 s con l'indice più alto, se supera quello della frase intera */
  peak?: { start: number; end: number; p: number };
  /** lettura labiale (radar/lipread): testo dalle labbra del soggetto, mai nell'indice */
  lipread?: { text: string; lang: string; wer: number; coverage: number; heard?: string; spans?: [number, number][] };
  lip_match?: { score: number; usual?: number; mismatch?: boolean };
  lip_speaker?: { person: number; scores: Record<string, number>; margin: number };
  /** frase senza audio: il testo viene solo dalle labbra */
  lipread_only?: boolean;
}

/** Una persona inquadrata che parla fuori microfono, letta dalle labbra. */
export interface OffMic {
  p: number;
  start: number;
  end: number;
  text: string;
  bbox: number[];
  lang: string;
}

export interface Meta {
  id: string;
  name: string;
  duration: number;
  video: { width: number; height: number; fps: number; codec?: string } | null;
  source: { kind: string; value: string } | null;
  status: string;
  engine: { name: string; version: string };
  disclaimer: string;
  subject: number | null;
  language: string | null;
  thresholds: { attention: number; lie: number };
  rewind: number;
  tail: number;
  created?: number;
  has_video?: boolean;
  /** contesti delle frasi che si possono scegliere a mano: id → nome */
  contexts?: Record<string, string>;
}

export interface TimelineJSON {
  v: number;
  meta: Meta;
  frames: { t: number[]; pts: string; bbox: string; n: number };
  wave: string;
  wave_step: number;
  words: Word[];
  segments: { start: number; end: number; spk: number }[];
  speakers: Record<string, boolean>;
  claims: Claim[];
  micro: MicroEvt[];
  others?: OtherFace[];
  gaze?: GazeLook[];
  gaze_people?: GazePerson[];
  offmic?: OffMic[];
  blinks: { start: number; end: number; peak: number }[];
  pcurve: [number, number][];
  live: boolean;
  done: boolean;
}

export interface Process {
  id: string;
  label: string;
  state: string;
  count: number;
  rate: number;
  latency_ms: number | null;
  detail: string;
  queue: number;
}

export interface LiveRun {
  t: number;
  start: number;
  p: number;
  rows: Row[];
  zones: string[];
  label: Label;
}
