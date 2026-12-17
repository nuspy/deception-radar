"""Cattura di una finestra qualunque del PC con l'audio della sola applicazione.

La via universale per le app di videochiamata sul PC (Teams, Zoom, WhatsApp, Viber, Telegram,
Skype, Signal, Meet nel browser): video con Windows Graphics Capture (`windows-capture`), audio
con la cattura per processo di Windows (`connectors/audiocap`, che include i processi figli: nei
browser l'audio esce da un processo figlio). Se l'audio dell'app non si può catturare, si usa
quello di tutto il sistema.
"""
from __future__ import annotations

import logging
import subprocess
import threading
import time

import numpy as np
import psutil

from ..config import ROOT
from .live import LiveFeed

log = logging.getLogger("radar.window")
AUDIOCAP = ROOT / "connectors" / "audiocap" / "bin" / "audiocap.exe"
KNOWN = {
    "ms-teams.exe": "Microsoft Teams", "teams.exe": "Microsoft Teams", "zoom.exe": "Zoom",
    "whatsapp.exe": "WhatsApp", "whatsapp.root.exe": "WhatsApp", "viber.exe": "Viber", "telegram.exe": "Telegram",
    "skype.exe": "Skype", "signal.exe": "Signal", "webexmta.exe": "Webex", "ciscocollabhost.exe": "Webex",
    "chrome.exe": "Chrome", "msedge.exe": "Edge", "firefox.exe": "Firefox", "discord.exe": "Discord",
    "slack.exe": "Slack", "facetime": "FaceTime",
}
SKIP = {"explorer.exe", "textinputhost.exe", "applicationframehost.exe", "shellexperiencehost.exe",
        "searchhost.exe", "startmenuexperiencehost.exe", "systemsettings.exe", "lockapp.exe"}


def list_windows() -> list[dict]:
    import win32gui
    import win32process
    out = []

    def cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd) or win32gui.GetParent(hwnd):
            return True
        title = win32gui.GetWindowText(hwnd).strip()
        if not title:
            return True
        l, t, r, b = win32gui.GetWindowRect(hwnd)
        if r - l < 200 or b - t < 150:
            return True
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        try:
            name = psutil.Process(pid).name()
        except psutil.Error:
            name = "?"
        if name.lower() in SKIP:
            return True
        out.append({"hwnd": int(hwnd), "title": title[:140], "process": name, "pid": pid,
                    "app": KNOWN.get(name.lower()), "minimized": bool(win32gui.IsIconic(hwnd))})
        return True

    win32gui.EnumWindows(cb, None)
    # prima le app di videochiamata conosciute
    out.sort(key=lambda w: (w["app"] is None, w["process"].lower(), w["title"].lower()))
    return out


def root_pid(pid: int) -> int:
    """Il processo più in alto con lo stesso eseguibile (il browser principale, non la scheda)."""
    try:
        p = psutil.Process(pid)
        name = p.name()
        while True:
            par = p.parent()
            if par is None or par.name() != name:
                return p.pid
            p = par
    except psutil.Error:
        return pid


class AppAudio(threading.Thread):
    def __init__(self, feed: LiveFeed, pid: int | None) -> None:
        super().__init__(name="app-audio", daemon=True)
        self.feed = feed
        self.pid = pid
        self.proc: subprocess.Popen | None = None
        self.rate = 48000
        self.mode = "none"

    def run(self) -> None:
        if not AUDIOCAP.is_file():
            log.warning("audiocap non compilato: %s", AUDIOCAP)
            return
        for args, mode in (([f"--pid", str(self.pid)], "app") if self.pid else (None, None), (["--system"], "system")):
            if args is None:
                continue
            self.proc = subprocess.Popen([str(AUDIOCAP), *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            line = self.proc.stderr.readline().decode(errors="replace").strip()
            if line.startswith("RATE"):
                self.rate = int(line.split()[1])
                self.mode = mode
                break
            log.warning("audiocap %s: %s", mode, line)
            self.proc.kill()
            self.proc = None
        if self.proc is None:
            return
        chunk = self.rate // 20 * 4
        while not self.feed.closed:
            b = self.proc.stdout.read(chunk)
            if not b:
                break
            self.feed.audio(np.frombuffer(b[: len(b) // 4 * 4], np.float32).copy(), self.rate)

    def stop(self) -> None:
        if self.proc is not None:
            try:
                self.proc.stdin.close()
                self.proc.wait(timeout=3)
            except Exception:  # noqa: BLE001
                self.proc.kill()


class WindowVideo:
    def __init__(self, feed: LiveFeed, hwnd: int, fps: float = 30.0) -> None:
        from windows_capture import WindowsCapture
        self.feed = feed
        self.min_dt = 1.0 / fps
        self.last = 0.0
        self.control = None
        self.cap = WindowsCapture(cursor_capture=False, draw_border=False, window_hwnd=hwnd,
                                  minimum_update_interval=int(1000 / fps))
        self.closed = threading.Event()

        @self.cap.event
        def on_frame_arrived(frame, capture_control):
            if self.feed.closed:
                capture_control.stop()
                return
            now = time.monotonic()
            if now - self.last < self.min_dt * 0.9:
                return
            self.last = now
            buf = frame.frame_buffer
            rgb = np.ascontiguousarray(buf[:, :, 2::-1])  # BGRA → RGB
            self.feed.video(rgb)

        @self.cap.event
        def on_closed():
            self.closed.set()

    def start(self) -> None:
        self.control = self.cap.start_free_threaded()

    def stop(self) -> None:
        try:
            if self.control is not None:
                self.control.stop()
        except Exception:  # noqa: BLE001
            pass


def start_window(manager, d: dict):
    hwnd = int(d["hwnd"])
    title = d.get("title") or "Window"
    pid = int(d.get("pid") or 0)
    r = manager.start_live(f"{title[:60]}", "window", {"window": title, "process": d.get("process"), "pid": pid},
                           profile=d.get("profile") or None)
    feed: LiveFeed = r.source
    vid = WindowVideo(feed, hwnd)
    vid.start()
    stoppers = [vid.stop]
    if d.get("audio", True):
        aud = AppAudio(feed, root_pid(pid) if pid else None)
        aud.start()
        stoppers.append(aud.stop)
        r.extra["audio"] = aud
    r.extra["stoppers"] = stoppers
    return r
