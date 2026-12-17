// Segnali nelle parole senza LLM: lo stesso lessico di radar/text/language.py.
const LEX: Record<string, string[]> = {
  fillers: ["um", "uh", "uhm", "umm", "er", "erm", "ah", "hmm", "mm", "eh", "you know", "i mean", "ehm", "mmh", "cioè", "tipo", "diciamo", "insomma", "ecco", "boh"],
  hedges: ["i think", "i believe", "maybe", "perhaps", "probably", "kind of", "sort of", "i guess", "as far as i know",
    "to my knowledge", "i don't recall", "i don't remember", "not that i know", "i suppose", "basically", "more or less",
    "penso", "credo", "forse", "probabilmente", "per quanto ne so", "non ricordo", "mi sembra", "suppongo", "più o meno"],
  boosters: ["honestly", "to be honest", "frankly", "believe me", "trust me", "i swear", "to tell you the truth",
    "truthfully", "i promise", "genuinely", "sinceramente", "onestamente", "te lo giuro", "giuro", "credimi", "a dire il vero", "fidati"],
  vague: ["something", "stuff", "things", "somewhere", "somehow", "whatever", "etc", "and so on", "a lot of", "or something",
    "qualcosa", "cose", "roba", "eccetera", "in qualche modo", "da qualche parte", "una specie di"],
  corrections: ["i mean", "sorry", "rather", "no wait", "let me rephrase", "actually", "or rather", "cioè", "volevo dire", "anzi", "scusa", "o meglio"],
  first_person: ["i", "me", "my", "mine", "myself", "i'm", "i've", "i'd", "i'll", "io", "me", "mi", "mio", "mia"],
};

export function tokens(text: string): string[] {
  return (text.toLowerCase().match(/[\p{L}\p{N}']+/gu) ?? []);
}

function count(toks: string[], phrases: string[]): { n: number; hits: string[] } {
  const joined = " " + toks.join(" ") + " ";
  let n = 0;
  const hits: string[] = [];
  for (const p of phrases) {
    const c = p.includes(" ") || p.includes("'") ? joined.split(" " + p + " ").length - 1 : toks.filter((t) => t === p).length;
    if (c) {
      n += c;
      hits.push(p);
    }
  }
  return { n, hits };
}

export function textFeatures(text: string): { feat: Record<string, number>; det: Record<string, unknown> } {
  const toks = tokens(text);
  const feat: Record<string, number> = {};
  const det: Record<string, unknown> = {};
  if (toks.length < 3) return { feat, det };
  for (const k of ["fillers", "hedges", "boosters", "vague", "corrections"]) {
    const { n, hits } = count(toks, LEX[k]);
    let nn = n;
    if (k === "corrections") nn += toks.filter((t, i) => i > 0 && toks[i - 1] === t && t !== "very").length;
    feat[k] = nn / toks.length;
    det[k + "_n"] = nn;
    det[k + "_list"] = hits.map((h) => `"${h}"`).join(", ") || "none";
  }
  if (toks.length >= 8) feat.first_person = count(toks, LEX.first_person).n / toks.length;
  return { feat, det };
}
