// Pannello laterale: sceglie il partecipante, avvia video (content script) e audio (offscreen),
// mostra la console compatta del motore.
const $ = (id) => document.getElementById(id);
let session = null;
let engine = "http://127.0.0.1:7340";

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab;
}

async function checkEngine() {
  engine = (await chrome.runtime.sendMessage({ type: "engine" })).engine;
  $("engine").value = engine;
  try {
    const r = await fetch(`${engine}/api/health`);
    const h = await r.json();
    $("engine-state").textContent = `Engine ready: ${h.engine.name} ${h.engine.version}${h.gpu ? " on " + h.gpu : ""}.`;
    return true;
  } catch {
    $("engine-state").textContent = `The engine does not answer at ${engine}. Start Deception Radar on the PC.`;
    return false;
  }
}

async function listTiles() {
  $("error").textContent = "";
  const tab = await activeTab();
  const box = $("tiles");
  box.innerHTML = "";
  let res;
  try {
    res = await chrome.tabs.sendMessage(tab.id, { type: "tiles" });
  } catch {
    box.innerHTML = '<p class="muted">Open a Meet, Teams, Zoom, Webex, Jitsi or Whereby call in this tab, then press “Find participants again”.</p>';
    return;
  }
  if (!res.tiles.length) {
    box.innerHTML = '<p class="muted">No participant video yet: turn on video or wait for others to join.</p>';
    return;
  }
  for (const t of res.tiles) {
    const b = document.createElement("button");
    b.className = "tile";
    b.innerHTML = `${t.thumb ? `<img src="${t.thumb}" alt="">` : ""}<span></span><small class="muted">${t.w}×${t.h}</small>`;
    b.querySelector("span").textContent = t.name;
    b.addEventListener("click", () => start(tab.id, t));
    box.appendChild(b);
  }
}

async function start(tabId, t) {
  $("error").textContent = "";
  try {
    const v = await chrome.tabs.sendMessage(tabId, { type: "start", id: t.id, name: t.name });
    if (v.error) throw new Error(v.error);
    session = v.session;
    const a = await chrome.runtime.sendMessage({ type: "start-audio", tabId, session });
    if (a && a.error) $("error").textContent = `Video only: ${a.error}`;
    $("who").textContent = t.name;
    $("view").src = `${engine}/?engine=${encodeURIComponent(engine)}#/view/${session}`;
    $("setup").hidden = true;
    $("live").hidden = false;
  } catch (e) {
    $("error").textContent = String(e.message || e);
  }
}

$("stop").addEventListener("click", async () => {
  await chrome.runtime.sendMessage({ type: "stop", session });
  $("live").hidden = true;
  $("setup").hidden = false;
  // la sessione resta nel motore: si rivede e si esporta dalla GUI
  if (session) {
    const p = document.createElement("p");
    p.innerHTML = `Session saved. <a target="_blank" href="${engine}/#/s/${session}">Open it in Deception Radar</a>.`;
    $("tiles").before(p);
  }
  session = null;
});
$("refresh").addEventListener("click", listTiles);
$("save").addEventListener("click", async () => {
  await chrome.storage.local.set({ engine: $("engine").value.trim() || "http://127.0.0.1:7340" });
  if (await checkEngine()) listTiles();
});

(async () => {
  if (await checkEngine()) listTiles();
})();
