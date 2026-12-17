// Service worker: apre il pannello laterale, fa da tramite verso il motore (niente problemi di CSP
// delle pagine), ottiene l'audio della scheda per il documento offscreen.
const DEFAULT_ENGINE = "http://127.0.0.1:7340";

chrome.runtime.onInstalled.addListener(() => {
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});
});

async function engine() {
  const { engine } = await chrome.storage.local.get("engine");
  return (engine || DEFAULT_ENGINE).replace(/\/$/, "");
}

async function ensureOffscreen() {
  const has = await chrome.offscreen.hasDocument?.();
  if (has) return;
  await chrome.offscreen.createDocument({
    url: "offscreen.html",
    reasons: ["USER_MEDIA"],
    justification: "Capture the call tab's audio and send it to the Deception Radar engine on this PC.",
  });
}

const state = { session: null, tabId: null };

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  (async () => {
    try {
      if (msg.type === "engine") return reply({ engine: await engine() });
      if (msg.type === "offer") {
        // offerta WebRTC del video, dal content script
        const r = await fetch(`${await engine()}/api/live/offer`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(msg.body),
        });
        if (!r.ok) throw new Error(`engine answered ${r.status}`);
        return reply(await r.json());
      }
      if (msg.type === "start-audio") {
        // l'audio della scheda: serve che l'estensione sia stata aperta su questa scheda (clic sull'icona)
        const streamId = await chrome.tabCapture.getMediaStreamId({ targetTabId: msg.tabId });
        await ensureOffscreen();
        state.session = msg.session;
        state.tabId = msg.tabId;
        const res = await chrome.runtime.sendMessage({ target: "offscreen", type: "audio", streamId,
          session: msg.session, engine: await engine() });
        return reply(res || { ok: true });
      }
      if (msg.type === "stop") {
        await chrome.runtime.sendMessage({ target: "offscreen", type: "stop" }).catch(() => {});
        if (state.tabId != null) chrome.tabs.sendMessage(state.tabId, { type: "stop" }).catch(() => {});
        if (msg.session) await fetch(`${await engine()}/api/sessions/${msg.session}/stop`, { method: "POST" }).catch(() => {});
        state.session = null;
        return reply({ ok: true });
      }
      if (msg.type === "state") return reply(state);
      reply({});
    } catch (e) {
      reply({ error: String(e && e.message ? e.message : e) });
    }
  })();
  return true;
});
