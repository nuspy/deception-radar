// Webcam e microfono del browser verso il motore (WebRTC). Usato dalla GUI sul PC e dal telefono.
import { api } from "./api";

export interface Publisher {
  stream: MediaStream;
  pc: RTCPeerConnection;
  session: string;
  stop: () => void;
}

async function waitIce(pc: RTCPeerConnection): Promise<void> {
  if (pc.iceGatheringState === "complete") return;
  await new Promise<void>((res) => {
    const done = () => {
      if (pc.iceGatheringState === "complete") {
        pc.removeEventListener("icegatheringstatechange", done);
        res();
      }
    };
    pc.addEventListener("icegatheringstatechange", done);
    setTimeout(res, 2500);
  });
}

export async function publish(stream: MediaStream, opts: { name: string; source: string; session?: string;
  kinds?: string[]; device?: string; profile?: string }): Promise<Publisher> {
  const pc = new RTCPeerConnection({ iceServers: [] });
  for (const tr of stream.getTracks()) pc.addTrack(tr, stream);
  const offer = await pc.createOffer();
  await pc.setLocalDescription(offer);
  await waitIce(pc);
  const ans = await api.post("/api/live/offer", { sdp: pc.localDescription!.sdp, type: pc.localDescription!.type,
    name: opts.name, source: opts.source, session: opts.session, kinds: opts.kinds, device: opts.device, profile: opts.profile });
  await pc.setRemoteDescription({ sdp: ans.sdp, type: ans.type });
  return {
    stream, pc, session: ans.session,
    stop: () => {
      pc.close();
      stream.getTracks().forEach((t) => t.stop());
    },
  };
}

export async function openCamera(deviceId?: string, audioId?: string, facing?: "user" | "environment"): Promise<MediaStream> {
  return navigator.mediaDevices.getUserMedia({
    video: { deviceId: deviceId ? { exact: deviceId } : undefined, facingMode: facing, width: { ideal: 1280 },
      height: { ideal: 720 }, frameRate: { ideal: 60, max: 60 } },
    audio: { deviceId: audioId ? { exact: audioId } : undefined, echoCancellation: false, noiseSuppression: false,
      autoGainControl: false, channelCount: 1 },
  });
}

/** Il flusso in uso dalla GUI che ha aperto la webcam: la vista lo mostra senza ritardo. */
export const localStreams = new Map<string, MediaStream>();
