"""Riga di comando.

    python -m radar serve [--port 7340] [--host 0.0.0.0] [--open]
    python -m radar analyze <file o link> [--name NOME]      analisi senza GUI
    python -m radar export <sessione> video|html|clips       un'uscita da una sessione
    python -m radar factcheck <sessione> [--all]             riscontro in rete a posteriori
"""
from __future__ import annotations

import argparse
import logging
import sys
import threading
import webbrowser


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="deception-radar")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    from .config import DEFAULT_PORT
    s.add_argument("--port", type=int, default=DEFAULT_PORT)
    s.add_argument("--host", default="0.0.0.0")
    s.add_argument("--open", action="store_true")
    a = sub.add_parser("analyze")
    a.add_argument("source")
    a.add_argument("--name")
    e = sub.add_parser("export")
    e.add_argument("session")
    e.add_argument("kind", choices=["video", "html", "clips"])
    f = sub.add_parser("factcheck")
    f.add_argument("session")
    f.add_argument("--all", action="store_true")
    f.add_argument("--claims", help="id delle affermazioni, separati da virgole")
    pl = sub.add_parser("plausibility")
    pl.add_argument("session")
    lr = sub.add_parser("lipread")
    lr.add_argument("session")
    lr.add_argument("--uses", default="voice,speaker,offmic,silent", help="voice, speaker, offmic, silent")
    lr.add_argument("--lang", default=None, help="model language (default: the session's language)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if args.cmd == "serve":
        import uvicorn
        from .server.app import app
        app.state.port = args.port
        if args.open:
            threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{args.port}/")).start()
        uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
        return 0

    from .config import ensure_dirs
    ensure_dirs()
    if args.cmd == "analyze":
        from pathlib import Path
        from .server.manager import manager
        src = args.source
        r = manager.start_url(src, args.name) if src.startswith(("http://", "https://")) \
            else manager.start_file(Path(src), args.name or Path(src).stem)
        import time
        while r.analyzer is None and r.session.meta.get("status") != "error":
            time.sleep(0.5)
        if r.analyzer is not None:
            r.analyzer.wait()
        print(r.session.dir)
        return 0
    from .session import Session
    from . import jobs
    sess = Session(args.session)
    if not sess.exists():
        print("sessione non trovata", file=sys.stderr)
        return 1

    def printer(j):
        print(f"\r{j.state} {j.progress * 100:5.1f}% {j.message[:80]:80s}", end="", flush=True)

    if args.cmd == "lipread":
        from .lipread.session import run_lipreading
        j = jobs.start("lipreading", sess.id, {}, lambda jb: run_lipreading(
            sess, jb, uses=[u.strip() for u in args.uses.split(",")], lang=args.lang), printer)
    elif args.cmd == "plausibility":
        from .plausibility_job import run_plausibility
        j = jobs.start("plausibility", sess.id, {}, lambda jb: run_plausibility(sess, jb), printer)
    elif args.cmd == "export":
        from .export import run_export
        j = jobs.start(f"export-{args.kind}", sess.id, {}, lambda jb: run_export(sess, args.kind, jb, {}), printer)
    else:
        from .factcheck.checker import run_factcheck
        j = jobs.start("factcheck", sess.id, {}, lambda jb: run_factcheck(sess, jb, scope="all" if args.all else None,
                                                                          claim_ids=args.claims), printer)
    while j.finished is None:
        import time
        time.sleep(0.5)
    print()
    print(j.result or j.error)
    return 0 if j.state == "done" else 1


if __name__ == "__main__":
    sys.exit(main())
