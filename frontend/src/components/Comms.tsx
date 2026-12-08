import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { api, clock } from "../lib/api";
import { audioSnapshot, audioSubscribe, enableSpeaker, setBrowserVoice, setOpenMic, setTalking } from "../lib/audio";
import { sendCommand, useStore } from "../lib/store";
import type { Tone } from "../lib/types";
import { Notice, Pill, Region, Toggle } from "./ui";

const EV_TONE: Record<string, string> = { crimson: "text-crimson", amber: "text-amber", emerald: "text-emerald", info: "text-steel", plain: "text-ink-2" };
const BARS = 28;

/** Level meter: left half is your mic, right half is the handler's voice. */
function Waveform() {
  const a = useSyncExternalStore(audioSubscribe, audioSnapshot);
  const [hist, setHist] = useState<{ m: number; v: number }[]>(() => Array.from({ length: BARS }, () => ({ m: 0, v: 0 })));
  useEffect(() => {
    setHist((h) => [...h.slice(1), { m: a.micLevel, v: a.voiceLevel }]);
  }, [a.micLevel, a.voiceLevel]);
  return (
    <div className="flex h-10 items-center gap-[3px]" role="img" aria-label={a.voiceLevel > 0.02 ? "Handler speaking" : a.micLevel > 0.02 ? "You are speaking" : "Channel quiet"}>
      {hist.map((h, i) => {
        const level = Math.max(h.m, h.v);
        const voice = h.v >= h.m && h.v > 0.01;
        return <span key={i} className={`w-[3px] flex-1 origin-center rounded-[1px] ${voice ? "bg-emerald" : level > 0.01 ? "bg-ink" : "bg-line-strong"}`} style={{ height: `${Math.max(6, Math.min(100, level * 100))}%` }} />;
      })}
    </div>
  );
}

export function Comms() {
  const transcript = useStore((s) => s.transcript);
  const events = useStore((s) => s.events);
  const comms = useStore((s) => s.state!.comms);
  const agent = useStore((s) => s.state!.agent);
  const paused = useStore((s) => s.state!.obs.paused);
  const micMuted = useStore((s) => s.state!.toggles.mic_muted);
  const a = useSyncExternalStore(audioSubscribe, audioSnapshot);
  const [text, setText] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const cloud = agent.state === "live";

  useEffect(() => {
    log.current?.scrollTo({ top: log.current.scrollHeight });
  }, [transcript]);

  // Keyboard: hold Space to talk, / to type, C to clip. Ignored while typing in a field.
  useEffect(() => {
    const typing = (e: KeyboardEvent) => e.target instanceof HTMLElement && /INPUT|TEXTAREA|SELECT/.test(e.target.tagName);
    const down = (e: KeyboardEvent) => {
      if (typing(e) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.code === "Space" && !e.repeat) {
        e.preventDefault();
        void setTalking(true);
      } else if (e.key === "/") {
        e.preventDefault();
        input.current?.focus();
      } else if (e.key.toLowerCase() === "c") {
        void api.post("/api/clips", { label: "" }).catch(() => undefined);
      }
    };
    const up = (e: KeyboardEvent) => {
      if (e.code === "Space" && !typing(e)) void setTalking(false);
    };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
    };
  }, []);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const t = text.trim();
    if (!t) return;
    enableSpeaker();
    sendCommand(t);
    setText("");
  };

  const micWord = a.mic === "live" ? (a.open ? "Open mic" : a.talking ? "Transmitting" : "Mic ready") : a.mic === "starting" ? "Starting mic" : "Mic off";
  const micTone: Tone = micMuted ? "amber" : a.open || a.talking ? "emerald" : "plain";
  const feedLog = events.slice(0, 14);

  return (
    <Region
      title="Live comms"
      aside={
        <div className="flex items-center gap-1.5">
          <Pill tone={cloud ? "emerald" : "plain"} glyph={cloud ? "ok" : "off"}>{cloud ? "Voice live" : "Typed only"}</Pill>
          <Pill tone={micTone} glyph={micMuted ? "warn" : undefined}>{micMuted ? "Mic muted" : micWord}</Pill>
        </div>
      }
    >
      <div className="flex h-full min-h-[26rem] flex-col lg:min-h-0">
        <div className="border-b border-line px-3.5 py-2">
          <Waveform />
          <div className="mt-2 flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              className={`btn ${a.talking ? "btn-primary" : ""}`}
              disabled={micMuted || !cloud}
              aria-pressed={a.talking}
              onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); void setTalking(true); }}
              onPointerUp={() => void setTalking(false)}
              onPointerCancel={() => void setTalking(false)}
              onKeyDown={(e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); void setTalking(true); } }}
              onKeyUp={(e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); void setTalking(false); } }}
              title={cloud ? "Hold to talk. Shortcut: hold Space." : "Voice needs a Gemini key. Type commands below."}
            >
              {a.talking ? "Transmitting" : "Hold to talk"}
            </button>
            <Toggle label="Open mic" on={a.open} onChange={(v) => void setOpenMic(v)} title="Keep the microphone open instead of holding the button" />
            {!cloud && <Toggle label="Read aloud" on={a.browserVoice} onChange={(v) => { enableSpeaker(); setBrowserVoice(v); }} title="Read callouts with this device's built-in voice while the cloud voice is offline" />}
          </div>
          {a.error && <div className="mt-2"><Notice tone={a.mic === "insecure" ? "amber" : "crimson"}>{a.error}{a.mic === "insecure" ? " Typed commands and the Mac's own microphone still work." : ""}</Notice></div>}
        </div>

        {comms.held.length > 0 && (
          <div className="border-b border-line bg-sunken">
            <div className="flex items-center justify-between px-3.5 pt-2">
              <span className="label">{paused ? "Debrief: held while you played" : "Held for a quiet moment"}</span>
              <span className="label data">{comms.held.length}</span>
            </div>
            <ul className="m-0 list-none p-0">
              {comms.held.slice(0, paused ? 6 : 2).map((h) => (
                <li key={h.id} className="flex items-start gap-2 px-3.5 py-1.5 text-sm">
                  <span className={`label mt-0.5 w-14 flex-none ${h.priority === "advisory" ? "text-amber" : ""}`}>{h.priority === "advisory" ? "Advisory" : "Optional"}</span>
                  <span className={paused ? "text-ink" : "text-ink-2"}>{h.text}</span>
                  <button type="button" className="btn btn-sm btn-ghost ml-auto flex-none" onClick={() => void api.del(`/api/comms/${h.id}`)} aria-label={`Dismiss: ${h.text}`}>Drop</button>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div ref={log} className="min-h-0 flex-1 overflow-y-auto px-3.5 py-2" aria-label="Transcript" role="log">
          {transcript.length === 0 ? (
            <p className="m-0 text-sm text-ink-2">Quiet channel. Try typing <span className="data text-ink">sitrep</span>, <span className="data text-ink">what's nearby</span> or <span className="data text-ink">clip that</span>.</p>
          ) : (
            <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
              {transcript.slice(-40).map((t) => (
                <li key={t.id} className="grid grid-cols-[4.75rem_1fr] gap-2 text-sm">
                  <span className="label mt-0.5 data">{clock(t.at)}</span>
                  <span className={t.role === "handler" ? "text-ink" : "text-ink-2"}>
                    <span className={`label mr-2 ${t.role === "handler" ? "text-emerald" : ""}`}>{t.role === "handler" ? "Chair" : "You"}</span>
                    {t.text}
                    {!t.final && <span className="pulse data"> _</span>}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <form onSubmit={submit} className="flex gap-1.5 border-t border-line px-3.5 py-2">
          <label htmlFor="cmd" className="sr-only">Command</label>
          <input id="cmd" ref={input} className="field" value={text} onChange={(e) => setText(e.target.value)} placeholder="Type a command, or press / to focus" autoComplete="off" enterKeyHint="send" />
          <button type="submit" className="btn" disabled={!text.trim()}>Send</button>
        </form>

        <div className="max-h-[32%] min-h-[6rem] overflow-y-auto border-t border-line">
          <div className="sticky top-0 flex items-center justify-between bg-raised px-3.5 py-1.5">
            <span className="label text-ink-2">Proactive feed</span>
            <span className="label">{comms.pinned.length} pinned</span>
          </div>
          {feedLog.length === 0 ? (
            <p className="m-0 px-3.5 py-2 text-sm text-ink-2">No alerts yet. Heat, cash, nearby pickups and clips show up here.</p>
          ) : (
            <ul className="m-0 list-none p-0">
              {feedLog.map((e) => (
                <li key={e.id} className="grid grid-cols-[4.75rem_4.5rem_1fr] items-baseline gap-2 border-t border-line px-3.5 py-1.5 text-sm first:border-t-0">
                  <span className="label data">{clock(e.at)}</span>
                  <span className={`label ${EV_TONE[e.tone] ?? ""}`}>{e.kind}</span>
                  <span className="text-ink-2">{e.text}{e.spoken === false && <span className="label ml-2">shown only</span>}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </Region>
  );
}
