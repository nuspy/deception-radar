// Il timeline di una sessione, tenuto aggiornato dal WebSocket del motore.
import { useEffect, useRef, useState } from "react";
import { Timeline } from "../core/timeline";
import { wsUrl } from "./api";

export interface SessionConn {
  tl: Timeline | null;
  running: boolean;
  phase: string;
  progress: { t: number; duration: number } | null;
  error: string | null;
  tick: number;
  thumb: string | null;
  jobs: Record<string, any>;
}

export function useSession(sid: string | null): SessionConn {
  const [state, setState] = useState<SessionConn>({ tl: null, running: false, phase: "connecting", progress: null,
    error: null, tick: 0, thumb: null, jobs: {} });
  const ref = useRef(state);
  ref.current = state;

  useEffect(() => {
    if (!sid) return;
    let ws: WebSocket | null = null;
    let closed = false;
    let retry: number | undefined;
    let pending = false;
    const bump = () => {
      if (pending) return;
      pending = true;
      requestAnimationFrame(() => {
        pending = false;
        setState((s) => ({ ...s, tick: s.tick + 1 }));
      });
    };
    const connect = () => {
      ws = new WebSocket(wsUrl(`/ws/sessions/${sid}`));
      ws.onmessage = (m) => {
        const e = JSON.parse(m.data);
        if (e.type === "snapshot") {
          const cur = ref.current.tl;
          if (cur && cur.meta.id === e.timeline.meta.id) cur.load(e.timeline);
          setState((s) => ({ ...s, tl: cur && cur.meta.id === e.timeline.meta.id ? cur : new Timeline(e.timeline),
            running: e.running, phase: e.phase, error: null, tick: s.tick + 1 }));
          return;
        }
        const tl = ref.current.tl;
        if (e.type === "progress") {
          setState((s) => ({ ...s, progress: { t: e.t, duration: e.duration }, phase: e.phase || s.phase }));
          return;
        }
        if (e.type === "thumb") {
          setState((s) => ({ ...s, thumb: e.jpg }));
          return;
        }
        if (e.type === "job") {
          setState((s) => ({ ...s, jobs: { ...s.jobs, [e.job.id]: e.job }, tick: s.tick + 1 }));
          return;
        }
        if (e.type === "error") {
          setState((s) => ({ ...s, error: e.message }));
          return;
        }
        if (e.type === "done") {
          tl?.apply(e);
          setState((s) => ({ ...s, running: false, phase: "done", tick: s.tick + 1 }));
          return;
        }
        if (tl && tl.apply(e)) bump();
      };
      ws.onclose = () => {
        if (!closed) retry = window.setTimeout(connect, 1500);
      };
    };
    connect();
    return () => {
      closed = true;
      if (retry) clearTimeout(retry);
      ws?.close();
    };
  }, [sid]);

  return state;
}
