import { api } from "../lib/api";
import { useStore } from "../lib/store";
import type { Profile } from "../lib/types";
import { Glyph, type GlyphKind } from "./ui";

const STAR = "M12 2.5l2.9 6.2 6.6.8-4.9 4.6 1.3 6.6L12 17.4l-5.9 3.3 1.3-6.6-4.9-4.6 6.6-.8z";

/** The wanted level as he reads it off the picture: one plain word and six stars. Wanted fills the strip red. */
export function Scanner() {
  const connected = useStore((s) => s.connected);
  const alive = useStore((s) => s.state!.feed.alive);
  const level = useStore((s) => s.state!.obs.wanted_level);
  const seen = connected && alive;
  const stars = seen ? level : 0;
  const state = !seen ? "blind" : stars > 0 ? "wanted" : "clear";
  const word = !connected ? "No link" : !alive ? "No picture" : stars > 0 ? "Wanted" : "All clear";
  const glyph: GlyphKind = state === "wanted" ? "err" : state === "clear" ? "ok" : "warn";

  return (
    <section className="panel scanner" aria-label="Scanner" data-state={state}>
      <div className="scanner-read">
        <h2 className="label m-0">Scanner</h2>
        <p className="scanner-word"><Glyph kind={glyph} />{word}</p>
      </div>
      <div className="stars" role="img" aria-label={seen ? `Wanted level ${stars} of 6` : "Wanted level not read"}>
        {Array.from({ length: 6 }, (_, i) => (
          <svg key={i} viewBox="0 0 24 24" className="star" data-lit={i < stars || undefined} aria-hidden="true">
            <path d={STAR} />
          </svg>
        ))}
      </div>
    </section>
  );
}

const FLAGS: { key: keyof Profile["id_flags"]; label: string; fix: string }[] = [
  { key: "face", label: "Face", fix: "Mask up or lie low" },
  { key: "outfit", label: "Outfit", fix: "Change in a shop" },
  { key: "weapon", label: "Weapon", fix: "Holster or swap it" },
  { key: "vehicle", label: "Vehicle", fix: "Swap cars or respray" },
];

/** What the police have on you. Tap one to change it. Each one on file comes with its fix. */
export function CopsKnow() {
  const flags = useStore((s) => s.state!.profile.id_flags);
  const count = FLAGS.filter((f) => flags[f.key]).length;
  const flip = (key: string, on: boolean) => void api.put("/api/profile", { id_flags: { [key]: !on } }).catch(() => undefined);

  return (
    <section className="panel cops" aria-label="Cops know" data-bar={count ? "amber" : undefined}>
      <header className="panel-head">
        <h2 className="label m-0">Cops know</h2>
        <span className="panel-aside">{count ? `${count} of 4` : "Nothing on file"}</span>
      </header>
      <div className="cops-grid">
        {FLAGS.map((f) => {
          const on = !!flags[f.key];
          return (
            <button key={f.key} type="button" className="cop" aria-pressed={on} onClick={() => flip(f.key, on)}
              title={on ? "The police have this. Tap when you have fixed it." : "Not on file. Tap if the police saw it."}>
              <span className="cop-name">{f.label}</span>
              <span className="cop-state"><Glyph kind={on ? "warn" : "off"} />{on ? "Yes" : "No"}</span>
            </button>
          );
        })}
      </div>
      {count > 0 && (
        <dl className="cops-fixes">
          {FLAGS.filter((f) => flags[f.key]).map((f) => (
            <div key={f.key}>
              <dt>{f.label}</dt>
              <dd>{f.fix}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
