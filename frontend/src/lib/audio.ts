// Browser audio: microphone up to the handler (16 kHz PCM16), handler voice down (24 kHz PCM16).
// When the cloud voice is offline, handler lines can be read aloud with the browser's own voice.

export type MicState = "off" | "starting" | "live" | "blocked" | "insecure" | "error";

interface AudioSnapshot {
  mic: MicState;
  open: boolean; // open mic vs push to talk
  talking: boolean;
  micLevel: number;
  voiceLevel: number;
  error: string | null;
  browserVoice: boolean;
}

let snap: AudioSnapshot = { mic: "off", open: false, talking: false, micLevel: 0, voiceLevel: 0, error: null, browserVoice: localStorage.getItem("ow.browserVoice") === "1" };
const listeners = new Set<() => void>();
const set = (patch: Partial<AudioSnapshot>) => {
  snap = { ...snap, ...patch };
  listeners.forEach((l) => l());
};
export const audioSubscribe = (l: () => void) => {
  listeners.add(l);
  return () => {
    listeners.delete(l);
  };
};
export const audioSnapshot = () => snap;

let ws: WebSocket | null = null;
let playCtx: AudioContext | null = null;
let playHead = 0;
let playing: AudioBufferSourceNode[] = [];
let micCtx: AudioContext | null = null;
let micStream: MediaStream | null = null;

function ensureSocket() {
  if (ws && ws.readyState <= WebSocket.OPEN) return;
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${proto}://${location.host}/ws/audio`);
  ws.binaryType = "arraybuffer";
  ws.onmessage = (e) => {
    if (typeof e.data === "string") {
      try {
        if (JSON.parse(e.data).type === "flush") flushPlayback();
      } catch {
        /* ignore */
      }
      return;
    }
    playPcm(new Int16Array(e.data));
  };
  ws.onclose = () => {
    ws = null;
    setTimeout(() => {
      if (playCtx || micCtx) ensureSocket();
    }, 1500);
  };
}

/** Call from a click or key press so the browser allows sound. */
export function enableSpeaker() {
  if (!playCtx) playCtx = new AudioContext();
  if (playCtx.state === "suspended") void playCtx.resume();
  ensureSocket();
}

function playPcm(pcm: Int16Array) {
  if (!playCtx || pcm.length === 0) return;
  const buffer = playCtx.createBuffer(1, pcm.length, 24000);
  const out = buffer.getChannelData(0);
  let sum = 0;
  for (let i = 0; i < pcm.length; i++) {
    out[i] = pcm[i] / 0x8000;
    sum += out[i] * out[i];
  }
  set({ voiceLevel: Math.min(1, Math.sqrt(sum / pcm.length) * 4) });
  const node = playCtx.createBufferSource();
  node.buffer = buffer;
  node.connect(playCtx.destination);
  playHead = Math.max(playHead, playCtx.currentTime + 0.04);
  node.start(playHead);
  playHead += buffer.duration;
  playing.push(node);
  node.onended = () => {
    playing = playing.filter((n) => n !== node);
    if (playing.length === 0) set({ voiceLevel: 0 });
  };
}

function flushPlayback() {
  playing.forEach((n) => {
    try {
      n.stop();
    } catch {
      /* already stopped */
    }
  });
  playing = [];
  playHead = 0;
  set({ voiceLevel: 0 });
}

export async function startMic(): Promise<boolean> {
  if (snap.mic === "live") return true;
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    set({ mic: "insecure", error: "This browser only allows the microphone on a secure (https) page or on the Mac itself." });
    return false;
  }
  set({ mic: "starting", error: null });
  try {
    enableSpeaker();
    micStream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
    micCtx = new AudioContext();
    await micCtx.audioWorklet.addModule("/mic-worklet.js");
    const source = micCtx.createMediaStreamSource(micStream);
    const node = new AudioWorkletNode(micCtx, "mic-processor");
    node.port.onmessage = (e: MessageEvent<{ pcm: ArrayBuffer; level: number }>) => {
      const sending = snap.open || snap.talking;
      set({ micLevel: sending ? Math.min(1, e.data.level * 5) : 0 });
      if (sending && ws?.readyState === WebSocket.OPEN) ws.send(e.data.pcm);
    };
    source.connect(node);
    set({ mic: "live" });
    return true;
  } catch (err) {
    const denied = err instanceof DOMException && (err.name === "NotAllowedError" || err.name === "SecurityError");
    set({ mic: denied ? "blocked" : "error", error: denied ? "Microphone access was blocked. Allow it in the browser's site settings." : String((err as Error).message || err) });
    return false;
  }
}

export function stopMic() {
  micStream?.getTracks().forEach((t) => t.stop());
  micStream = null;
  void micCtx?.close();
  micCtx = null;
  set({ mic: "off", open: false, talking: false, micLevel: 0 });
}

export async function setTalking(down: boolean) {
  if (down) {
    if (!(await startMic())) return;
    set({ talking: true });
  } else if (snap.talking) {
    set({ talking: false, micLevel: 0 });
    if (!snap.open && ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "ptt_end" }));
  }
}

export async function setOpenMic(open: boolean) {
  if (open && !(await startMic())) return;
  set({ open });
  if (!open && ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "ptt_end" }));
}

export function setBrowserVoice(on: boolean) {
  localStorage.setItem("ow.browserVoice", on ? "1" : "0");
  set({ browserVoice: on });
  if (!on) window.speechSynthesis?.cancel();
}

/** Read a handler line aloud with the device's built-in voice (used when the cloud voice is offline). */
export function speakLocally(text: string, kind: string) {
  if (!snap.browserVoice || !("speechSynthesis" in window)) return;
  if (kind === "priority") window.speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.rate = 1.05;
  u.pitch = 0.9;
  window.speechSynthesis.speak(u);
}

/** A short tone to prove the speaker path works. */
export function testTone() {
  enableSpeaker();
  if (!playCtx) return;
  const osc = playCtx.createOscillator();
  const gain = playCtx.createGain();
  osc.frequency.value = 660;
  gain.gain.setValueAtTime(0.0001, playCtx.currentTime);
  gain.gain.exponentialRampToValueAtTime(0.2, playCtx.currentTime + 0.03);
  gain.gain.exponentialRampToValueAtTime(0.0001, playCtx.currentTime + 0.45);
  osc.connect(gain).connect(playCtx.destination);
  osc.start();
  osc.stop(playCtx.currentTime + 0.5);
}
