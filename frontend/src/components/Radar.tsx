import { categoryLabel } from "../lib/api";
import { useStore } from "../lib/store";
import type { Item } from "../lib/types";
import { CheckBox, Empty, Glyph, Tag } from "./ui";

const RANGE = 450; // world units from you to the rim. Anything farther sits on the rim.
const RIM = 50; // rim radius in a 120 unit drawing
const MID = 60;

type Blip = { n: number; x: number; y: number; solid: boolean; far: boolean };

/** Put each item on the dial. Up is the way you are facing. Without a heading, up is north. */
function place(items: Item[], px: number, py: number, heading: number | null): Blip[] {
  const turn = ((heading ?? 0) * Math.PI) / 180;
  return items.flatMap((item, i) => {
    if (item.x == null || item.y == null) return [];
    const dx = item.x - px;
    const dy = item.y - py; // the map grid runs x east, y south
    const dist = Math.hypot(dx, dy);
    const rel = Math.atan2(dx, -dy) - turn;
    const r = Math.max(14, (Math.min(dist, RANGE) / RANGE) * RIM); // keep clear of the arrow in the middle
    return [{ n: i + 1, x: MID + Math.sin(rel) * r, y: MID - Math.cos(rel) * r, solid: !!item.verified, far: dist > RANGE }];
  });
}

function Dial({ blips, heading, fix }: { blips: Blip[]; heading: number | null; fix: boolean }) {
  const north = (-(heading ?? 0) * Math.PI) / 180;
  return (
    <svg className="dial" viewBox="2.5 2.5 115 115" data-fix={fix || undefined} aria-hidden="true">
      <circle className="dial-face" cx={MID} cy={MID} r={RIM} />
      {fix && <path className="dial-ahead" d={`M${MID} ${MID} L${MID - 25} ${MID - 43.3} A${RIM} ${RIM} 0 0 1 ${MID + 25} ${MID - 43.3} Z`} />}
      <circle className="dial-ring" cx={MID} cy={MID} r={RIM / 3} />
      <circle className="dial-ring" cx={MID} cy={MID} r={(RIM * 2) / 3} />
      <circle className="dial-rim" cx={MID} cy={MID} r={RIM} />
      {fix && (
        <g className="dial-north" transform={`translate(${(MID + Math.sin(north) * RIM).toFixed(1)} ${(MID - Math.cos(north) * RIM).toFixed(1)})`}>
          <circle r="6.2" />
          <text textAnchor="middle" dominantBaseline="central">N</text>
        </g>
      )}
      {[...blips].reverse().map((b) => (
        <g key={b.n} className="blip" data-solid={b.solid || undefined} data-far={b.far || undefined} transform={`translate(${b.x.toFixed(1)} ${b.y.toFixed(1)})`}>
          <circle r="6.4" />
          <text textAnchor="middle" dominantBaseline="central">{b.n}</text>
        </g>
      ))}
      {fix && (heading == null
        ? <circle className="dial-you" cx={MID} cy={MID} r="3.5" />
        : <path className="dial-you" d={`M${MID} ${MID - 8} L${MID + 6} ${MID + 7} L${MID} ${MID + 3.6} L${MID - 6} ${MID + 7} Z`} />)}
    </svg>
  );
}

/**
 * The round minimap and what is near you. The dial sits straight on the game picture, like the one in
 * the game. Nothing is drawn that is not really known.
 */
export function Radar({ onBoard }: { onBoard?: () => void }) {
  const nearby = useStore((s) => s.state!.nearby);
  const obs = useStore((s) => s.state!.obs);
  const stats = useStore((s) => s.state!.stats);
  const map = useStore((s) => s.state!.engines.map);
  const heat = useStore((s) => s.state!.obs.wanted_level > 0 && s.state!.feed.alive);
  const fix = obs.position_source === "gps" && obs.x != null && obs.y != null;
  const blips = fix ? place(nearby, obs.x!, obs.y!, obs.heading) : [];
  const onDial = new Set(blips.map((b) => b.n));
  const street = [obs.street, obs.region].filter(Boolean).join(", ");
  const placed = fix || !!obs.zone; // he knows roughly where you are

  const fixWord = fix ? (obs.heading == null ? "Locked on. North is up." : "Locked on. Ahead is up.") : obs.gps === "searching" ? "Searching for you" : "No fix";
  const fixHelp = fix ? "" : obs.gps === "searching"
    ? "Looking for the minimap on the map. This list goes by zone name for now."
    : map === "none"
      ? "There is no map image yet, so this list goes by zone name. Add a map in Setup to light up the dial."
      : "This list goes by zone name until the minimap is found.";
  const dialWords = fix
    ? `${blips.length} of ${nearby.length} nearby on the dial. ${obs.heading == null ? "North is up." : "The way you are facing is up."}`
    : "No position fix, so the dial is empty.";

  return (
    <section className="radar" aria-label="Radar" data-heat={heat || undefined}>
      <div className="radar-top">
        <div className="radar-dial" role="img" aria-label={dialWords} title={dialWords}>
          <Dial blips={blips} heading={obs.heading} fix={fix} />
          {!fix && <span className="radar-nofix">No fix</span>}
        </div>
        <div className="radar-cap">
          <h2 className="label m-0">Radar</h2>
          <p className="radar-zone" data-long={(obs.zone || "").length > 18 || undefined}>{obs.zone || "Zone not read yet"}</p>
          {street && <p className="radar-street">{street}</p>}
          <p className="radar-fix" data-ok={fix || undefined}><Glyph kind={fix ? "ok" : obs.gps === "searching" ? "busy" : "off"} />{fixWord}</p>
        </div>
      </div>
      <div className="panel radar-near">
        <header className="panel-head">
          <h3 className="label m-0">Nearby</h3>
          {heat
            ? <span className="radar-count radar-onhold"><Glyph kind="err" />On hold</span>
            : <span className="radar-count">{nearby.length ? `${nearby.length} unchecked` : placed ? "Nothing unchecked" : "No position"}</span>}
          {onBoard
            ? <button type="button" className="radar-board" onClick={onBoard} title="Open the job board">{stats.found} of {stats.total} found</button>
            : <span className="radar-board">{stats.found} of {stats.total} found</span>}
        </header>
        <div className="radar-body">
          {fixHelp && placed && <p className="radar-help">{fixHelp}</p>}
          {obs.zone && !obs.zone_known && <p className="radar-help">{obs.zone} is not on the job board yet, so nothing is listed for it.</p>}
          {heat && <p className="radar-hold">While you are wanted he only talks about getting clean.</p>}
          {nearby.length === 0 ? (
            <Empty title={placed ? "Board is clear here" : "No position yet"}>
              {obs.zone ? `Nothing unchecked on file for ${obs.zone}.` : placed ? "Nothing unchecked on file near you." : "Once the zone name or the minimap is read, unchecked pickups near you list here."}
            </Empty>
          ) : (
            <ul className="radar-list">
              {nearby.map((item, i) => (
                <li key={item.id} className="radar-row">
                  <span className="radar-n" data-solid={!!item.verified || undefined} data-off={!onDial.has(i + 1) || undefined} aria-hidden="true">{i + 1}</span>
                  <div className="radar-what" title={categoryLabel(item.category)}>
                    <span className="radar-name">{item.name}</span>
                    <span className="radar-where">
                      {item.where || item.zone || item.region}
                      {!item.verified && <Tag glyph={null} title="A starter sample. It has not been checked against the real game, so the place may be wrong.">Sample</Tag>}
                    </span>
                  </div>
                  <CheckBox item={item} />
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </section>
  );
}
