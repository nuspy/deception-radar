"""Scarica i modelli di lettura labiale dalle fonti dei loro autori (lo stesso che fa l'app).

    python tools/install_lipreading.py --accept-terms                 # inglese e italiano
    python tools/install_lipreading.py --accept-terms --lang en,it,es,fr,pt

Dall'app: pagina «Lip reading» → «Download lip reading models».
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from radar.lipread.install import SOURCES, TERMS, install  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description="Download the lip reading models from their authors (research use).")
    ap.add_argument("--accept-terms", action="store_true")
    ap.add_argument("--lang", default="en,it", help="languages: en, it, es, fr, pt (comma separated)")
    args = ap.parse_args()
    if not args.accept_terms:
        print(TERMS)
        for k, v in SOURCES["licenses"].items():
            print(f"  {k}: {v}")
        print("Re-run with --accept-terms if you accept them.")
        return 1
    res = install([x.strip() for x in args.lang.split(",") if x.strip()])
    print("installed:", ", ".join(res["installed"]) or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
