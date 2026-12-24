"""I casi del kit OSINT: `sessions/osint/<id>/` con i file di ingresso, gli artefatti, il risultato e le uscite."""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from ..config import DATA_DIR
from ..session import Session
from .. import timeline as tl

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".3gp", ".ts"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac", ".opus"}


def root() -> Path:
    return DATA_DIR / "osint"


def kind_of(p: Path) -> str:
    e = p.suffix.lower()
    return "image" if e in IMAGE_EXT else "video" if e in VIDEO_EXT else "audio" if e in AUDIO_EXT else "file"


class Case:
    def __init__(self, cid: str) -> None:
        if not re.fullmatch(r"[\w-]+", cid or ""):
            raise KeyError(cid)
        self.id = cid
        self.dir = root() / cid

    def exists(self) -> bool:
        return (self.dir / "case.json").is_file()

    def path(self, *parts: str) -> Path:
        return self.dir.joinpath(*parts)

    def read(self, name: str, default=None):
        try:
            return json.loads(self.path(name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default

    def write(self, name: str, data) -> None:
        tmp = self.path(name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        for k in range(20):
            try:
                tmp.replace(self.path(name))
                return
            except PermissionError:  # Windows: un'altra richiesta lo sta leggendo
                time.sleep(0.05 * (k + 1))
        tmp.replace(self.path(name))

    @property
    def meta(self) -> dict:
        return self.read("case.json", {}) or {}

    def set(self, **kw) -> dict:
        m = self.meta
        m.update(kw)
        self.write("case.json", m)
        return m

    def inputs(self, *kinds: str) -> list[tuple[str, Path]]:
        """(nome mostrato, percorso) dei file del caso, compresi i video delle sessioni del radar scelte."""
        out = []
        for i in self.meta.get("inputs", []):
            p = self.path("inputs", i["file"]) if i.get("file") else None
            if i.get("session"):
                p = tl.media_path(Session(i["session"]))
            if p is not None and p.is_file() and (not kinds or kind_of(p) in kinds):
                out.append((i.get("name") or p.name, p))
        return out

    def artifact(self, name: str) -> Path:
        d = self.path("artifacts")
        d.mkdir(exist_ok=True)
        return d / name

    def media(self, mid: str, name: str, src: Path, **kw) -> dict:
        """Copia un file d'ingresso tra gli artefatti, perché la GUI e la pagina lo mostrino."""
        kind = kind_of(src)
        ext = src.suffix.lower()
        suffix = ".mp4" if kind == "video" else ".png" if ext in (".tif", ".tiff", ".bmp") else ext
        dest = self.artifact(f"{mid}{suffix}")
        if not dest.is_file():
            if kind == "video":
                from ..ingest.file import ensure_browser_playable
                ensure_browser_playable(src, dest)
            elif ext in (".tif", ".tiff", ".bmp"):
                from .common import imread, imwrite
                imwrite(dest, imread(src))
            else:
                shutil.copyfile(src, dest)
        return {"id": mid, "name": name, "kind": kind, "file": f"artifacts/{dest.name}", **kw}


def create(tool: str, name: str, inputs: list[dict], options: dict) -> Case:
    base = f"{time.strftime('%Y%m%d-%H%M%S')}-{tool}"
    cid, n = base, 1
    while (root() / cid).exists():
        n += 1
        cid = f"{base}-{n}"
    c = Case(cid)
    c.path("inputs").mkdir(parents=True)
    rows = []
    for k, i in enumerate(inputs):
        if i.get("session"):
            s = Session(i["session"])
            rows.append({"session": s.id, "name": s.meta.get("name") or s.id, "role": i.get("role")})
            continue
        src = Path(i["path"])
        file = f"{k:02d}_{re.sub(r'[^A-Za-z0-9._ -]', '_', src.name)}"
        shutil.copyfile(src, c.path("inputs", file))
        rows.append({"file": file, "name": i.get("name") or src.stem, "role": i.get("role")})
    # due file con lo stesso nome restano distinguibili
    seen: dict = {}
    for r in rows:
        seen[r["name"]] = seen.get(r["name"], 0) + 1
        if seen[r["name"]] > 1:
            r["name"] = f"{r['name']} ({seen[r['name']]})"
    c.write("case.json", {"id": cid, "tool": tool, "name": name or (rows[0]["name"] if rows else tool),
                          "created": time.time(), "status": "new", "inputs": rows, "options": options})
    return c


def add(c: Case, src: Path, name: str, role: str | None = None) -> None:
    rows = c.meta.get("inputs", [])
    file = f"{len(rows):02d}_{re.sub(r'[^A-Za-z0-9._ -]', '_', src.name)}"
    shutil.copyfile(src, c.path("inputs", file))
    taken = {r["name"] for r in rows}
    n = 2
    base = name
    while name in taken:
        name = f"{base} ({n})"
        n += 1
    c.set(inputs=rows + [{"file": file, "name": name, "role": role}])


def listing(tool: str | None = None) -> list[dict]:
    out = []
    if root().is_dir():
        for d in root().iterdir():
            m = Case(d.name).meta if d.is_dir() else {}
            if m and (tool is None or m.get("tool") == tool):
                res = Case(d.name).read("result.json", {}) or {}
                out.append({**{k: m.get(k) for k in ("id", "tool", "name", "created", "status")},
                            "summary": (res.get("status") or {}).get("label")})
    return sorted(out, key=lambda x: -(x.get("created") or 0))


def delete(cid: str) -> None:
    c = Case(cid)
    if c.exists():
        shutil.rmtree(c.dir)
