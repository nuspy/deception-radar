import { Fragment, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { useRoute } from "./router";
import { Home } from "./pages/Home";
import { Analysis } from "./pages/Analysis";
import { Sessions } from "./pages/Sessions";
import { Settings } from "./pages/Settings";
import { Viewer } from "./pages/Viewer";
import { People } from "./pages/People";
import { LipReading } from "./pages/LipReading";
import { Dashboard } from "./pages/Dashboard";
import { ToolPage } from "./pages/Tool";
import { TOOLS } from "./tools";
import "../osint/osint.css";
import { Disclaimer, BrandMark } from "./components/common";

const FALLBACK_DISCLAIMER =
  "This analysis must not be considered evidence. It is only a generic indication of points of attention highlighted by an automated system, meant solely as suggestions of what to look at during a human review. Individual communication traits are subjective and not universal: they cannot be the same for everyone, and this system must be considered unreliable.";

function NavIcon({ name }: { name: string }) {
  const p: Record<string, string> = {
    home: "M4 11 12 4l8 7M6 10v10h12V10",
    tools: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z",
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

/** Il menu a tendina con tutte le funzioni. */
function ToolsMenu({ current, icon }: { current: boolean; icon?: boolean }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const out = (e: Event) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    const nav = () => setOpen(false);
    document.addEventListener("pointerdown", out);
    document.addEventListener("keydown", esc);
    window.addEventListener("hashchange", nav);
    return () => {
      document.removeEventListener("pointerdown", out);
      document.removeEventListener("keydown", esc);
      window.removeEventListener("hashchange", nav);
    };
  }, [open]);
  return (
    <div className="menu" ref={ref}>
      <button className={`menu-btn${current ? " current" : ""}`} aria-haspopup="true" aria-expanded={open} onClick={() => setOpen(!open)}>
        {icon && <NavIcon name="tools" />}
        Tools{icon ? "" : " ▾"}
      </button>
      {open && (
        <div className="menu-list">
          {TOOLS.map((t) => <a key={t.id} href={t.href} onClick={() => setOpen(false)}>{t.name}</a>)}
        </div>
      )}
    </div>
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
    { href: "#/", key: "", label: "Dashboard", short: "Home", icon: "home" },
    { href: "#/sessions", key: "sessions", label: "Evidence", short: "Evidence", icon: "sessions" },
    { href: "#/people", key: "people", label: "People", short: "People", icon: "people" },
    { href: "#/settings", key: "settings", label: "Settings", short: "Settings", icon: "settings" },
  ];
  const inTools = ["radar", "lips", "t"].includes(page);
  const current = page === "s" ? "sessions" : page;

  return (
    <div className="shell">
      <header className="topbar">
        <a className="brand" href="#/" aria-label="Deception Radar, dashboard">
          <BrandMark />
          <span>
            <span className="brand-name">Deception Radar</span>
            <br />
            <span className="brand-sub">ARGUS 1.0 · VIDEO + VOICE</span>
          </span>
        </a>
        <nav className="topnav" aria-label="Main">
          {nav.map((n, i) => (
            <Fragment key={n.key}>
              <a href={n.href} aria-current={current === n.key ? "page" : undefined}>{n.label}</a>
              {i === 0 && <ToolsMenu current={inTools} />}
            </Fragment>
          ))}
        </nav>
      </header>
      <main>
        {page === "" && <Dashboard />}
        {page === "radar" && <Home />}
        {page === "t" && route[1] && <ToolPage key={route[1]} tool={route[1]} id={route[2]} />}
        {page === "sessions" && <Sessions />}
        {page === "s" && route[1] && <Analysis sid={route[1]} />}
        {page === "settings" && <Settings section={route[1]} />}
        {page === "people" && <People pid={route[1]} />}
        {page === "lips" && <LipReading sid={route[1]} />}
      </main>
      <nav className="bottomnav" aria-label="Main">
        {nav.map((n, i) => (
          <Fragment key={n.key}>
            <a href={n.href} aria-current={current === n.key ? "page" : undefined}>
              <NavIcon name={n.icon} />
              {n.short}
            </a>
            {i === 0 && <ToolsMenu current={inTools} icon />}
          </Fragment>
        ))}
      </nav>
      <Disclaimer text={disclaimer} />
    </div>
  );
}
