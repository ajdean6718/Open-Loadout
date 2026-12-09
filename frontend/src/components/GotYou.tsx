import { useEffect, useRef, useState } from "react";
import { ago, api, clock } from "../lib/api";
import { enableSpeaker } from "../lib/audio";
import { sendCommand, useStore } from "../lib/store";
import type { CalloutLine, Stash } from "../lib/types";
import { Empty, Segmented, useAction, useNow } from "./ui";

type Tab = "feed" | "log" | "trunk";
const TABS: { id: Tab; label: string }[] = [
  { id: "feed", label: "I got you" },
  { id: "log", label: "Call log" },
  { id: "trunk", label: "Trunk" },
];

const ICONS: Record<string, string> = {
  clip: "M2 4h12v8H2z M7 6.2v3.6L10 8z",
  tracker: "M2 2h12v12H2z M4.6 8.2l2.3 2.3 4.5-4.7",
  lights: "M8 2a4.2 4.2 0 0 0-2.4 7.6V12h4.8V9.6A4.2 4.2 0 0 0 8 2z M6 14h4",
  mission: "M4 14V2 M4 3h8l-2 2.5L12 8H4",
  system: "M8 2a6 6 0 1 0 0 12A6 6 0 0 0 8 2z M8 7v4 M8 4.8v.4",
};

function KindIcon({ kind }: { kind: string }) {
  return (
    <svg className="feed-icon" width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
      <path d={ICONS[kind] ?? ICONS.system} fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" strokeLinecap="square" />
    </svg>
  );
}

const HELD_KIND: Record<CalloutLine["priority"], string> = { priority: "Priority", advisory: "Advisory", offer: "Offer", reply: "Reply" };

/** What he is sitting on until a quiet moment, then what he has handled, newest first. */
function Feed() {
  const events = useStore((s) => s.events);
  const lights = useStore((s) => s.state!.lights);
  const held = useStore((s) => s.state!.comms.held);
  const paused = useStore((s) => s.state!.obs.paused);
  const now = useNow();

  // Lines he said or showed live in the call log. This list is the work he did around them.
  const rows = [
    ...events.filter((e) => e.callout_id == null).map((e) => ({ key: `e${e.id}`, at: e.at, kind: e.kind, text: e.text })),
    // Without a paired bridge the room did not change, so a "lights set" row would not be true.
    ...(lights.configured ? lights.log.map((l) => ({ key: `l${l.at}`, at: l.at, kind: "lights", text: `Lights set to ${l.label}.` })) : []),
  ]
    .sort((a, b) => b.at - a.at)
    // Light changes that come one right after another (pause, then back) show as the newest one only.
    .filter((r, i, all) => !(r.kind === "lights" && all[i - 1]?.kind === "lights"))
    .slice(0, 14);
  const shown = held.slice(0, paused ? 6 : 2);

  return (
    <>
      {held.length > 0 && (
        <div className="held">
          <p className="held-head">
            <span className="label">{paused ? "Debrief: held while you played" : `Holding ${held.length} for later`}</span>
          </p>
          <ul className="held-list">
            {shown.map((h) => (
              <li key={h.id} className="held-row" data-kind={h.priority}>
                <div>
                  <span className="label">{HELD_KIND[h.priority]}</span>
                  <p>{h.text}</p>
                </div>
                <button type="button" className="btn btn-sm btn-quiet" onClick={() => void api.del(`/api/comms/${h.id}`).catch(() => undefined)} aria-label={`Drop: ${h.text}`}>Drop</button>
              </li>
            ))}
          </ul>
          {held.length > shown.length && <p className="held-more">And {held.length - shown.length} more. They show when the game is paused.</p>}
        </div>
      )}
      {rows.length === 0 ? (
        <Empty title="Nothing handled yet">Clips he saves, pickups he checks off and light changes show up here.</Empty>
      ) : (
        <ul className="feed">
          {rows.map((r) => (
            <li key={r.key} className="feed-row" data-kind={r.kind}>
              <KindIcon kind={r.kind} />
              <span className="feed-text">{r.text}</span>
              <time className="feed-time" dateTime={new Date(r.at * 1000).toISOString()} title={clock(r.at)}>{ago(r.at, now)}</time>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

/** What was said on the line, by him and by you. Lines he only showed are marked. */
function CallLog() {
  const transcript = useStore((s) => s.transcript);
  const events = useStore((s) => s.events);
  const list = useRef<HTMLUListElement>(null);
  const rows = [
    ...transcript.map((t) => ({ key: `t${t.id}`, at: t.at, who: t.role === "handler" ? "Chair" : "You", text: t.text, open: !t.final, silent: false })),
    ...events.filter((e) => e.callout_id != null && e.spoken === false).map((e) => ({ key: `e${e.id}`, at: e.at, who: "Chair", text: e.text, open: false, silent: true })),
  ].sort((a, b) => a.at - b.at).slice(-40);
  const last = rows[rows.length - 1];

  // Keep the newest line in view. Only the list's own box scrolls, never the page.
  useEffect(() => {
    const box = list.current?.closest(".panel-body");
    box?.scrollTo({ top: box.scrollHeight });
  }, [rows.length, last?.text]);

  if (rows.length === 0) {
    return <Empty title="Quiet line">Type to him below. Try: sitrep, what's nearby, or clip that.</Empty>;
  }
  return (
    <ul className="log" role="log" aria-label="Call log" ref={list}>
      {rows.map((r) => (
        <li key={r.key} className="log-row" data-who={r.who === "Chair" ? "chair" : "you"} title={clock(r.at)}>
          <span className="label">{r.who}</span>
          <p>
            {r.text}
            {r.open && <span className="log-open pulse" aria-hidden="true" />}
            {r.silent && <span className="log-silent">Shown only</span>}
          </p>
        </li>
      ))}
    </ul>
  );
}

function TrunkRow({ stash, active }: { stash: Stash; active: boolean }) {
  const [draft, setDraft] = useState("");
  const { run, busy } = useAction();
  const save = (items: string[]) => run("save", () => api.put("/api/trunk", { vehicle_name: stash.vehicle_name, items }));
  return (
    <li className="trunk-row">
      <div className="trunk-name">
        <span>{stash.vehicle_name}</span>
        {active && <span className="label trunk-driving">Driving</span>}
        <button type="button" className="btn btn-sm btn-quiet" onClick={() => void run("del", () => api.del(`/api/trunk/${encodeURIComponent(stash.vehicle_name)}`))} aria-label={`Remove ${stash.vehicle_name}`}>Remove</button>
      </div>
      {stash.items.length === 0 ? <p className="trunk-empty">Empty trunk.</p> : (
        <ul className="trunk-items">
          {stash.items.map((item, i) => (
            <li key={`${item}-${i}`}>
              <button type="button" className="chip" title="Take this out" onClick={() => void save(stash.items.filter((_, n) => n !== i))}>
                {item}
                <svg width="9" height="9" viewBox="0 0 8 8" aria-hidden="true"><path d="M1 1l6 6M7 1L1 7" stroke="currentColor" strokeWidth="1.4" /></svg>
                <span className="sr-only">take out</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <form className="inline-form" onSubmit={(e) => { e.preventDefault(); const t = draft.trim(); if (t) void save([...stash.items, t]).then((ok) => ok && setDraft("")); }}>
        <input className="field" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Add an item" aria-label={`Add an item to ${stash.vehicle_name}`} />
        <button type="submit" className="btn btn-sm" disabled={!draft.trim() || busy !== null}>Add</button>
      </form>
    </li>
  );
}

/** What is stashed in which car, and which car you are driving. He reads this when you ask. */
function Trunk() {
  const trunk = useStore((s) => s.state!.trunk);
  const driving = useStore((s) => s.state!.profile.active_vehicle);
  const [car, setCar] = useState(driving);
  const [newCar, setNewCar] = useState("");
  const [editing, setEditing] = useState(false);
  const { run, error } = useAction();

  useEffect(() => {
    if (!editing) setCar(driving);
  }, [driving, editing]);

  return (
    <div className="trunk">
      <form className="inline-form" onFocus={() => setEditing(true)} onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setEditing(false); }}
        onSubmit={(e) => { e.preventDefault(); void run("car", () => api.put("/api/profile", { active_vehicle: car.trim() })); (document.activeElement as HTMLElement | null)?.blur(); }}>
        <label className="label" htmlFor="driving">Driving now</label>
        <input id="driving" className="field" value={car} onChange={(e) => setCar(e.target.value)} placeholder="Vehicle name" />
        <button type="submit" className="btn btn-sm" disabled={car.trim() === driving}>Save</button>
      </form>
      {trunk.length === 0
        ? <Empty title="Nothing stashed">Add a vehicle below, or tell him: stash a rifle in the Cavalcade.</Empty>
        : <ul className="trunk-list">{trunk.map((t) => <TrunkRow key={t.vehicle_name} stash={t} active={!!driving && t.vehicle_name.toLowerCase() === driving.toLowerCase()} />)}</ul>}
      <form className="inline-form" onSubmit={(e) => { e.preventDefault(); const n = newCar.trim(); if (n) void run("add", () => api.put("/api/trunk", { vehicle_name: n, items: [] })).then((ok) => ok && setNewCar("")); }}>
        <input className="field" value={newCar} onChange={(e) => setNewCar(e.target.value)} placeholder="Add a vehicle" aria-label="New vehicle name" />
        <button type="submit" className="btn btn-sm" disabled={!newCar.trim()}>Add</button>
      </form>
      {error && <p className="form-error" role="alert">{error}</p>}
    </div>
  );
}

/** One line to type to him. It works with or without the voice. */
function Say() {
  const [text, setText] = useState("");
  const connected = useStore((s) => s.connected);
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const t = text.trim();
    if (!t) return;
    enableSpeaker();
    sendCommand(t);
    setText("");
  };
  return (
    <form className="say" onSubmit={submit}>
      <label htmlFor="say" className="sr-only">Type to the Chair</label>
      <input id="say" className="field" value={text} onChange={(e) => setText(e.target.value)} placeholder="Type to the Chair" autoComplete="off" enterKeyHint="send" />
      <button type="submit" className="btn" disabled={!text.trim() || !connected}>Send</button>
    </form>
  );
}

/** The running list of what he is handling for you, the call log, and what is in the trunk. */
export function GotYou() {
  const [tab, setTab] = useState<Tab>("feed");
  return (
    <section className="panel got" aria-label="I got you">
      <header className="panel-head got-head">
        <Segmented value={tab} onChange={setTab} options={TABS} label="Show" />
      </header>
      <div className="panel-body got-body" data-tab={tab}>
        {tab === "feed" ? <Feed /> : tab === "log" ? <CallLog /> : <Trunk />}
      </div>
      <Say />
    </section>
  );
}
