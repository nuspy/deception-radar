import { useEffect, useState } from "react";
import { api } from "./api";
import { useRoute } from "./router";
import { Home } from "./pages/Home";
import { Analysis } from "./pages/Analysis";
import { Sessions } from "./pages/Sessions";
import { Settings } from "./pages/Settings";
import { Viewer } from "./pages/Viewer";
import { People } from "./pages/People";
import { LipReading } from "./pages/LipReading";
import { Disclaimer, BrandMark } from "./components/common";

const FALLBACK_DISCLAIMER =
  "This analysis must not be considered evidence. It is only a generic indication of points of attention highlighted by an automated system, meant solely as suggestions of what to look at during a human review. Individual communication traits are subjective and not universal: they cannot be the same for everyone, and this system must be considered unreliable.";

function NavIcon({ name }: { name: string }) {
  const p: Record<string, string> = {
    new: "M12 5v14M5 12h14",
    sessions: "M4 6h16M4 12h16M4 18h10",
    people: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm-7 8c0-3.3 3.1-6 7-6s7 2.7 7 6",
    lips: "M3 12c3-4 6-5 9-3 3-2 6-1 9 3-3 4-6 6-9 6s-6-2-9-6zm0 0h18",
    settings: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zm8.5 4a8.5 8.5 0 0 0-.2-1.8l2-1.6-2-3.4-2.4 1a8.6 8.6 0 0 0-3.1-1.8L14.4 2h-4l-.4 2.4A8.6 8.6 0 0 0 7 6.2l-2.4-1-2 3.4 2 1.6a8.5 8.5 0 0 0 0 3.6l-2 1.6 2 3.4 2.4-1a8.6 8.6 0 0 0 3.1 1.8l.4 2.4h4l.4-2.4a8.6 8.6 0 0 0 3.1-1.8l2.4 1 2-3.4-2-1.6c.1-.6.2-1.2.2-1.8z",
  };
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
      <path d={p[name]} />
    </svg>
  );
}

export function App() {
  const route = useRoute();
  const [disclaimer, setDisclaimer] = useState(FALLBACK_DISCLAIMER);
  useEffect(() => {
    api.get("/api/health").then((h) => h.disclaimer && setDisclaimer(h.disclaimer)).catch(() => undefined);
  }, []);
  const page = route[0] || "";

  if (page === "view") {
    return (
      <>
        <Viewer sid={route[1] || null} />
        <Disclaimer text={disclaimer} />
      </>
    );
  }

  const nav = [
    { href: "#/", key: "", label: "New analysis", short: "New", icon: "new" },
    { href: "#/sessions", key: "sessions", label: "Evidence", short: "Evidence", icon: "sessions" },
    { href: "#/people", key: "people", label: "People", short: "People", icon: "people" },
    { href: "#/lips", key: "lips", label: "Lip reading", short: "Lips", icon: "lips" },
    { href: "#/settings", key: "settings", label: "Settings", short: "Settings", icon: "settings" },
  ];
  const current = page === "s" ? "sessions" : page;

  return (
    <div className="shell">
      <header className="topbar">
        <a className="brand" href="#/" aria-label="Deception Radar, new analysis">
          <BrandMark />
          <span>
            <span className="brand-name">Deception Radar</span>
            <br />
            <span className="brand-sub">ARGUS 1.0 · VIDEO + VOICE</span>
          </span>
        </a>
        <nav className="topnav" aria-label="Main">
          {nav.map((n) => (
            <a key={n.key} href={n.href} aria-current={current === n.key ? "page" : undefined}>{n.label}</a>
          ))}
        </nav>
      </header>
      <main>
        {page === "" && <Home />}
        {page === "sessions" && <Sessions />}
        {page === "s" && route[1] && <Analysis sid={route[1]} />}
        {page === "settings" && <Settings section={route[1]} />}
        {page === "people" && <People pid={route[1]} />}
        {page === "lips" && <LipReading sid={route[1]} />}
      </main>
      <nav className="bottomnav" aria-label="Main">
        {nav.map((n) => (
          <a key={n.key} href={n.href} aria-current={current === n.key ? "page" : undefined}>
            <NavIcon name={n.icon} />
            {n.short}
          </a>
        ))}
      </nav>
      <Disclaimer text={disclaimer} />
    </div>
  );
}
