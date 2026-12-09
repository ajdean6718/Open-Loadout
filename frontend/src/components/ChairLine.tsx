import { ago, api } from "../lib/api";
import { useStore } from "../lib/store";
import type { CalloutLine } from "../lib/types";
import { Glyph, Tag, useNow, type GlyphKind } from "./ui";

const KIND: Record<CalloutLine["priority"], string> = { priority: "Priority", advisory: "Advisory", offer: "Offer", reply: "Reply" };

type Standby = { state: string; glyph: GlyphKind; head: string; text: string; why?: string };

/** A long answer steps down in size so it still fits beside the picture. */
const sizeOf = (text: string) => (text.length > 190 ? "s" : text.length > 110 ? "m" : "l");

/**
 * The Chair's line: the one loud thing on the screen. It sits straight on the game picture, like a
 * subtitle. When he has just said something it shows large. Otherwise it shows where things stand,
 * and the last thing he said.
 */
export function ChairLine() {
  const s = useStore((x) => x.state)!;
  const connected = useStore((x) => x.connected);
  const transcript = useStore((x) => x.transcript);
  const now = useNow();
  const { obs, comms, feed } = s;
  const heat = obs.wanted_level > 0 && feed.alive;
  const line = connected ? comms.now : null;

  const flags = (
    <>
      {comms.snoozed_for > 0 && <Tag tone="amber" glyph="warn">Tips held {Math.ceil(comms.snoozed_for / 60)} min</Tag>}
      {!comms.proactive && <Tag glyph="off">Callouts silent</Tag>}
    </>
  );

  if (line) {
    return (
      <section className="line" aria-label="The Chair's line" aria-live="polite">
        <div className="line-body" data-kind={line.priority} data-size={sizeOf(line.text)}>
          <div className="line-meta">
            <span className="line-tag">{KIND[line.priority]}</span>
            {flags}
          </div>
          <p key={line.id} className="line-text rise">{line.text}</p>
          {(line.spoken === false || line.item_id) && (
            <div className="line-foot">
              {line.item_id && (
                <button type="button" className="btn line-btn" title="Check it off as found" onClick={() => void api.post(`/api/kb/items/${encodeURIComponent(line.item_id!)}/found`, { found: true }).catch(() => undefined)}>
                  <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M1.5 6.3l3.1 3.1 5.9-6.6" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="square" /></svg>
                  Got it
                </button>
              )}
              {line.spoken === false && <span className="line-sub">Shown only, not spoken.</span>}
            </div>
          )}
        </div>
      </section>
    );
  }

  let by: Standby = { state: "clear", glyph: "ok", head: "All quiet", text: "Nothing needs you right now. He will speak up when something does." };
  if (!connected) by = { state: "down", glyph: "err", head: "Link down", text: "Lost contact with the Mac. Reconnecting." };
  else if (!feed.alive) by = { state: "blind", glyph: "warn", head: "No picture", text: "He can't see your screen. He picks it back up the moment the picture returns.", why: feed.error || "No picture is arriving. Check the source in Setup." };
  else if (obs.paused) by = { state: "paused", glyph: "off", head: "Game paused", text: comms.held.length ? `${comms.held.length} held for you. See them under I got you.` : "Nothing held." };
  else if (heat) by = { state: "heat", glyph: "err", head: "Stay on it", text: "Tips are held until you are clean." };

  const said = [...transcript].reverse().find((t) => t.role === "handler" && t.final && t.text);
  const pinned = comms.pinned[0];
  const last = !connected ? null : pinned && (!said || pinned.wall_time >= said.at) ? { text: pinned.text, at: pinned.wall_time } : said ? { text: said.text, at: said.at } : null;

  const when = last ? ago(last.at, now) : "";

  return (
    <section className="line" aria-label="The Chair's line" aria-live="polite">
      <div className="line-body" data-standby={by.state}>
        <div className="line-meta">
          <span className="line-tag"><Glyph kind={by.glyph} />{by.head}</span>
          {flags}
        </div>
        <p className="line-standby">{by.text}</p>
        {by.why && <p className="line-why">{by.why}</p>}
        {last && (
          <p className="line-last">
            <span className="line-when">{when === "now" ? "He just said" : `He said, ${when}`}</span>
            {last.text}
          </p>
        )}
      </div>
    </section>
  );
}
