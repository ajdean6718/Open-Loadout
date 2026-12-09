import { useStore } from "../lib/store";
import type { AppState, Tone } from "../lib/types";
import { Glyph, Tag, type GlyphKind } from "./ui";

export type View = "deck" | "tracker" | "vault" | "setup";
const NAV: { id: View; label: string }[] = [
  { id: "deck", label: "On the line" },
  { id: "tracker", label: "Job board" },
  { id: "vault", label: "Highlight reel" },
  { id: "setup", label: "Setup" },
];

// "short" is the same word cut down for narrow headers.
type Status = { tone: Tone; glyph: GlyphKind; word: string; short?: string; title: string };

function pictureStatus(s: AppState): Status {
  const f = s.feed;
  if (!f.alive) return { tone: "crimson", glyph: "err", word: "No picture", short: "None", title: f.error || "No frames are arriving from the video source." };
  if (f.fallback_reason) return { tone: "amber", glyph: "warn", word: "Source down", short: "Down", title: `The chosen source '${f.configured}' is not available: ${f.fallback_reason}. Running on test frames, and everything else still works.` };
  if (f.synthetic) return { tone: "amber", glyph: "warn", word: "Test picture", short: "Test", title: "Built-in test frames. Switch source in Settings when the console is connected." };
  return { tone: "emerald", glyph: "ok", word: f.source === "replay" ? "Replay file" : `Live ${Math.round(f.fps ?? 0)} fps`, short: f.source === "replay" ? "Replay" : "Live", title: `${f.source} ${f.width}x${f.height}` };
}

function voiceStatus(s: AppState): Status {
  const a = s.agent;
  if (a.state === "live") return { tone: "emerald", glyph: "ok", word: a.fallback_used ? "Live, backup" : "Live", short: a.fallback_used ? "Backup" : "Live", title: `Gemini Live on ${a.model}` };
  if (a.state === "connecting" || a.state === "reconnecting") return { tone: "amber", glyph: "busy", word: "Connecting", title: a.error || `Opening a session on ${a.model}` };
  if (a.state === "error") return { tone: "crimson", glyph: "err", word: "Link failed", short: "Failed", title: a.error || "Could not reach Gemini Live." };
  return { tone: "plain", glyph: "off", word: "Text only", short: "Text", title: "No Gemini key saved. Typed commands and callouts still work. Add a key in Setup for the voice." };
}

function lightsStatus(s: AppState): Status {
  const l = s.lights;
  if (!l.configured) return { tone: "plain", glyph: "off", word: "Not paired", short: "Off", title: "No bridge paired. Scene changes are only logged, so you can see what the room would do." };
  const bad = l.adapters.find((a) => a.error);
  if (bad) return { tone: "crimson", glyph: "err", word: "Unreachable", short: "Down", title: String(bad.error) };
  if (l.frozen) return { tone: "amber", glyph: "warn", word: "Frozen", title: "Lights are frozen on the current scene." };
  if (!l.enabled) return { tone: "plain", glyph: "off", word: "Sync off", short: "Off", title: "The game is not driving the room lights." };
  return { tone: "emerald", glyph: "ok", word: l.label || "Synced", short: "Synced", title: `Scene: ${l.label || "none yet"}` };
}

function gpsStatus(s: AppState): Status {
  const { ocr, gps, map } = s.engines;
  if (ocr === "none") return { tone: "crimson", glyph: "err", word: "No reader", title: "No text reader is installed, so zone, cash and banners cannot be read." };
  if (gps === "locked") return { tone: "emerald", glyph: "ok", word: map === "synthetic" ? "Locked, test map" : "Locked", short: "Locked", title: `Minimap position fix. Text reader: ${ocr}.` };
  if (gps === "searching") return { tone: "amber", glyph: "busy", word: "Searching", title: `Looking for the minimap on the map. Zone names still work. Text reader: ${ocr}.` };
  return { tone: "amber", glyph: "warn", word: "Zone names", short: "By zone", title: `No map image yet, so position comes from the zone name. Add a map in Setup. Text reader: ${ocr}.` };
}

const TONE_TEXT: Record<Tone, string> = { emerald: "text-teal", amber: "text-amber", crimson: "text-heat", info: "text-ink", plain: "text-ink-2" };

/** Four link states. Each is a name, a shape and a word. */
export function StatusMarks({ className = "" }: { className?: string }) {
  const s = useStore((x) => x.state)!;
  const items: [string, string, Status][] = [
    ["Picture", "The console picture", pictureStatus(s)],
    ["Voice", "The Chair's voice", voiceStatus(s)],
    ["Lights", "Room lights", lightsStatus(s)],
    ["GPS", "Position on the map", gpsStatus(s)],
  ];
  return (
    <ul className={`marks ${className}`} aria-label="System status">
      {items.map(([name, long, st]) => (
        <li key={name} className="mark" title={`${long}. ${st.title}`}>
          <span className={TONE_TEXT[st.tone]}><Glyph kind={st.glyph} /></span>
          <span className="mark-text">
            <span className="mark-name">{name}</span>
            <span className="mark-word">
              <span className="mark-long">{st.word}</span>
              <span className="mark-short">{st.short ?? st.word}</span>
            </span>
          </span>
        </li>
      ))}
    </ul>
  );
}

export function TopBar({ view, onView, onSettings }: { view: View; onView: (v: View) => void; onSettings: () => void }) {
  const connected = useStore((s) => s.connected);
  return (
    <header className="bar">
      <div className="brand">
        <svg width="20" height="20" viewBox="0 0 32 32" aria-hidden="true">
          <path d="M6 20v-4a10 10 0 0 1 20 0v4" fill="none" stroke="currentColor" strokeWidth="3" />
          <rect x="3" y="17" width="6" height="9" fill="currentColor" />
          <rect x="23" y="17" width="6" height="9" fill="var(--color-pink)" />
        </svg>
        <span className="brand-name">OVERWATCH</span>
      </div>
      <nav aria-label="Screens" className="tabs">
        {NAV.map((n) => (
          <button key={n.id} type="button" className="tab" aria-current={view === n.id ? "page" : undefined} onClick={() => onView(n.id)}>
            {n.label}
          </button>
        ))}
      </nav>
      <div className="bar-end">
        {!connected && <Tag tone="crimson" glyph="err">Link down</Tag>}
        <StatusMarks className="bar-marks" />
        <button type="button" className="bar-btn" onClick={onSettings} aria-haspopup="dialog">Settings</button>
      </div>
    </header>
  );
}
