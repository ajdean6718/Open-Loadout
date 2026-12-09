import { useEffect, useState, useSyncExternalStore } from "react";
import { api } from "../lib/api";
import { audioSnapshot, audioSubscribe, enableSpeaker, setBrowserVoice, setOpenMic } from "../lib/audio";
import { useStore } from "../lib/store";
import type { AgentStatus, Toggles } from "../lib/types";
import { ChairAvatar } from "./ChairAvatar";
import { Glyph, Notice, Switch, type GlyphKind } from "./ui";

const BARS = 32;

/** Level meter: your mic and the Chair's voice share one strip. */
function Waveform() {
  const a = useSyncExternalStore(audioSubscribe, audioSnapshot);
  const [hist, setHist] = useState<{ m: number; v: number }[]>(() => Array.from({ length: BARS }, () => ({ m: 0, v: 0 })));
  useEffect(() => {
    setHist((h) => [...h.slice(1), { m: a.micLevel, v: a.voiceLevel }]);
  }, [a.micLevel, a.voiceLevel]);
  return (
    <div className="wave" role="img" aria-label={a.voiceLevel > 0.02 ? "The Chair is speaking" : a.micLevel > 0.02 ? "You are speaking" : "Line quiet"}>
      {hist.map((h, i) => {
        const level = Math.max(h.m, h.v);
        const who = h.v >= h.m && h.v > 0.01 ? "chair" : level > 0.01 ? "you" : undefined;
        return <span key={i} className="wave-bar" data-who={who} style={{ transform: `scaleY(${Math.max(0.08, Math.min(1, level))})` }} />;
      })}
    </div>
  );
}

/** Time since this screen linked up with the Mac. */
function useCallTime(connected: boolean) {
  const [since, setSince] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    setSince(connected ? Date.now() : null);
    if (!connected) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [connected]);
  if (since == null) return "--:--:--";
  const s = Math.max(0, Math.floor((now - since) / 1000));
  const two = (n: number) => String(n).padStart(2, "0");
  return `${two(Math.floor(s / 3600))}:${two(Math.floor((s % 3600) / 60))}:${two(s % 60)}`;
}

function line(connected: boolean): { word: string; glyph: GlyphKind; tone: string } {
  return connected ? { word: "On the line", glyph: "ok", tone: "text-teal" } : { word: "Link down", glyph: "err", tone: "text-heat" };
}

function voiceNote(agent: AgentStatus, connected: boolean): string {
  if (!connected) return "Lost contact with the Mac. Reconnecting.";
  if (agent.state === "live") return agent.fallback_used ? "Voice live on the backup model." : "Voice live.";
  if (agent.state === "connecting" || agent.state === "reconnecting") return "Voice connecting. His lines still show here.";
  if (agent.state === "error") return "Voice link failed. His lines still show here.";
  if (agent.state === "no_sdk") return "Text only. The voice package is missing on the Mac.";
  if (agent.state === "off") return "Text only. The voice is stopped on the Mac.";
  return "Text only. Add a voice key in Setup.";
}

export function CallPanel() {
  const connected = useStore((s) => s.connected);
  const agent = useStore((s) => s.state!.agent);
  const toggles = useStore((s) => s.state!.toggles);
  const lights = useStore((s) => s.state!.lights);
  const a = useSyncExternalStore(audioSubscribe, audioSnapshot);
  const time = useCallTime(connected);
  const [more, setMore] = useState(false);
  const set = (patch: Partial<Toggles>) => void api.post("/api/toggles", patch).catch(() => undefined);
  const st = line(connected);
  const cloud = agent.state === "live";

  return (
    <section className="panel call" aria-label="The call" data-bar={connected ? "teal" : "crimson"}>
      <div className="call-id">
        <ChairAvatar className="call-avatar" />
        <div className="call-who">
          <h2 className="call-name">The Chair</h2>
          <p className={`call-status ${st.tone}`}><Glyph kind={st.glyph} />{st.word}</p>
          <p className="call-time" aria-label="Time on the line">{time}</p>
        </div>
      </div>
      <Waveform />
      <p className="call-note">{voiceNote(agent, connected)}</p>
      <div className="call-switches">
        <Switch label="Mic" on={!toggles.mic_muted} onText="On" offText="Muted" onChange={(v) => set({ mic_muted: !v })} title="Mute every microphone feeding the Chair" />
        <Switch label="Callouts" on={toggles.proactive} onText="Spoken" offText="Silent" onChange={(v) => set({ proactive: v })} title="When silent, his lines are shown here but not spoken" />
        <button type="button" className="switch switch-more" aria-expanded={more} onClick={() => setMore(!more)}>
          <span className="switch-label">More</span>
          <span className="switch-state">{more ? "Hide" : "Lights, mic"}</span>
        </button>
      </div>
      {more && (
        <div className="call-switches call-more">
          <Switch label="Room lights" on={toggles.lights_sync} onText="Sync" offText="Off" onChange={(v) => set({ lights_sync: v })} title={lights.configured ? "Let the game drive the room lights" : "No bridge is paired, so scene changes are only logged"} />
          <Switch label="Freeze lights" on={toggles.lights_frozen} warn onText="Held" offText="Off" onChange={(v) => set({ lights_frozen: v })} title="Hold the room exactly as it is" />
          <Switch label="Open mic" on={a.open} onChange={(v) => void setOpenMic(v)} disabled={toggles.mic_muted || !cloud} title={cloud ? "Keep this device's microphone open instead of holding the button" : "The open mic needs the voice. Add a key in Setup."} />
          {!cloud && <Switch label="Read aloud" on={a.browserVoice} onChange={(v) => { enableSpeaker(); setBrowserVoice(v); }} title="Read his lines with this device's built-in voice while the cloud voice is off" />}
        </div>
      )}
      {a.error && <Notice tone={a.mic === "insecure" ? "amber" : "crimson"}>{a.error}{a.mic === "insecure" ? " Typed commands and the Mac's own microphone still work." : ""}</Notice>}
    </section>
  );
}
