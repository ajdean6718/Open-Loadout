import { useRef, useState } from "react";
import { api } from "../lib/api";
import { useStore } from "../lib/store";
import { Notice, Pill, useAction, useLoad } from "./ui";

interface Sources {
  current: { source: string; configured: string; fallback_reason: string | null; alive: boolean };
  capture_devices: { index: number; name: string }[];
  chiaki_window: { owner: string; title: string; width: number; height: number } | null;
  replay_file: string | null;
}

const OPTIONS = [
  { id: "capture_card", name: "HDMI capture card", blurb: "Best picture and lowest delay. PS5 HDMI into a USB capture card on the Mac. Turn off HDCP on the PS5 first." },
  { id: "chiaki", name: "Remote Play window (chiaki-ng)", blurb: "No extra hardware. Reads the chiaki-ng window on the Mac. Needs Screen Recording permission." },
  { id: "replay", name: "Mock / replay", blurb: "Synthetic test frames, or a recording you upload. Use this to rehearse without the console." },
] as const;

export function SourcePicker({ compact = false }: { compact?: boolean }) {
  const feed = useStore((s) => s.state!.feed);
  const sources = useLoad<Sources>(() => api.get("/api/feed/sources"), [feed.source, feed.configured]);
  const [device, setDevice] = useState<number | null>(null);
  const [probe, setProbe] = useState<{ source: string; ok: boolean; error: string | null } | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const { run, busy, error } = useAction();
  const use = (source: string, extra: Record<string, unknown> = {}) => run(source, () => api.post("/api/feed/source", { video_source: source, ...extra }));

  return (
    <div className="flex flex-col">
      {feed.fallback_reason && <div className="p-3.5 pb-0"><Notice tone="amber">The chosen source is not available right now ({feed.fallback_reason}), so the app is running on test frames. Everything else still works.</Notice></div>}
      {error && <div className="p-3.5 pb-0"><Notice tone="crimson">{error}</Notice></div>}
      <ul className="m-0 list-none p-0">
        {OPTIONS.map((o) => {
          const chosen = feed.configured === o.id;
          const running = feed.source === o.id && !feed.fallback_reason;
          return (
            <li key={o.id} className="border-b border-line px-3.5 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm font-semibold">{o.name}</span>
                {running ? <Pill tone="emerald">In use</Pill> : chosen ? <Pill tone="amber">Chosen, not available</Pill> : null}
                <span className="ml-auto flex gap-1.5">
                  <button type="button" className="btn btn-sm" disabled={busy !== null} onClick={() => void run("probe", async () => setProbe(await api.post("/api/feed/probe", { video_source: o.id })))}>Test</button>
                  <button type="button" className={`btn btn-sm ${running ? "" : "btn-primary"}`} disabled={busy !== null || running}
                    onClick={() => void use(o.id, o.id === "capture_card" && device != null ? { capture_device_index: device } : o.id === "replay" ? { replay_file: "" } : {})}>
                    {busy === o.id ? "Switching" : running ? "Active" : "Use this"}
                  </button>
                </span>
              </div>
              {!compact && <p className="m-0 mt-1 max-w-[62ch] text-sm text-ink-2">{o.blurb}</p>}
              {probe?.source === o.id && <p className={`m-0 mt-1 text-sm ${probe.ok ? "text-emerald" : "text-amber"}`} role="status">{probe.ok ? "Test passed: this source is sending a picture." : `Test failed: ${probe.error}`}</p>}
              {o.id === "capture_card" && (
                <label className="mt-2 flex max-w-sm items-center gap-2">
                  <span className="label flex-none">Device</span>
                  <select className="field" value={device ?? ""} onChange={(e) => setDevice(e.target.value === "" ? null : Number(e.target.value))}>
                    <option value="">{sources.loading ? "Looking for devices" : sources.data?.capture_devices.length ? "Default device" : "No video device found"}</option>
                    {sources.data?.capture_devices.map((d) => <option key={d.index} value={d.index}>{d.index}: {d.name}</option>)}
                  </select>
                </label>
              )}
              {o.id === "chiaki" && !compact && (
                <p className="label m-0 mt-2">{sources.data?.chiaki_window ? `Window found: ${sources.data.chiaki_window.owner} ${sources.data.chiaki_window.width}x${sources.data.chiaki_window.height}` : "No chiaki-ng window open on the Mac right now"}</p>
              )}
              {o.id === "replay" && (
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <button type="button" className="btn btn-sm" disabled={busy !== null} onClick={() => file.current?.click()}>{busy === "upload" ? "Uploading" : "Upload a recording"}</button>
                  <input ref={file} type="file" accept="video/mp4,video/quicktime,.mp4,.mov,.mkv,.m4v" className="sr-only" tabIndex={-1} aria-label="Recording to replay"
                    onChange={(e) => { const f = e.target.files?.[0]; if (f) { const form = new FormData(); form.append("file", f); void run("upload", () => api.upload("/api/feed/replay-upload", form)); } e.target.value = ""; }} />
                  <span className="label">{sources.data?.replay_file ? `Playing: ${sources.data.replay_file.split("/").pop()}` : "Playing: synthetic test frames"}</span>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
