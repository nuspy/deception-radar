// Documento offscreen: l'audio della scheda della chiamata verso il motore, nella stessa sessione
// del video. La cattura della scheda la silenzia: l'audio si rimanda agli altoparlanti.
let pc = null;
let stream = null;
let ctx = null;

async function startAudio({ streamId, session, engine }) {
  stream = await navigator.mediaDevices.getUserMedia({
    audio: { mandatory: { chromeMediaSource: "tab", chromeMediaSourceId: streamId } },
    video: false,
  });
  ctx = new AudioContext();
  ctx.createMediaStreamSource(stream).connect(ctx.destination);
  pc = new RTCPeerConnection({ iceServers: [] });
  stream.getAudioTracks().forEach((t) => pc.addTrack(t, stream));
  const offer = await pc.createOffer();
  await pc.setLocalDescription(offer);
  await new Promise((res) => {
    if (pc.iceGatheringState === "complete") return res();
    pc.addEventListener("icegatheringstatechange", () => pc.iceGatheringState === "complete" && res());
    setTimeout(res, 2500);
  });
  const r = await fetch(`${engine}/api/live/offer`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ sdp: pc.localDescription.sdp, type: pc.localDescription.type, session, kinds: ["audio"] }),
  });
  if (!r.ok) throw new Error(`engine answered ${r.status}`);
  const ans = await r.json();
  await pc.setRemoteDescription({ sdp: ans.sdp, type: ans.type });
  return { ok: true };
}

function stopAll() {
  pc?.close();
  stream?.getTracks().forEach((t) => t.stop());
  ctx?.close();
  pc = stream = ctx = null;
}

chrome.runtime.onMessage.addListener((msg, _s, reply) => {
  if (msg.target !== "offscreen") return;
  if (msg.type === "audio") startAudio(msg).then(reply, (e) => reply({ error: String(e.message || e) }));
  else if (msg.type === "stop") { stopAll(); reply({ ok: true }); }
  return true;
});
