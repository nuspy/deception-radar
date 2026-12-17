"""Zoom Realtime Media Streams: audio e video di ogni partecipante, senza bot nella riunione.

Flusso (documentazione RTMS di Zoom):
1. Zoom chiama il webhook `meeting.rtms_started` con `meeting_uuid`, `rtms_stream_id`,
   `server_urls`. La verifica dell'indirizzo (`endpoint.url_validation`) risponde con l'HMAC del
   token del webhook.
2. Connessione di segnalazione a `server_urls` con la firma HMAC-SHA256(client secret,
   "client_id,meeting_uuid,rtms_stream_id"); la risposta indica i server dei media.
3. Connessione dei media con audio a 16 kHz per partecipante (L16) e video JPEG; ogni
   messaggio porta `user_id`, `user_name` e i dati in base64. Keep-alive a cui si risponde.
4. Ogni partecipante con video diventa una sessione dal vivo del radar.

Serve un'app Zoom con RTMS approvata dall'amministratore dell'account. Senza credenziali il
connettore resta spento; i messaggi sono quelli della documentazione pubblica di RTMS.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import threading
import time

import cv2
import numpy as np

from . import load, secret

log = logging.getLogger("radar.zoom")

SIGNAL_HANDSHAKE_REQ, SIGNAL_HANDSHAKE_RESP = 1, 2
MEDIA_HANDSHAKE_REQ, MEDIA_HANDSHAKE_RESP = 3, 4
CLIENT_READY_ACK = 7
KEEP_ALIVE_REQ, KEEP_ALIVE_RESP = 12, 13
MEDIA_AUDIO, MEDIA_VIDEO = 14, 15
STREAM_STATE_UPDATE, SESSION_STATE_UPDATE = 8, 9
MEDIA_TYPE_AUDIO, MEDIA_TYPE_VIDEO = 1, 2


def url_validation(plain_token: str) -> dict:
    tok = secret("zoom", "webhook_token")
    enc = hmac.new(tok.encode(), plain_token.encode(), hashlib.sha256).hexdigest()
    return {"plainToken": plain_token, "encryptedToken": enc}


def verify_signature(headers: dict, body: bytes) -> bool:
    tok = secret("zoom", "webhook_token")
    ts = headers.get("x-zm-request-timestamp", "")
    sig = headers.get("x-zm-signature", "")
    if not tok or not ts or not sig:
        return False
    msg = f"v0:{ts}:{body.decode('utf-8', 'replace')}"
    expect = "v0=" + hmac.new(tok.encode(), msg.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expect, sig)


def _signature(meeting_uuid: str, stream_id: str) -> str:
    cid = load()["zoom"].get("client_id", "")
    sec = secret("zoom", "client_secret")
    return hmac.new(sec.encode(), f"{cid},{meeting_uuid},{stream_id}".encode(), hashlib.sha256).hexdigest()


class Participant:
    def __init__(self, manager, meeting: str, uid, name: str) -> None:
        self.r = manager.start_live(f"Zoom · {name or uid}", "zoom", {"meeting": meeting, "participant": name, "user_id": uid})
        self.r.extra["stoppers"] = [lambda: None]
        self.feed = self.r.source


class RTMSStream:
    def __init__(self, manager, meeting_uuid: str, stream_id: str, server_urls: str) -> None:
        self.manager = manager
        self.meeting = meeting_uuid
        self.stream = stream_id
        self.urls = server_urls
        self.people: dict = {}
        self.max = int(load()["zoom"].get("max_participants") or 6)
        self.stop_evt = threading.Event()

    def start(self) -> None:
        threading.Thread(target=lambda: asyncio.run(self._run()), name="zoom-rtms", daemon=True).start()

    def _person(self, uid, name):
        p = self.people.get(uid)
        if p is None and len(self.people) < self.max:
            p = self.people[uid] = Participant(self.manager, self.meeting, uid, name)
        return p

    async def _run(self) -> None:
        import websockets
        sig = _signature(self.meeting, self.stream)
        async with websockets.connect(self.urls) as sws:
            await sws.send(json.dumps({"msg_type": SIGNAL_HANDSHAKE_REQ, "protocol_version": 1,
                                       "meeting_uuid": self.meeting, "rtms_stream_id": self.stream,
                                       "sequence": int(time.time() * 1000), "signature": sig}))
            resp = json.loads(await sws.recv())
            if resp.get("status_code", 0) != 0:
                log.error("RTMS signaling rifiutato: %s", resp)
                return
            media_url = ((resp.get("media_server") or {}).get("server_urls") or {}).get("all") \
                or ((resp.get("media_server") or {}).get("server_urls") or {}).get("video")
            media_task = asyncio.create_task(self._media(media_url, sig, sws))
            try:
                async for raw in sws:
                    m = json.loads(raw)
                    if m.get("msg_type") == KEEP_ALIVE_REQ:
                        await sws.send(json.dumps({"msg_type": KEEP_ALIVE_RESP, "timestamp": m.get("timestamp")}))
                    elif m.get("msg_type") in (STREAM_STATE_UPDATE, SESSION_STATE_UPDATE) and m.get("state") in (2, 3, "STOPPED", "TERMINATED"):
                        break
                    if self.stop_evt.is_set():
                        break
            finally:
                media_task.cancel()
                for p in self.people.values():
                    p.feed.close()

    async def _media(self, url: str, sig: str, sws) -> None:
        import websockets
        async with websockets.connect(url, max_size=2 ** 24) as mws:
            await mws.send(json.dumps({
                "msg_type": MEDIA_HANDSHAKE_REQ, "protocol_version": 1, "meeting_uuid": self.meeting,
                "rtms_stream_id": self.stream, "signature": sig, "media_type": MEDIA_TYPE_AUDIO | MEDIA_TYPE_VIDEO,
                "payload_encryption": False,
                "media_params": {
                    # audio grezzo L16, 16 kHz, mono, un flusso per partecipante
                    "audio": {"content_type": 2, "sample_rate": 1, "channel": 1, "codec": 1, "data_opt": 2, "send_rate": 100},
                    # video JPEG 720p a 25 fotogrammi al secondo, un flusso per partecipante
                    "video": {"content_type": 3, "codec": 5, "resolution": 2, "fps": 25, "data_opt": 3},
                },
            }))
            resp = json.loads(await mws.recv())
            if resp.get("status_code", 0) != 0:
                log.error("RTMS media rifiutato: %s", resp)
                return
            await sws.send(json.dumps({"msg_type": CLIENT_READY_ACK, "rtms_stream_id": self.stream}))
            async for raw in mws:
                m = json.loads(raw)
                t = m.get("msg_type")
                if t == KEEP_ALIVE_REQ:
                    await mws.send(json.dumps({"msg_type": KEEP_ALIVE_RESP, "timestamp": m.get("timestamp")}))
                    continue
                c = m.get("content") or {}
                uid, name = c.get("user_id"), c.get("user_name", "")
                if not c.get("data"):
                    continue
                data = base64.b64decode(c["data"])
                p = self._person(uid, name)
                if p is None:
                    continue
                if t == MEDIA_AUDIO:
                    pcm = np.frombuffer(data[: len(data) // 2 * 2], "<i2").astype(np.float32) / 32768.0
                    p.feed.audio(pcm, 16000)
                elif t == MEDIA_VIDEO:
                    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
                    if img is not None:
                        p.feed.video(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))


_streams: dict[str, RTMSStream] = {}


def on_webhook(manager, event: dict) -> dict:
    ev = event.get("event")
    pl = event.get("payload") or {}
    if ev == "endpoint.url_validation":
        return url_validation(pl.get("plainToken", ""))
    if not load()["zoom"].get("enabled"):
        return {"ignored": "zoom connector disabled"}
    if ev == "meeting.rtms_started":
        s = RTMSStream(manager, pl.get("meeting_uuid", ""), pl.get("rtms_stream_id", ""), pl.get("server_urls", ""))
        _streams[s.stream] = s
        s.start()
        return {"ok": True}
    if ev == "meeting.rtms_stopped":
        s = _streams.pop(pl.get("rtms_stream_id", ""), None)
        if s is not None:
            s.stop_evt.set()
        return {"ok": True}
    return {"ignored": ev}
