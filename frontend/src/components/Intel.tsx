import { api, categoryLabel } from "../lib/api";
import { useStore } from "../lib/store";
import type { Item } from "../lib/types";
import { Empty, Region } from "./ui";

export function CheckBox({ item, onDone }: { item: Item; onDone?: () => void }) {
  const found = !!item.found;
  return (
    <button type="button" role="checkbox" aria-checked={found} className="check" aria-label={`${found ? "Uncheck" : "Check off"} ${item.name}`}
      onClick={() => void api.post(`/api/kb/items/${encodeURIComponent(item.id)}/found`, { found: !found }).then(onDone)}>
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 6.5l2.6 2.6L10 3.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="square" /></svg>
    </button>
  );
}

export function Intel() {
  const nearby = useStore((s) => s.state!.nearby);
  const obs = useStore((s) => s.state!.obs);
  const stats = useStore((s) => s.state!.stats);
  const heat = obs.wanted_level > 0;

  return (
    <Region
      title="Nearby Leonida intel"
      aside={<span className="label data">{stats.found}/{stats.total} found, {stats.percent}%</span>}
      dim={heat}
    >
      {heat && <div className="border-b border-line bg-crimson-dim px-3.5 py-1.5"><span className="label text-crimson">Held during heat. Get clean first.</span></div>}
      {nearby.length === 0 ? (
        <Empty title={obs.zone ? "Board is clear here" : "No position yet"}>
          {obs.zone ? `Nothing unchecked on file for ${obs.zone}.` : "Once the zone name or minimap is read, unchecked pickups near you list here."}
        </Empty>
      ) : (
        <ul className="m-0 list-none p-0">
          {nearby.map((item) => (
            <li key={item.id} className="row items-start">
              <div className="pt-0.5"><CheckBox item={item} /></div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-baseline gap-x-2">
                  <span className="text-sm font-medium">{item.name}</span>
                  <span className="label">{categoryLabel(item.category)}</span>
                  {!item.verified && <span className="label text-amber" title="Starter sample entry. Position is not verified.">Sample</span>}
                </div>
                <div className="data text-xs text-ink-2">{item.where ? item.where : item.zone || item.region}</div>
                {item.notes && <div className="mt-0.5 line-clamp-2 text-xs text-ink-3">{item.notes}</div>}
              </div>
            </li>
          ))}
        </ul>
      )}
      {stats.sample_items > 0 && (
        <p className="m-0 border-t border-line px-3.5 py-2 text-xs text-ink-3">
          {stats.sample_items} entries are starter samples with unverified positions. Import a real marker export in the Tracker to replace them.
        </p>
      )}
    </Region>
  );
}
