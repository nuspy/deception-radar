"""Il renderer delle esportazioni: la pagina `ui/dist/export.html` in Chromium senza finestra.

Le pagine si servono da disco con l'intercettazione delle richieste di Playwright (gli script a
moduli non partono da file://). Più pagine lavorano insieme sui fotogrammi; l'ordine si
ricompone prima di scrivere.
"""
from __future__ import annotations

import asyncio
import base64
import json
import mimetypes
from pathlib import Path

import cv2
import numpy as np

from ..config import UI_DIST

ORIGIN = "http://radar-export.local"


class RendererPool:
    def __init__(self, timeline: dict, workers: int = 3, width: int = 1920, height: int = 1080) -> None:
        self.timeline = timeline
        self.workers = max(1, workers)
        self.width = width
        self.height = height
        self._pw = None
        self._browser = None
        self.pages = []

    async def __aenter__(self) -> "RendererPool":
        from playwright.async_api import async_playwright
        if not (UI_DIST / "export.html").is_file():
            raise RuntimeError("GUI not built: run `npm run build` in ui/")
        self._pw = await async_playwright().start()
        try:
            self._browser = await self._pw.chromium.launch(channel="msedge")
        except Exception:  # noqa: BLE001 - senza Edge si usa il Chromium di Playwright
            self._browser = await self._pw.chromium.launch()
        data = json.dumps(self.timeline)
        for _ in range(self.workers):
            ctx = await self._browser.new_context(viewport={"width": 400, "height": 300})
            await ctx.route(f"{ORIGIN}/**", self._serve)
            page = await ctx.new_page()
            await page.goto(f"{ORIGIN}/export.html")
            await page.wait_for_function("window.radarExportReady === true")
            await page.evaluate("([d, w, h]) => window.radarExport.init(JSON.parse(d), {width: w, height: h})",
                                [data, self.width, self.height])
            self.pages.append(page)
        return self

    async def __aexit__(self, *exc) -> None:
        if self._browser is not None:
            await self._browser.close()
        if self._pw is not None:
            await self._pw.stop()

    @staticmethod
    async def _serve(route) -> None:
        path = route.request.url[len(ORIGIN):].split("?")[0].lstrip("/") or "export.html"
        f = (UI_DIST / path).resolve()
        if not str(f).startswith(str(UI_DIST.resolve())) or not f.is_file():
            await route.fulfill(status=404, body="")
            return
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if f.suffix == ".js":
            ctype = "text/javascript"
        await route.fulfill(status=200, body=f.read_bytes(), headers={"Content-Type": ctype})

    async def frames(self, items: list[tuple[float, np.ndarray | None]]) -> list[np.ndarray]:
        """Un fotogramma per elemento (t, immagine BGR della sorgente), con le pagine in parallelo."""
        async def one(page, t, img):
            b64 = None
            if img is not None:
                ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 88])
                b64 = base64.b64encode(buf.tobytes()).decode("ascii") if ok else None
            out = await page.evaluate("([t, j]) => window.radarExport.frame(t, j)", [t, b64])
            return _decode(out)
        res: list[np.ndarray] = []
        for i in range(0, len(items), self.workers):
            chunk = items[i:i + self.workers]
            res += await asyncio.gather(*(one(self.pages[k], t, img) for k, (t, img) in enumerate(chunk)))
        return res

    async def card(self, *args) -> np.ndarray:
        return _decode(await self.pages[0].evaluate("(a) => window.radarExport.card(...a)", list(args)))

    async def text_card(self, title: str, lines: list[str]) -> np.ndarray:
        return _decode(await self.pages[0].evaluate("([t, l]) => window.radarExport.textCard(t, l)", [title, lines]))


def _decode(b64: str) -> np.ndarray:
    buf = np.frombuffer(base64.b64decode(b64), np.uint8)
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)
