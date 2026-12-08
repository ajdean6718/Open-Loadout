import { useState } from "react";
import { api } from "../lib/api";
import { useStore } from "../lib/store";

const ZONES = ["Ocean Beach", "Little Cuba", "Southside", "Downtown", "VC Port", "Buckskin Swamp", "Lower Keys", "Ambrosia Town", "Kalaga Trailhead"];
const BANNERS: [string, string | null][] = [["None", null], ["Mission passed", "MISSION PASSED"], ["Wasted", "WASTED"], ["Busted", "BUSTED"], ["Card collected", "COLLECTIBLE CARD COLLECTED"], ["Job title", "ARMED ROBBERY"]];

/** Mock mode controls: drive the fake HUD by hand to rehearse every reaction without the console. */
export function MockBar() {
  const mock = useStore((s) => s.state!.mock);
  const [open, setOpen] = useState(false);
  const [cash, setCash] = useState("");
  if (!mock.synthetic) return null;
  const scene = (mock.scene ?? {}) as { wanted?: number; paused?: boolean; zone?: string; banner?: string | null };
  const set = (body: Record<string, unknown>) => void api.post("/api/dev/scene", body);

  return (
    <aside aria-label="Mock feed controls" className="border-t border-amber/40 bg-surface">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-3.5 py-1.5">
        <span className="label text-amber">Mock feed</span>
        <span className="label">{mock.manual ? "Manual hold" : "Demo loop running"}</span>
        <button type="button" className="btn btn-sm" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Hide controls" : "Show controls"}</button>
        {mock.manual && <button type="button" className="btn btn-sm" onClick={() => set({ auto: true })}>Resume demo loop</button>}
        {open && (
          <>
            <div className="flex items-center gap-1" role="group" aria-label="Wanted stars">
              <span className="label">Stars</span>
              {[0, 1, 2, 3, 4, 5, 6].map((n) => (
                <button key={n} type="button" className="btn btn-sm min-w-7 px-1.5" aria-pressed={scene.wanted === n} onClick={() => set({ wanted: n })}>{n}</button>
              ))}
            </div>
            <button type="button" className="btn btn-sm" aria-pressed={!!scene.paused} onClick={() => set({ paused: !scene.paused })}>Pause menu</button>
            <label className="flex items-center gap-1.5">
              <span className="label">Zone</span>
              <select className="field w-auto" value={scene.zone ?? ""} onChange={(e) => set({ zone: e.target.value })}>
                {ZONES.map((z) => <option key={z}>{z}</option>)}
              </select>
            </label>
            <label className="flex items-center gap-1.5">
              <span className="label">Banner</span>
              <select className="field w-auto" value={scene.banner ?? ""} onChange={(e) => set({ banner: e.target.value || null })}>
                {BANNERS.map(([label, value]) => <option key={label} value={value ?? ""}>{label}</option>)}
              </select>
            </label>
            <form className="flex items-center gap-1.5" onSubmit={(e) => { e.preventDefault(); if (cash) set({ cash: Number(cash) }); }}>
              <label className="label" htmlFor="mock-cash">Cash</label>
              <input id="mock-cash" className="field w-24" inputMode="numeric" value={cash} onChange={(e) => setCash(e.target.value.replace(/[^\d]/g, ""))} placeholder="7400" />
              <button type="submit" className="btn btn-sm" disabled={!cash}>Set</button>
            </form>
          </>
        )}
      </div>
      {open && <img src="/api/feed/mjpeg?w=640&fps=5" alt="The mock game picture the watcher is reading" className="block max-h-56 w-full border-t border-line bg-sunken object-contain object-left" />}
    </aside>
  );
}
