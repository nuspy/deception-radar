// Nella pagina della chiamata: trova le miniature video dei partecipanti, ne invia una al motore.
(() => {
  if (window.__argusContent) return;
  window.__argusContent = true;
  // segno visibile anche dalla pagina: lo script dell'estensione è attivo qui
  document.documentElement.dataset.argusExtension = "1";
  let pc = null;
  let marked = null;

  function tiles() {
    const out = [];
    document.querySelectorAll("video").forEach((v, i) => {
      const r = v.getBoundingClientRect();
      if (r.width < 120 || r.height < 90 || v.readyState < 2 || v.videoWidth === 0) return;
      if (!v.dataset.argusId) v.dataset.argusId = `v${Date.now().toString(36)}${i}`;
      out.push({ id: v.dataset.argusId, name: guessName(v), w: v.videoWidth, h: v.videoHeight, area: r.width * r.height,
        thumb: thumb(v) });
    });
    return out.sort((a, b) => b.area - a.area);
  }

  function guessName(v) {
    // il nome del partecipante sta di solito in un elemento vicino alla miniatura
    let el = v;
    for (let k = 0; k < 6 && el; k++) {
      el = el.parentElement;
      if (!el) break;
      const lab = el.getAttribute("aria-label") || el.getAttribute("data-participant-name") || el.getAttribute("title");
      if (lab && lab.length < 80) return lab;
      const n = el.querySelector("[data-self-name], [data-participant-id] span, .participant-name, [class*='name']");
      if (n && n.textContent.trim() && n.textContent.trim().length < 60) return n.textContent.trim();
    }
    return "Participant";
  }

  function thumb(v) {
    try {
      const c = document.createElement("canvas");
      c.width = 160;
      c.height = Math.round((160 * v.videoHeight) / v.videoWidth) || 90;
      c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
      return c.toDataURL("image/jpeg", 0.6);
    } catch {
      return null;
    }
  }

  function mark(v) {
    unmark();
    const r = v.getBoundingClientRect();
    const d = document.createElement("div");
    d.style.cssText = `position:fixed;left:${r.left}px;top:${r.top}px;width:${r.width}px;height:${r.height}px;` +
      "border:3px solid #5CD6F0;border-radius:6px;pointer-events:none;z-index:2147483647;box-sizing:border-box";
    const tag = document.createElement("span");
    tag.textContent = "ARGUS";
    tag.style.cssText = "position:absolute;left:6px;top:6px;background:#5CD6F0;color:#04131D;font:700 11px/1 monospace;padding:4px 6px;border-radius:4px";
    d.appendChild(tag);
    document.body.appendChild(d);
    marked = d;
    const follow = () => {
      if (!marked) return;
      const rr = v.getBoundingClientRect();
      Object.assign(d.style, { left: rr.left + "px", top: rr.top + "px", width: rr.width + "px", height: rr.height + "px" });
      requestAnimationFrame(follow);
    };
    follow();
  }

  function unmark() {
    marked?.remove();
    marked = null;
  }

  async function start(id, name) {
    const v = document.querySelector(`video[data-argus-id="${id}"]`);
    if (!v) throw new Error("the participant's video is gone");
    const stream = v.captureStream ? v.captureStream() : v.mozCaptureStream();
    const vt = stream.getVideoTracks()[0];
    if (!vt) throw new Error("no video track on that tile");
    pc = new RTCPeerConnection({ iceServers: [] });
    pc.addTrack(vt, new MediaStream([vt]));
    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    await new Promise((res) => {
      if (pc.iceGatheringState === "complete") return res();
      pc.addEventListener("icegatheringstatechange", () => pc.iceGatheringState === "complete" && res());
      setTimeout(res, 2500);
    });
    const ans = await chrome.runtime.sendMessage({ type: "offer", body: { sdp: pc.localDescription.sdp,
      type: pc.localDescription.type, name: `${name} · ${location.hostname}`, source: "extension", kinds: ["video"],
      page: location.hostname, participant: name } });
    if (ans.error) throw new Error(ans.error);
    await pc.setRemoteDescription({ sdp: ans.sdp, type: ans.type });
    mark(v);
    return ans.session;
  }

  function stop() {
    pc?.close();
    pc = null;
    unmark();
  }

  chrome.runtime.onMessage.addListener((msg, _s, reply) => {
    if (msg.type === "tiles") reply({ tiles: tiles(), host: location.hostname });
    else if (msg.type === "start") start(msg.id, msg.name).then((session) => reply({ session }), (e) => reply({ error: String(e.message || e) }));
    else if (msg.type === "stop") { stop(); reply({ ok: true }); }
    return true;
  });
})();
