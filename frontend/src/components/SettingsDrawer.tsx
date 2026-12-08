import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { useStore } from "../lib/store";
import { SourcePicker } from "./SourcePicker";
import { Notice, useAction, useLoad } from "./ui";

type Settings = Record<string, string | number | boolean | null>;
const CLIP_EVENTS = [["mission_passed", "Mission passed"], ["wasted", "Wasted"], ["busted", "Busted"], ["collectible", "Collectible found"], ["stunt_jump", "Stunt jump"]] as const;

export function SettingsDrawer({ onClose, onSetup }: { onClose: () => void; onSetup: () => void }) {
  const version = useStore((s) => s.state!.version);
  const { data, reload } = useLoad<Settings>(() => api.get("/api/settings"), []);
  const [draft, setDraft] = useState<Settings>({});
  const panel = useRef<HTMLDivElement>(null);
  const { run, busy, error } = useAction();
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    panel.current?.focus();
    const key = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", key);
    return () => { window.removeEventListener("keydown", key); prev?.focus(); };
  }, [onClose]);

  if (!data) return null;
  const value = (k: string) => (k in draft ? draft[k] : data[k]);
  const set = (k: string, v: string | number | boolean) => { setDraft({ ...draft, [k]: v }); setSaved(false); };
  const events = String(value("auto_clip_events") ?? "").split(",").map((e) => e.trim()).filter(Boolean);
  const dirty = Object.keys(draft).length > 0;
  const save = () => run("save", async () => { await api.put("/api/settings", draft); setDraft({}); setSaved(true); reload(); });
  const text = (k: string, label: string, placeholder = "", type = "text") => (
    <label className="flex flex-col gap-1">
      <span className="label">{label}</span>
      <input className="field" type={type} value={String(value(k) ?? "")} placeholder={placeholder} onChange={(e) => set(k, e.target.value)} autoComplete="off" />
    </label>
  );

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-bg/70" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={panel} role="dialog" aria-modal="true" aria-label="Settings" tabIndex={-1} className="rise flex h-full w-full max-w-[30rem] flex-col border-l border-line-strong bg-surface shadow-drawer outline-none">
        <header className="region-head">
          <h2 className="label m-0 text-ink-2">Settings</h2>
          <button type="button" className="btn btn-sm" onClick={onClose}>Close</button>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="label bg-raised px-3.5 py-1.5 text-ink-2">Video source</div>
          <SourcePicker compact />

          <div className="label bg-raised px-3.5 py-1.5 text-ink-2">Handler</div>
          <div className="grid gap-3 border-b border-line p-3.5">
            {text("gemini_live_model", "Live model", "gemini-4-live")}
            <p className="label m-0 -mt-2">Falls back to {String(data.gemini_live_fallback_model)} if the main model is not available to your key.</p>
            {text("gemini_voice", "Voice name (optional)", "Leave empty for the default voice")}
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="h-4 w-4 accent-[var(--color-emerald)]" checked={!!value("proactive_video")} onChange={(e) => set("proactive_video", e.target.checked)} />
              Let the handler react to what it sees on its own (proactive video)
            </label>
            {text("cash_warning_threshold", "Warn when unbanked cash reaches", "5000", "number")}
          </div>

          <div className="label bg-raised px-3.5 py-1.5 text-ink-2">Automatic clips</div>
          <fieldset className="m-0 grid grid-cols-2 gap-2 border-0 border-b border-line p-3.5">
            <legend className="sr-only">Save a clip automatically when</legend>
            {CLIP_EVENTS.map(([id, label]) => (
              <label key={id} className="flex items-center gap-2 text-sm">
                <input type="checkbox" className="h-4 w-4 accent-[var(--color-emerald)]" checked={events.includes(id)} onChange={(e) => set("auto_clip_events", (e.target.checked ? [...events, id] : events.filter((x) => x !== id)).join(","))} />
                {label}
              </label>
            ))}
          </fieldset>

          <div className="label bg-raised px-3.5 py-1.5 text-ink-2">Reading the screen</div>
          <div className="grid gap-3 border-b border-line p-3.5">
            <label className="flex flex-col gap-1">
              <span className="label">Text reader</span>
              <select className="field" value={String(value("ocr_engine") ?? "auto")} onChange={(e) => set("ocr_engine", e.target.value)}>
                <option value="auto">Automatic (Apple Vision on a Mac)</option>
                <option value="apple">Apple Vision</option>
                <option value="tesseract">Tesseract</option>
                <option value="easyocr">EasyOCR</option>
                <option value="none">Off</option>
              </select>
            </label>
          </div>

          <div className="label bg-raised px-3.5 py-1.5 text-ink-2">Home Assistant (optional)</div>
          <div className="grid gap-3 border-b border-line p-3.5">
            {text("ha_url", "Address", "http://homeassistant.local:8123")}
            <label className="flex flex-col gap-1">
              <span className="label">Long-lived access token {data.ha_token_set ? "(saved)" : ""}</span>
              <input className="field" type="password" value={String(draft.ha_token ?? "")} placeholder={data.ha_token_set ? "Saved. Paste a new one to replace it." : "Paste a token"} onChange={(e) => set("ha_token", e.target.value)} autoComplete="off" />
            </label>
            {text("ha_scene_prefix", "Scene name prefix", "scene.overwatch_")}
          </div>

          <div className="grid gap-2 p-3.5 text-sm text-ink-2">
            <p className="m-0">Hue pairing, HUD calibration and the Gemini key live in the Setup wizard.</p>
            <button type="button" className="btn justify-self-start" onClick={onSetup}>Open Setup</button>
            <p className="label m-0 mt-2">OVERWATCH {version}. Runs on your Mac. Keys stay in its data folder.</p>
          </div>
        </div>
        <footer className="flex items-center gap-2 border-t border-line bg-raised px-3.5 py-2.5">
          <button type="button" className="btn btn-primary" disabled={!dirty || busy !== null} onClick={() => void save()}>{busy ? "Saving" : "Save changes"}</button>
          {dirty && <button type="button" className="btn btn-ghost" onClick={() => setDraft({})}>Discard</button>}
          {saved && <span className="label text-emerald" role="status">Saved</span>}
        </footer>
        {error && <div className="p-3.5 pt-0"><Notice tone="crimson">{error}</Notice></div>}
      </div>
    </div>
  );
}
