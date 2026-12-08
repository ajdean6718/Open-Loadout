import { api } from "../lib/api";
import { useStore } from "../lib/store";
import type { AppState, Tone, Toggles } from "../lib/types";
import { Glyph, Pill, Toggle, type GlyphKind } from "./ui";

export type View = "deck" | "tracker" | "vault" | "setup";
const NAV: { id: View; label: string }[] = [
  { id: "deck", label: "Deck" },
  { id: "tracker", label: "Tracker" },
  { id: "vault", label: "Vault" },
  { id: "setup", label: "Setup" },
];

type Status = { tone: Tone; glyph: GlyphKind; word: string; title: string };

function feedStatus(s: AppState): Status {
  const f = s.feed;
  if (!f.alive) return { tone: "crimson", glyph: "err", word: "No picture", title: f.error || "No frames are arriving from the video source." };
  if (f.fallback_reason) return { tone: "amber", glyph: "warn", word: "Replay fallback", title: `Configured source '${f.configured}' is not available: ${f.fallback_reason}` };
  if (f.synthetic) return { tone: "amber", glyph: "warn", word: "Mock frames", title: "Synthetic test frames. Switch source in Settings when the console is connected." };
  return { tone: "emerald", glyph: "ok", word: f.source === "replay" ? "Replay file" : `Live ${Math.round(f.fps ?? 0)} fps`, title: `${f.source} ${f.width}x${f.height}` };
}

function commsStatus(s: AppState): Status {
  const a = s.agent;
  if (a.state === "live") return { tone: "emerald", glyph: "ok", word: a.fallback_used ? "Live, fallback model" : "Live", title: `Gemini Live on ${a.model}` };
  if (a.state === "connecting" || a.state === "reconnecting") return { tone: "amber", glyph: "busy", word: "Connecting", title: a.error || `Opening a session on ${a.model}` };
  if (a.state === "error") return { tone: "crimson", glyph: "err", word: "Link failed", title: a.error || "Could not reach Gemini Live." };
  return { tone: "plain", glyph: "off", word: "Local only", title: "No Gemini key saved. Typed commands and callouts still work. Add a key in Setup for the voice." };
}

function hueStatus(s: AppState): Status {
  const l = s.lights;
  if (!l.configured) return { tone: "plain", glyph: "off", word: "Log only", title: "No bridge paired. Scene changes are logged here so you can see what the room would do." };
  const bad = l.adapters.find((a) => a.error);
  if (bad) return { tone: "crimson", glyph: "err", word: "Unreachable", title: String(bad.error) };
  if (l.frozen) return { tone: "amber", glyph: "warn", word: "Frozen", title: "Lights are frozen on the current scene." };
  return { tone: "emerald", glyph: "ok", word: l.label || "Synced", title: `Scene: ${l.label || "none yet"}` };
}

function gpsStatus(s: AppState): Status {
  const { ocr, gps, map } = s.engines;
  if (ocr === "none") return { tone: "crimson", glyph: "err", word: "OCR missing", title: "No text reader is installed, so zone, cash and banners cannot be read." };
  if (gps === "locked") return { tone: "emerald", glyph: "ok", word: map === "synthetic" ? "GPS lock, test map" : "GPS lock", title: `Minimap position fix. OCR engine: ${ocr}.` };
  if (gps === "searching") return { tone: "amber", glyph: "busy", word: "GPS searching", title: `Looking for the minimap on the map. Zone names still work. OCR engine: ${ocr}.` };
  return { tone: "amber", glyph: "warn", word: "Zone names only", title: `No map image yet, so position comes from the zone name. Add a map in Setup. OCR engine: ${ocr}.` };
}

/** Telemetry strip: four link states in hairline-separated cells, each a name, a shape and a word. */
export function StatusStrip() {
  const s = useStore((x) => x.state)!;
  const items: [string, string, Status][] = [["PS5 feed", "Feed", feedStatus(s)], ["Gemini Live comms", "Comms", commsStatus(s)], ["Hue bridge", "Hue", hueStatus(s)], ["GPS / OCR engine", "GPS", gpsStatus(s)]];
  const color: Record<Tone, string> = { emerald: "text-emerald", amber: "text-amber", crimson: "text-crimson", info: "text-steel", plain: "text-ink-2" };
  return (
    <ul className="m-0 grid list-none grid-cols-2 gap-px bg-line p-0 lg:grid-cols-4" aria-label="System status">
      {items.map(([name, short, st]) => (
        <li key={name} className="flex min-w-0 items-center gap-2 bg-surface px-3.5 py-1.5" title={st.title}>
          <span className="label flex-none max-sm:hidden">{name}</span>
          <span className="label flex-none sm:hidden" aria-label={name}>{short}</span>
          <span className={`flex min-w-0 items-center gap-1.5 ${color[st.tone]}`}>
            <Glyph kind={st.glyph} />
            <span className="data truncate text-xs font-medium uppercase tracking-wider">{st.word}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

export function TopBar({ view, onView, onSettings }: { view: View; onView: (v: View) => void; onSettings: () => void }) {
  const toggles = useStore((s) => s.state!.toggles);
  const connected = useStore((s) => s.connected);
  const clipper = useStore((s) => s.state!.clipper);
  const set = (patch: Partial<Toggles>) => void api.post("/api/toggles", patch);
  const clipReady = clipper.running && clipper.buffered_seconds >= 4;

  return (
    <header className="border-b border-line bg-raised">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-3.5 py-2">
        <div className="flex items-center gap-2">
          <svg width="18" height="18" viewBox="0 0 32 32" aria-hidden="true">
            <path d="M5 22L16 9l11 13" fill="none" stroke="var(--color-emerald)" strokeWidth="3" strokeLinecap="square" />
            <rect x="14" y="21" width="4" height="4" fill="currentColor" />
          </svg>
          <span className="data text-sm font-semibold tracking-[0.22em]">OVERWATCH</span>
        </div>
        <nav aria-label="Views" className="flex gap-1">
          {NAV.map((n) => (
            <button key={n.id} type="button" className={`btn btn-sm ${view === n.id ? "" : "btn-ghost text-ink-2"}`} aria-current={view === n.id ? "page" : undefined} aria-pressed={view === n.id} onClick={() => onView(n.id)}>
              {n.label}
            </button>
          ))}
        </nav>
        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          {!connected && <Pill tone="crimson" glyph="err">Link down</Pill>}
          <Toggle label="Mic" on={!toggles.mic_muted} onText="On" offText="Muted" onChange={(v) => set({ mic_muted: !v })} title="Mute every microphone feeding the handler" />
          <Toggle label="Callouts" on={toggles.proactive} onText="On" offText="Silent" onChange={(v) => set({ proactive: v })} title="When silent, callouts are shown on the deck but not spoken" />
          <Toggle label="Lights" on={toggles.lights_sync} onText="Sync" offText="Off" onChange={(v) => set({ lights_sync: v })} title="Let game state drive the room lights" />
          <Toggle label="Freeze" on={toggles.lights_frozen} warn onText="Held" offText="Off" onChange={(v) => set({ lights_frozen: v })} title="Master mute for lights: hold the room exactly as it is" />
          <button type="button" className="btn btn-sm btn-primary" disabled={!clipReady} title={clipReady ? "Save the last 60 seconds to the Vault (shortcut: C)" : clipper.error || "The clip buffer is still filling"} onClick={() => void api.post("/api/clips", { label: "" }).catch(() => undefined)}>
            Clip last 60s
          </button>
          <button type="button" className="btn btn-sm" onClick={onSettings} aria-haspopup="dialog">
            Settings
          </button>
        </div>
      </div>
      <div className="border-t border-line"><StatusStrip /></div>
    </header>
  );
}
