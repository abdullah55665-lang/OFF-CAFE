// Live updates over Server-Sent Events. Pages subscribe to event types and
// refetch; new orders and serious alerts also show a toast and play a chime.
import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { post } from "./api";
import { useSession } from "./session";

export type LiveEvent = { type: string; store_id: number | null; data: any };
type Handler = (e: LiveEvent) => void;

type Ctx = { connected: boolean; subscribe: (types: string[] | "*", fn: Handler) => () => void };
const LiveCtx = createContext<Ctx>({ connected: false, subscribe: () => () => {} });

let audioCtx: AudioContext | null = null;
export function chime(kind: "order" | "alert" = "order") {
  try {
    audioCtx = audioCtx || new (window.AudioContext || (window as any).webkitAudioContext)();
    const notes = kind === "order" ? [660, 880] : [520, 390, 520];
    notes.forEach((f, i) => {
      const o = audioCtx!.createOscillator();
      const g = audioCtx!.createGain();
      o.type = "sine";
      o.frequency.value = f;
      const t0 = audioCtx!.currentTime + i * 0.16;
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.exponentialRampToValueAtTime(0.18, t0 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.15);
      o.connect(g).connect(audioCtx!.destination);
      o.start(t0);
      o.stop(t0 + 0.16);
    });
  } catch { /* audio not allowed yet */ }
}

export function LiveProvider({ children }: { children: React.ReactNode }) {
  const { me } = useSession();
  const [connected, setConnected] = useState(false);
  const handlers = useRef(new Set<{ types: string[] | "*"; fn: Handler }>());

  useEffect(() => {
    if (!me) return;
    let es: EventSource | null = null;
    let stopped = false;
    let retry = 1000;
    let timer: number | undefined;
    const connect = async () => {
      try {
        const { ticket } = await post<{ ticket: string }>("/api/stream/ticket");
        if (stopped) return;
        es = new EventSource(`/api/stream?ticket=${encodeURIComponent(ticket)}`);
        es.onopen = () => { setConnected(true); retry = 1000; };
        es.onmessage = (m) => {
          try {
            const ev: LiveEvent = JSON.parse(m.data);
            handlers.current.forEach((h) => { if (h.types === "*" || h.types.includes(ev.type)) h.fn(ev); });
          } catch { /* ignore */ }
        };
        es.onerror = () => {
          setConnected(false);
          es?.close();
          if (!stopped) timer = window.setTimeout(connect, (retry = Math.min(retry * 2, 20000)));
        };
      } catch {
        setConnected(false);
        if (!stopped) timer = window.setTimeout(connect, (retry = Math.min(retry * 2, 20000)));
      }
    };
    connect();
    return () => { stopped = true; es?.close(); clearTimeout(timer); setConnected(false); };
  }, [me?.session?.id]);

  const subscribe = useCallback((types: string[] | "*", fn: Handler) => {
    const h = { types, fn };
    handlers.current.add(h);
    return () => { handlers.current.delete(h); };
  }, []);

  return <LiveCtx.Provider value={{ connected, subscribe }}>{children}</LiveCtx.Provider>;
}

export const useLive = () => useContext(LiveCtx);

/** Re-run `fn` whenever one of the event types arrives (debounced). */
export function useLiveRefresh(types: string[], fn: () => void, storeId?: number | null) {
  const { subscribe } = useLive();
  const ref = useRef(fn);
  ref.current = fn;
  useEffect(() => {
    let t: number | undefined;
    const off = subscribe(types, (e) => {
      if (storeId && e.store_id && e.store_id !== storeId) return;
      clearTimeout(t);
      t = window.setTimeout(() => ref.current(), 250);
    });
    return () => { off(); clearTimeout(t); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subscribe, types.join(","), storeId]);
}
