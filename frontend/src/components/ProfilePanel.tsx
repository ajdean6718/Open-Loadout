import { useEffect, useState } from "react";
import { api, money } from "../lib/api";
import { useStore } from "../lib/store";
import type { Profile, Stash } from "../lib/types";
import { Empty, Glyph, Region, useAction } from "./ui";

const FLAGS: { key: keyof Profile["id_flags"]; label: string; fix: string }[] = [
  { key: "face", label: "Face", fix: "Mask up or lie low" },
  { key: "outfit", label: "Outfit", fix: "Change in a shop" },
  { key: "weapon", label: "Weapon", fix: "Holster or swap it" },
  { key: "vehicle", label: "Vehicle", fix: "Swap cars or respray" },
];

function TrunkRow({ stash, active }: { stash: Stash; active: boolean }) {
  const [draft, setDraft] = useState("");
  const { run, busy } = useAction();
  const save = (items: string[]) => run("save", () => api.put("/api/trunk", { vehicle_name: stash.vehicle_name, items }));
  return (
    <li className="border-b border-line px-3.5 py-2 last:border-b-0">
      <div className="flex items-center gap-2">
        <span className="data text-sm font-medium">{stash.vehicle_name}</span>
        {active && <span className="label text-emerald">Driving</span>}
        <button type="button" className="btn btn-sm btn-ghost ml-auto" onClick={() => void run("del", () => api.del(`/api/trunk/${encodeURIComponent(stash.vehicle_name)}`))} aria-label={`Remove ${stash.vehicle_name}`}>Remove</button>
      </div>
      <ul className="m-0 mt-1 flex list-none flex-wrap gap-1 p-0">
        {stash.items.length === 0 && <li className="text-sm text-ink-2">Empty trunk.</li>}
        {stash.items.map((item, i) => (
          <li key={`${item}-${i}`}>
            <button type="button" className="pill hover:border-crimson hover:text-crimson" title="Remove this item" onClick={() => void save(stash.items.filter((_, n) => n !== i))}>
              {item}<svg width="8" height="8" viewBox="0 0 8 8" aria-hidden="true"><path d="M1 1l6 6M7 1L1 7" stroke="currentColor" strokeWidth="1.4" /></svg><span className="sr-only">remove</span>
            </button>
          </li>
        ))}
      </ul>
      <form className="mt-1.5 flex gap-1.5" onSubmit={(e) => { e.preventDefault(); const t = draft.trim(); if (t) void save([...stash.items, t]).then(() => setDraft("")); }}>
        <input className="field" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Add an item" aria-label={`Add an item to ${stash.vehicle_name}`} />
        <button type="submit" className="btn btn-sm" disabled={!draft.trim() || busy !== null}>Add</button>
      </form>
    </li>
  );
}

export function ProfilePanel() {
  const profile = useStore((s) => s.state!.profile);
  const trunk = useStore((s) => s.state!.trunk);
  const heat = useStore((s) => s.state!.obs.wanted_level > 0);
  const [cash, setCash] = useState(String(profile.unbanked_cash));
  const [limit, setLimit] = useState(String(profile.cash_warning_threshold));
  const [vehicle, setVehicle] = useState(profile.active_vehicle);
  const [newCar, setNewCar] = useState("");
  const [editing, setEditing] = useState(false);
  const { run, error } = useAction();

  useEffect(() => {
    if (!editing) {
      setCash(String(profile.unbanked_cash));
      setLimit(String(profile.cash_warning_threshold));
      setVehicle(profile.active_vehicle);
    }
  }, [profile, editing]);

  const put = (body: Record<string, unknown>) => run("profile", () => api.put("/api/profile", body));
  const flagged = FLAGS.filter((f) => profile.id_flags[f.key]);

  return (
    <Region
      title="Criminal profile"
      aside={<span className={`label ${flagged.length ? "text-crimson" : "text-emerald"}`}>{flagged.length ? `${flagged.length} of 4 identified` : "Clean on file"}</span>}
      className={heat ? "outline outline-1 -outline-offset-1 outline-crimson" : ""}
    >
      <div className="grid grid-cols-2 gap-px border-b border-line bg-line">
        {FLAGS.map((f) => {
          const on = profile.id_flags[f.key];
          return (
            <button key={f.key} type="button" aria-pressed={on} onClick={() => void put({ id_flags: { [f.key]: !on } })}
              className={`flex min-h-[3.75rem] flex-col items-start justify-center gap-0.5 px-3.5 py-2 text-left transition-colors duration-150 ${on ? "bg-crimson-dim" : "bg-surface hover:bg-raised"}`}
              title={on ? "Police have this. Click when you have fixed it." : "Not identified. Click if police saw it."}>
              <span className={`flex items-center gap-1.5 data text-sm font-semibold ${on ? "text-crimson" : "text-ink"}`}>
                <Glyph kind={on ? "err" : "off"} />{f.label}
              </span>
              <span className="label">{on ? `ID'd. ${f.fix}` : "Not identified"}</span>
            </button>
          );
        })}
      </div>

      <form className="grid grid-cols-2 gap-x-3 gap-y-2 border-b border-line px-3.5 py-3" onFocus={() => setEditing(true)} onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setEditing(false); }}
        onSubmit={(e) => { e.preventDefault(); void put({ unbanked_cash: Number(cash) || 0, cash_warning_threshold: Number(limit) || 0, active_vehicle: vehicle }); (document.activeElement as HTMLElement | null)?.blur(); }}>
        <label className="flex flex-col gap-1">
          <span className="label">Unbanked cash</span>
          <input className="field" inputMode="numeric" value={cash} onChange={(e) => setCash(e.target.value.replace(/[^\d]/g, ""))} />
        </label>
        <label className="flex flex-col gap-1">
          <span className="label">Warn at</span>
          <input className="field" inputMode="numeric" value={limit} onChange={(e) => setLimit(e.target.value.replace(/[^\d]/g, ""))} />
        </label>
        <label className="col-span-2 flex flex-col gap-1">
          <span className="label">Driving now</span>
          <input className="field" value={vehicle} onChange={(e) => setVehicle(e.target.value)} placeholder="Vehicle name" />
        </label>
        <div className="col-span-2 flex items-center gap-2">
          <button type="submit" className="btn btn-sm">Save</button>
          <button type="button" className="btn btn-sm" onClick={() => void put({ unbanked_cash: 0 })} disabled={profile.unbanked_cash === 0}>Banked it</button>
          <span className="label ml-auto">{profile.cash_over_threshold ? `${money(profile.unbanked_cash - profile.cash_warning_threshold)} over the limit` : "The HUD cash reading updates this"}</span>
        </div>
        {error && <p className="col-span-2 m-0 text-sm text-crimson" role="alert">{error}</p>}
      </form>

      <div className="flex items-center justify-between bg-raised px-3.5 py-1.5">
        <span className="label text-ink-2">Trunk stashes</span>
        <span className="label">{trunk.length} vehicle{trunk.length === 1 ? "" : "s"}</span>
      </div>
      {trunk.length === 0
        ? <Empty title="Nothing stashed">Add a vehicle below, or tell the handler: "stash a rifle in the Cavalcade".</Empty>
        : <ul className="m-0 list-none p-0">{trunk.map((t) => <TrunkRow key={t.vehicle_name} stash={t} active={!!profile.active_vehicle && t.vehicle_name.toLowerCase() === profile.active_vehicle.toLowerCase()} />)}</ul>}
      <form className="flex gap-1.5 border-t border-line px-3.5 py-2" onSubmit={(e) => { e.preventDefault(); const n = newCar.trim(); if (n) void run("car", () => api.put("/api/trunk", { vehicle_name: n, items: [] })).then(() => setNewCar("")); }}>
        <input className="field" value={newCar} onChange={(e) => setNewCar(e.target.value)} placeholder="Add a vehicle" aria-label="New vehicle name" />
        <button type="submit" className="btn btn-sm" disabled={!newCar.trim()}>Add</button>
      </form>
    </Region>
  );
}
