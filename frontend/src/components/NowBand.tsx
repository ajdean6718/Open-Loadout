import { useEffect, useState } from "react";
import { money } from "../lib/api";
import { useStore } from "../lib/store";
import type { Tone } from "../lib/types";
import { Pill } from "./ui";

const TONE_TEXT: Record<Tone, string> = { emerald: "text-emerald", amber: "text-amber", crimson: "text-crimson", info: "text-ink", plain: "text-ink" };

function Star({ lit }: { lit: boolean }) {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true" className={lit ? "text-crimson" : "text-line-strong"}>
      <path d="M12 2.5l2.9 6.2 6.6.8-4.9 4.6 1.3 6.6L12 17.4l-5.9 3.3 1.3-6.6-4.9-4.6 6.6-.8z" fill={lit ? "currentColor" : "none"} stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
    </svg>
  );
}

function ClipStamp() {
  const stamp = useStore((s) => s.clipStamp);
  const [shown, setShown] = useState<number | null>(null);
  useEffect(() => {
    if (!stamp) return;
    setShown(stamp.at);
    const t = setTimeout(() => setShown(null), 2600);
    return () => clearTimeout(t);
  }, [stamp]);
  if (!stamp || shown !== stamp.at) return null;
  return (
    <div key={stamp.at} className="stamp pointer-events-none absolute inset-0 grid place-items-center bg-surface/85" role="status">
      <span className="data border-2 border-emerald px-3 py-1 text-xl font-semibold tracking-[0.3em] text-emerald">CLIPPED</span>
    </div>
  );
}

export function NowBand() {
  const s = useStore((x) => x.state)!;
  const connected = useStore((x) => x.connected);
  const { obs, comms, profile, clipper, feed } = s;
  const heat = obs.wanted_level > 0 && feed.alive;

  let tag = "Now";
  let line = "CHANNEL CLEAR";
  let tone: Tone = "emerald";
  let sub = "Nothing needs your attention. I will speak up when something does.";
  if (!connected) {
    [tag, line, tone, sub] = ["Link", "LINK DOWN", "crimson", "Lost contact with the Mac. Reconnecting."];
  } else if (!feed.alive) {
    [tag, line, tone, sub] = ["Feed", "NO PICTURE", "amber", feed.error || "Waiting for the console picture. Lights return to normal while the feed is down."];
  } else if (comms.now) {
    const p = comms.now.priority;
    tag = p === "priority" ? "Now, urgent" : p === "advisory" ? "Now, advisory" : p === "offer" ? "Now, optional" : "Handler";
    line = comms.now.text;
    tone = p === "priority" ? "crimson" : p === "advisory" ? "amber" : "info";
    sub = comms.now.spoken === false ? "Shown only, not spoken." : "";
  } else if (obs.paused) {
    [tag, line, tone] = ["Paused", "GAME PAUSED", "info"];
    sub = comms.held.length ? `${comms.held.length} held for you. See the debrief list in Comms.` : "Nothing held.";
  } else if (heat) {
    [tag, line, tone, sub] = ["Heat", "STAY ON IT", "crimson", "Tips are held until you are clean."];
  }
  const isReadout = line === line.toUpperCase() && line.length < 20;
  const ticks = 30;
  const lit = Math.round((Math.min(clipper.buffered_seconds, clipper.clip_seconds) / Math.max(1, clipper.clip_seconds)) * ticks);

  return (
    <section aria-label="Situation" className={`grid border-b bg-surface lg:grid-cols-[minmax(13rem,1fr)_minmax(0,2.4fr)_minmax(15rem,1fr)] ${heat ? "border-crimson" : "border-line"}`}>
      <div className="flex flex-col justify-center gap-1 border-b border-line px-3.5 py-3 lg:border-b-0 lg:border-r">
        <span className="label">Zone</span>
        <span className="data truncate text-xl font-semibold leading-tight" title={obs.zone}>{obs.zone ? obs.zone.toUpperCase() : "NOT READ YET"}</span>
        <span className="truncate text-sm text-ink-2">{[obs.region, obs.street].filter(Boolean).join(" / ") || "Waiting for the HUD"}</span>
        <span className="label mt-0.5">
          {obs.position_source === "gps" ? "Position: minimap fix" : obs.position_source === "zone" ? "Position: zone name only" : "Position: unknown"}
          {obs.zone && !obs.zone_known ? ", zone not in knowledge base" : ""}
        </span>
      </div>

      <div className={`relative flex min-h-[7.5rem] flex-col justify-center gap-1.5 border-b border-line px-4 py-3 lg:border-b-0 lg:border-r ${heat ? "border-l-4 border-l-crimson" : ""}`} aria-live="polite">
        <div className="flex items-center gap-2">
          <span className="label">{tag}</span>
          {comms.held.length > 0 && <Pill tone="info" glyph={null}>{comms.held.length} held</Pill>}
          {comms.snoozed_for > 0 && <Pill tone="amber" glyph="warn">Tips held {Math.ceil(comms.snoozed_for / 60)} min</Pill>}
          {!comms.proactive && <Pill glyph="off">Callouts silent</Pill>}
        </div>
        <p key={line} className={`rise m-0 text-balance font-semibold leading-[1.15] ${TONE_TEXT[tone]} ${isReadout ? "data text-[clamp(1.6rem,3.4vw,2.75rem)] tracking-[0.08em]" : "text-[clamp(1.25rem,2.3vw,2rem)]"}`}>
          {line}
        </p>
        {sub && <p className="m-0 text-sm text-ink-2">{sub}</p>}
        <ClipStamp />
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-1">
        <div className="flex flex-col justify-center gap-1 border-r border-line px-3.5 py-2 lg:border-b lg:border-r-0">
          <span className="label">Wanted</span>
          <div className="flex items-center gap-2" role="img" aria-label={`Wanted level ${obs.wanted_level} of 6`}>
            <span className="flex">{Array.from({ length: 6 }, (_, i) => <Star key={i} lit={i < obs.wanted_level} />)}</span>
            <span className={`data text-lg font-semibold ${heat ? "text-crimson" : "text-ink-2"}`}>{obs.wanted_level}/6</span>
          </div>
        </div>
        <div className="flex flex-col justify-center gap-1 px-3.5 py-2">
          <span className="label">Unbanked cash</span>
          <div className="flex flex-wrap items-center gap-2">
            <span className={`data text-lg font-semibold ${profile.cash_over_threshold ? "text-amber" : ""}`}>{money(profile.unbanked_cash)}</span>
            {profile.cash_over_threshold
              ? <Pill tone="amber">Over {money(profile.cash_warning_threshold)}</Pill>
              : <span className="label">Limit {money(profile.cash_warning_threshold)}</span>}
          </div>
          <div className="mt-1 flex items-center gap-2" title={clipper.error || `Rolling buffer holds the last ${clipper.clip_seconds} seconds`}>
            <span className="label">Buffer</span>
            <span className="flex flex-1 gap-px" aria-hidden="true">{Array.from({ length: ticks }, (_, i) => <span key={i} className="tick" data-on={i < lit} />)}</span>
            <span className="label data">{clipper.running ? `${Math.round(clipper.buffered_seconds)}s` : "off"}</span>
          </div>
        </div>
      </div>
    </section>
  );
}
