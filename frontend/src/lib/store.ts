// Live link to the server. One WebSocket feeds a tiny store that React reads with useSyncExternalStore.
import { useEffect, useState, useSyncExternalStore } from "react";
import type { AppState, Clip, Ev, Line } from "./types";

export interface Store {
  connected: boolean;
  state: AppState | null;
  transcript: Line[];
  events: Ev[];
  clipStamp: { at: number; label: string } | null;
  dataVersion: number; // bumps when tracker or clip data changed on the server
}

let store: Store = { connected: false, state: null, transcript: [], events: [], clipStamp: null, dataVersion: 0 };
const listeners = new Set<() => void>();
const speakers = new Set<(text: string, kind: string) => void>();
let socket: WebSocket | null = null;
let retry = 0;

function set(patch: Partial<Store>) {
  store = { ...store, ...patch };
  listeners.forEach((l) => l());
}

function upsertLine(line: Line) {
  const i = store.transcript.findIndex((t) => t.id === line.id);
  const next = i >= 0 ? store.transcript.map((t, n) => (n === i ? line : t)) : [...store.transcript, line];
  set({ transcript: next.slice(-80) });
}

function onMessage(type: string, data: any) {
  const s = store.state;
  switch (type) {
    case "hello":
      set({ state: data.state, transcript: data.transcript, events: data.events });
      break;
    case "state":
      set({ state: data });
      break;
    case "transcript":
      upsertLine(data);
      break;
    case "event":
      set({ events: [data, ...store.events.filter((e) => e.id !== data.id)].slice(0, 60) });
      break;
    case "speak":
      speakers.forEach((f) => f(data.text, data.kind));
      break;
    case "clip":
      set({ clipStamp: { at: Date.now(), label: (data as Clip).label || (data as Clip).reason }, dataVersion: store.dataVersion + 1 });
      break;
    case "clip_deleted":
    case "kb":
      set({ dataVersion: store.dataVersion + 1 });
      break;
    case "item":
      set({ dataVersion: store.dataVersion + 1 });
      break;
    case "profile":
      if (s) set({ state: { ...s, profile: data } });
      break;
    case "trunk":
      if (s) set({ state: { ...s, trunk: data } });
      break;
    case "lights":
      if (s) set({ state: { ...s, lights: { ...s.lights, ...data } } });
      break;
    case "agent":
      if (s) set({ state: { ...s, agent: data } });
      break;
  }
}

export function connect() {
  if (socket && socket.readyState <= WebSocket.OPEN) return;
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws`);
  socket = ws;
  ws.onopen = () => {
    retry = 0;
    set({ connected: true });
  };
  ws.onmessage = (e) => {
    try {
      const m = JSON.parse(e.data);
      onMessage(m.type, m.data);
    } catch {
      /* ignore a malformed frame */
    }
  };
  ws.onclose = () => {
    set({ connected: false });
    retry = Math.min(retry + 1, 6);
    setTimeout(connect, 400 * 2 ** retry);
  };
  ws.onerror = () => ws.close();
}

export function sendCommand(text: string) {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: "text", text }));
}

export function onSpeak(fn: (text: string, kind: string) => void) {
  speakers.add(fn);
  return () => {
    speakers.delete(fn);
  };
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => {
    listeners.delete(l);
  };
};

export function useStore<T>(pick: (s: Store) => T): T {
  return useSyncExternalStore(subscribe, () => pick(store));
}

/** True for a moment after a clip is saved, so the screen can confirm it. */
export function useClipFlash(ms = 2600) {
  const stamp = useStore((s) => s.clipStamp);
  const [shown, setShown] = useState<number | null>(null);
  useEffect(() => {
    if (!stamp) return;
    setShown(stamp.at);
    const t = setTimeout(() => setShown(null), ms);
    return () => clearTimeout(t);
  }, [stamp, ms]);
  return !!stamp && shown === stamp.at ? stamp : null;
}
