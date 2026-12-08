import { useEffect, useRef, useState } from "react";
import type { RoiBox } from "../lib/types";

export const ROI_META: Record<string, { label: string; help: string; color: string }> = {
  minimap: { label: "Minimap", help: "The round or square map in a corner", color: "var(--color-steel)" },
  wanted: { label: "Wanted stars", help: "The row of stars", color: "var(--color-crimson)" },
  zone: { label: "Street / zone name", help: "Where the area name appears", color: "var(--color-emerald)" },
  banner: { label: "Notification banner", help: "Mission passed, wasted, pickups", color: "var(--color-amber)" },
  cash: { label: "Cash", help: "The money counter", color: "var(--color-ink)" },
  pause: { label: "Pause menu tabs", help: "The tab row of the pause menu", color: "var(--color-ink-2)" },
};

type Drag = { key: string; mode: "move" | "resize"; startX: number; startY: number; box: RoiBox };
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const HANDLE = "absolute -bottom-2 -right-2 grid h-6 w-6 cursor-nwse-resize place-items-center touch-none";

/** Drag a box to move it, drag its corner to resize. Arrow keys nudge, Shift plus arrows resize. */
export function RoiEditor({ rois, onChange, active, onActive }: { rois: Record<string, RoiBox>; onChange: (next: Record<string, RoiBox>) => void; active: string; onActive: (k: string) => void }) {
  const stage = useRef<HTMLDivElement>(null);
  const drag = useRef<Drag | null>(null);
  const [tick, setTick] = useState(0);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    const t = setInterval(() => setTick((n) => n + 1), 1200);
    return () => clearInterval(t);
  }, []);

  const update = (key: string, box: RoiBox) => {
    const w = clamp(box.w, 0.02, 1);
    const h = clamp(box.h, 0.02, 1);
    onChange({ ...rois, [key]: { x: clamp(box.x, 0, 1 - w), y: clamp(box.y, 0, 1 - h), w, h } });
  };

  const begin = (e: React.PointerEvent, key: string, mode: Drag["mode"]) => {
    e.preventDefault();
    e.stopPropagation();
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    drag.current = { key, mode, startX: e.clientX, startY: e.clientY, box: rois[key] };
    onActive(key);
  };
  const move = (e: React.PointerEvent) => {
    const d = drag.current;
    const rect = stage.current?.getBoundingClientRect();
    if (!d || !rect) return;
    const dx = (e.clientX - d.startX) / rect.width;
    const dy = (e.clientY - d.startY) / rect.height;
    update(d.key, d.mode === "move" ? { ...d.box, x: d.box.x + dx, y: d.box.y + dy } : { ...d.box, w: d.box.w + dx, h: d.box.h + dy });
  };
  const end = () => {
    drag.current = null;
  };
  const nudge = (e: React.KeyboardEvent, key: string) => {
    const step = e.altKey ? 0.001 : 0.005;
    const dir: Record<string, [number, number]> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    const d = dir[e.key];
    if (!d) return;
    e.preventDefault();
    const b = rois[key];
    update(key, e.shiftKey ? { ...b, w: b.w + d[0], h: b.h + d[1] } : { ...b, x: b.x + d[0], y: b.y + d[1] });
  };

  return (
    <div ref={stage} className="relative aspect-video w-full select-none overflow-hidden border border-line-strong bg-sunken" onPointerMove={move} onPointerUp={end} onPointerCancel={end}>
      <img src={`/api/feed/frame.jpg?w=1280&t=${tick}`} alt="Current picture from the video source" draggable={false} onLoad={() => setLoaded(true)} className="absolute inset-0 h-full w-full object-fill" />
      {!loaded && <div className="absolute inset-0 grid place-items-center"><span className="label">Waiting for a picture</span></div>}
      {Object.entries(rois).map(([key, box]) => {
        const meta = ROI_META[key];
        if (!meta) return null;
        const on = key === active;
        return (
          <div
            key={key}
            role="group"
            tabIndex={0}
            aria-label={`${meta.label} region. Arrow keys move it, Shift plus arrow keys resize it.`}
            onPointerDown={(e) => begin(e, key, "move")}
            onKeyDown={(e) => nudge(e, key)}
            onFocus={() => onActive(key)}
            className="absolute cursor-move touch-none"
            style={{ left: `${box.x * 100}%`, top: `${box.y * 100}%`, width: `${box.w * 100}%`, height: `${box.h * 100}%`, border: `${on ? 2 : 1}px solid ${meta.color}`, background: on ? "color-mix(in srgb, currentColor 14%, transparent)" : "transparent", color: meta.color, zIndex: on ? 3 : 1 }}
          >
            <span className={`data absolute left-0 top-0 whitespace-nowrap bg-bg/90 px-1 text-[11px] font-medium uppercase tracking-wider ${box.y < 0.06 ? "" : "-translate-y-full"}`}>{meta.label}</span>
            <span className={HANDLE} onPointerDown={(e) => begin(e, key, "resize")} aria-hidden="true">
              <span className="block h-2.5 w-2.5" style={{ background: meta.color }} />
            </span>
          </div>
        );
      })}
    </div>
  );
}
