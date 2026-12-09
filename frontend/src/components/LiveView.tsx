import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { useClipFlash, useStore } from "../lib/store";
import type { FeedStatus } from "../lib/types";
import { Tag } from "./ui";

const ZONES = ["Ocean Beach", "Little Cuba", "Southside", "Downtown", "VC Port", "Buckskin Swamp", "Lower Keys", "Ambrosia Town", "Kalaga Trailhead"];
const BANNERS: [string, string | null][] = [["None", null], ["Mission passed", "MISSION PASSED"], ["Wasted", "WASTED"], ["Busted", "BUSTED"], ["Card collected", "COLLECTIBLE CARD COLLECTED"], ["Job title", "ARMED ROBBERY"]];
const SOURCE: Record<string, string> = { capture_card: "HDMI capture", chiaki: "Remote Play", replay: "Replay file" };

const sourceWord = (f: FeedStatus) => (f.synthetic ? "Test picture" : SOURCE[f.source] ?? f.source);

function useMedia(query: string) {
  const [hit, setHit] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const m = window.matchMedia(query);
    const on = () => setHit(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, [query]);
  return hit;
}

function usePageVisible() {
  const [visible, setVisible] = useState(() => !document.hidden);
  useEffect(() => {
    const on = () => setVisible(!document.hidden);
    document.addEventListener("visibilitychange", on);
    return () => document.removeEventListener("visibilitychange", on);
  }, []);
  return visible;
}

function ClipStamp() {
  const stamp = useClipFlash();
  if (!stamp) return null;
  return (
    <div key={stamp.at} className="view-stamp stamp" role="status">
      <span>Clipped</span>
    </div>
  );
}

/** Test mode only: drive the built-in test picture by hand to rehearse every reaction without the console. */
function TestControls() {
  const mock = useStore((s) => s.state!.mock);
  const [cash, setCash] = useState("");
  const scene = (mock.scene ?? {}) as { wanted?: number; paused?: boolean; zone?: string; banner?: string | null };
  const set = (body: Record<string, unknown>) => void api.post("/api/dev/scene", body).catch(() => undefined);

  return (
    <aside id="test-controls" className="test" aria-label="Test picture controls">
      <div className="test-group" role="group" aria-label="Wanted stars">
        <span className="label">Stars</span>
        {[0, 1, 2, 3, 4, 5, 6].map((n) => (
          <button key={n} type="button" className="btn btn-sm test-star" aria-pressed={scene.wanted === n} onClick={() => set({ wanted: n })}>{n}</button>
        ))}
      </div>
      <button type="button" className="btn btn-sm" aria-pressed={!!scene.paused} onClick={() => set({ paused: !scene.paused })}>Pause menu</button>
      <label className="test-group">
        <span className="label">Zone</span>
        <select className="field" value={scene.zone ?? ""} onChange={(e) => set({ zone: e.target.value })}>
          {ZONES.map((z) => <option key={z}>{z}</option>)}
        </select>
      </label>
      <label className="test-group">
        <span className="label">Banner</span>
        <select className="field" value={scene.banner ?? ""} onChange={(e) => set({ banner: e.target.value || null })}>
          {BANNERS.map(([label, value]) => <option key={label} value={value ?? ""}>{label}</option>)}
        </select>
      </label>
      <form className="test-group" onSubmit={(e) => { e.preventDefault(); if (cash) set({ cash: Number(cash) }); }}>
        <label className="label" htmlFor="test-cash">Cash</label>
        <input id="test-cash" className="field" inputMode="numeric" value={cash} onChange={(e) => setCash(e.target.value.replace(/[^\d]/g, ""))} placeholder="7400" />
        <button type="submit" className="btn btn-sm" disabled={!cash}>Set</button>
      </form>
      <div className="test-group test-loop">
        <span className="test-mode">{mock.manual ? "Held by hand." : "The demo loop is running."}</span>
        {mock.manual && <button type="button" className="btn btn-sm" onClick={() => set({ auto: true })}>Resume demo loop</button>}
      </div>
    </aside>
  );
}

/** What the Chair is watching: the console picture, and where it comes from. Nothing is drawn over it. */
export function LiveView() {
  const feed = useStore((s) => s.state!.feed);
  const test = useStore((s) => s.state!.mock.synthetic);
  const visible = usePageVisible();
  const phone = useMedia("(max-width: 639px)");
  const [folded, setFolded] = useState(phone);
  const [controls, setControls] = useState(false);
  useEffect(() => setFolded(phone), [phone]);
  const show = !phone || !folded;

  return (
    <section className="panel view" aria-label="Eyes on you">
      {show && (
        <div className="view-frame">
          {feed.alive && visible
            ? <img src="/api/feed/mjpeg?w=960&fps=8" alt="The console picture the Chair is watching" />
            : <p className="view-off">{feed.alive ? "Paused while this tab is hidden." : feed.error || "No picture is arriving. Check the source in Setup."}</p>}
          <ClipStamp />
        </div>
      )}
      <div className="view-bar">
        <h2 className="label m-0">Eyes on you</h2>
        <Tag tone={!feed.alive ? "crimson" : feed.synthetic || feed.fallback_reason ? "amber" : "emerald"} title={feed.detail || undefined}>{feed.alive ? sourceWord(feed) : "No picture"}</Tag>
        <div className="view-btns">
          {test && <button type="button" className="btn btn-sm btn-quiet" aria-expanded={controls} aria-controls="test-controls" onClick={() => setControls(!controls)}>{controls ? "Hide test controls" : "Test controls"}</button>}
          {phone && <button type="button" className="btn btn-sm btn-quiet" aria-expanded={!folded} onClick={() => setFolded(!folded)}>{folded ? "Show picture" : "Hide picture"}</button>}
        </div>
      </div>
      {test && controls && <TestControls />}
    </section>
  );
}
