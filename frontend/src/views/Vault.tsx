import { useEffect, useState } from "react";
import { api, day } from "../lib/api";
import { useStore } from "../lib/store";
import type { Clip } from "../lib/types";
import { Empty, Notice, Region, useAction, useLoad } from "../components/ui";

const reasonLabel = (r: string) => (r.startsWith("auto:") ? `Auto, ${r.slice(5).replace(/_/g, " ")}` : r === "voice" ? "Clip that" : "Manual");
const length = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;

function Detail({ clip, onChanged, onDeleted }: { clip: Clip; onChanged: () => void; onDeleted: () => void }) {
  const [label, setLabel] = useState(clip.label);
  const [confirm, setConfirm] = useState(false);
  const { run, busy, error } = useAction();
  useEffect(() => { setLabel(clip.label); setConfirm(false); }, [clip.id, clip.label]);
  return (
    <div className="flex flex-col">
      <video key={clip.filename} controls playsInline preload="metadata" poster={clip.thumb ? `/media/clips/${clip.thumb}` : undefined} src={`/media/clips/${clip.filename}`} className="aspect-video w-full" />
      <form className="flex gap-1.5 border-b border-line p-3.5" onSubmit={(e) => { e.preventDefault(); void run("rename", () => api.patch(`/api/clips/${clip.id}`, { label })).then(onChanged); }}>
        <label htmlFor="clip-label" className="sr-only">Clip name</label>
        <input id="clip-label" className="field" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Name this clip" maxLength={80} />
        <button type="submit" className="btn" disabled={busy !== null || label === clip.label}>Rename</button>
      </form>
      <dl className="m-0 grid grid-cols-[6rem_1fr] gap-x-3 gap-y-1 border-b border-line px-3.5 py-3 text-sm">
        <dt className="label self-center">Saved</dt><dd className="data m-0">{day(clip.created_at)}</dd>
        <dt className="label self-center">Length</dt><dd className="data m-0">{length(clip.duration)}</dd>
        <dt className="label self-center">Trigger</dt><dd className="m-0">{reasonLabel(clip.reason)}</dd>
        <dt className="label self-center">Where</dt><dd className="m-0">{[clip.zone, clip.region].filter(Boolean).join(", ") || "Unknown"}</dd>
        {clip.transcript && <><dt className="label">Comms</dt><dd className="m-0 text-ink-2">{clip.transcript}</dd></>}
      </dl>
      <div className="flex items-center gap-2 p-3.5">
        <a className="btn" href={`/media/clips/${clip.filename}`} download>Download</a>
        {confirm
          ? <>
              <button type="button" className="btn btn-danger" disabled={busy !== null} onClick={() => void run("delete", () => api.del(`/api/clips/${clip.id}`)).then((ok) => ok && onDeleted())}>Confirm delete</button>
              <button type="button" className="btn btn-ghost" onClick={() => setConfirm(false)}>Keep</button>
            </>
          : <button type="button" className="btn" onClick={() => setConfirm(true)}>Delete</button>}
      </div>
      {error && <div className="px-3.5 pb-3.5"><Notice tone="crimson">{error}</Notice></div>}
    </div>
  );
}

export function Vault() {
  const version = useStore((s) => s.dataVersion);
  const clipper = useStore((s) => s.state!.clipper);
  const { data, error, loading, reload } = useLoad<{ clips: Clip[] }>(() => api.get("/api/clips"), [version]);
  const [selected, setSelected] = useState<number | null>(null);
  const clips = data?.clips ?? [];
  const current = clips.find((c) => c.id === selected) ?? null;

  return (
    <div className="grid min-h-0 flex-1 gap-px bg-line lg:grid-cols-[minmax(0,1fr)_26rem]">
      <Region title="Clip vault" aside={<span className="label data">{clips.length} clip{clips.length === 1 ? "" : "s"}</span>}>
        {error && <div className="p-3.5"><Notice tone="crimson">{error}</Notice></div>}
        {!clipper.available && <div className="p-3.5"><Notice tone="amber">Clips are off because ffmpeg is not installed on the Mac. Run ./start.sh again and it will tell you how to add it.</Notice></div>}
        {loading && !data && <Empty title="Opening the vault" />}
        {data && clips.length === 0 && (
          <Empty title="No clips yet">Say or type "clip that", press C on the deck, or let a mission finish. The last 60 seconds are saved here.</Empty>
        )}
        <ul className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(13.5rem,1fr))] p-0">
          {clips.map((c) => (
            <li key={c.id} className="border-b border-r border-line bg-surface">
              <button type="button" className={`block w-full text-left transition-colors duration-150 hover:bg-raised ${selected === c.id ? "bg-raised outline outline-1 -outline-offset-1 outline-ink-2" : ""}`} aria-pressed={selected === c.id} onClick={() => setSelected(c.id)}>
                <span className="relative block aspect-video bg-sunken">
                  {c.thumb && <img src={`/media/clips/${c.thumb}`} alt="" loading="lazy" className="h-full w-full object-cover" />}
                  <span className="data absolute bottom-1 right-1 bg-bg/85 px-1 text-xs">{length(c.duration)}</span>
                </span>
                <span className="block px-2.5 py-2">
                  <span className="block truncate text-sm font-medium">{c.label || "Untitled clip"}</span>
                  <span className="mt-0.5 flex flex-wrap items-center gap-x-2">
                    <span className={`label ${c.reason.startsWith("auto:") ? "text-steel" : "text-emerald"}`}>{reasonLabel(c.reason)}</span>
                    <span className="label">{c.zone || "Unknown zone"}</span>
                  </span>
                  <span className="label data mt-0.5 block">{day(c.created_at)}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </Region>
      <Region title={current ? current.label || "Untitled clip" : "Player"}>
        {current
          ? <Detail clip={current} onChanged={reload} onDeleted={() => { setSelected(null); reload(); }} />
          : <Empty title="Pick a clip">Choose a clip on the left to watch, rename, download or delete it.</Empty>}
      </Region>
    </div>
  );
}
