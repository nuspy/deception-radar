// Navigazione con l'hash: funziona anche dentro l'estensione, nel telefono e nei collegamenti diretti.
import { useEffect, useState } from "react";

export function useRoute(): string[] {
  const read = () => (location.hash.replace(/^#\/?/, "") || "").split("/").filter(Boolean).map(decodeURIComponent);
  const [r, setR] = useState(read);
  useEffect(() => {
    const on = () => setR(read());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return r;
}

export function go(path: string): void {
  location.hash = "#/" + path.replace(/^\//, "");
}
