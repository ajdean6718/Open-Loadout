import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api } from "../lib/api";
import type { Item, Tone } from "../lib/types";

export type GlyphKind = "ok" | "warn" | "off" | "err" | "busy";

/** Status shape. Paired with a word everywhere, so meaning never depends on color. */
export function Glyph({ kind }: { kind: GlyphKind }) {
  const common = { width: 10, height: 10, viewBox: "0 0 10 10", "aria-hidden": true, className: "glyph" } as const;
  if (kind === "ok") return <svg {...common}><circle cx="5" cy="5" r="4" fill="currentColor" /></svg>;
  if (kind === "warn") return <svg {...common}><path d="M5 0.8l4.6 8.4H0.4z" fill="currentColor" /></svg>;
  if (kind === "err") return <svg {...common}><rect x="1" y="1" width="8" height="8" fill="currentColor" /></svg>;
  if (kind === "busy") return <svg {...common} className="glyph pulse"><circle cx="5" cy="5" r="4" fill="currentColor" /></svg>;
  return <svg {...common}><circle cx="5" cy="5" r="3.3" fill="none" stroke="currentColor" strokeWidth="1.4" /></svg>;
}

// The server names its good tone "emerald". On screen that is the teal accent.
const toneClass: Record<Tone, string> = { emerald: "tone-teal", amber: "tone-amber", crimson: "tone-crimson", info: "tone-info", plain: "" };
const glyphFor: Record<Tone, GlyphKind> = { emerald: "ok", amber: "warn", crimson: "err", info: "ok", plain: "off" };

/** A small state tag: a shape and a word. */
export function Tag({ tone = "plain", glyph, title, children }: { tone?: Tone; glyph?: GlyphKind | null; title?: string; children: ReactNode }) {
  const g = glyph === undefined ? glyphFor[tone] : glyph;
  return (
    <span className={`tag ${toneClass[tone]}`} title={title}>
      {g && <Glyph kind={g} />}
      {children}
    </span>
  );
}

/** An on/off switch. On is shown by a filled shape and the word, not by color alone. */
export function Switch({ on, label, onText = "On", offText = "Off", onChange, warn = false, title, disabled = false }: {
  on: boolean; label: string; onText?: string; offText?: string; onChange: (next: boolean) => void; warn?: boolean; title?: string; disabled?: boolean;
}) {
  return (
    <button type="button" role="switch" aria-checked={on} className="switch" data-warn={warn || undefined} disabled={disabled} onClick={() => onChange(!on)} title={title}>
      <span className="switch-label">{label}</span>
      <span className="switch-state"><Glyph kind={on ? (warn ? "warn" : "ok") : "off"} />{on ? onText : offText}</span>
    </button>
  );
}

/** A flat translucent panel with a capital title. The body scrolls when it has to. */
export function Panel({ title, aside, children, className = "", bar }: { title: ReactNode; aside?: ReactNode; children: ReactNode; className?: string; bar?: "pink" | "teal" | "amber" | "crimson" }) {
  return (
    <section className={`panel ${className}`} data-bar={bar}>
      <header className="panel-head">
        <h2 className="label m-0">{title}</h2>
        {aside}
      </header>
      <div className="panel-body">{children}</div>
    </section>
  );
}

/** A row of choices where one is picked. */
export function Segmented<T extends string>({ value, onChange, options, label }: { value: T; onChange: (v: T) => void; options: { id: T; label: string; count?: number }[]; label: string }) {
  return (
    <div role="group" aria-label={label} className="seg">
      {options.map((o) => (
        <button key={o.id} type="button" className="seg-item" aria-pressed={value === o.id} onClick={() => onChange(o.id)}>
          {o.label}
          {!!o.count && <span className="seg-count">{o.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <div className="label">{title}</div>
      {children && <p className="m-0 mt-1">{children}</p>}
    </div>
  );
}

export function Notice({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <div className={`notice ${toneClass[tone]}`} role={tone === "crimson" ? "alert" : "status"}>
      <Glyph kind={glyphFor[tone]} />
      <div>{children}</div>
    </div>
  );
}

/** A thin meter: how much of a thing is done. The words beside it carry the numbers. */
export function Meter({ value, max, label }: { value: number; max: number; label: string }) {
  const part = max > 0 ? Math.min(1, Math.max(0, value / max)) : 0;
  return (
    <span className="meter" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={max} aria-valuenow={value}>
      <span style={{ transform: `scaleX(${part})` }} />
    </span>
  );
}

/** Check a collectible or place off, or back on. */
export function CheckBox({ item, onDone }: { item: Item; onDone?: () => void }) {
  const found = !!item.found;
  return (
    <button type="button" role="checkbox" aria-checked={found} className="check" aria-label={`${found ? "Uncheck" : "Check off"} ${item.name}`}
      onClick={() => void api.post(`/api/kb/items/${encodeURIComponent(item.id)}/found`, { found: !found }).then(onDone).catch(() => undefined)}>
      <svg width="14" height="14" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 6.5l2.6 2.6L10 3.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="square" /></svg>
    </button>
  );
}

/** The current time in seconds, refreshed on a slow tick so "2 min ago" stays true. */
export function useNow(everyMs = 20000) {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now() / 1000), everyMs);
    return () => clearInterval(t);
  }, [everyMs]);
  return now;
}

/** Load something, with loading and error states and a reload function. */
export function useLoad<T>(loader: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const seq = useRef(0);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const reload = useCallback(() => {
    const mine = ++seq.current;
    setLoading(true);
    loader()
      .then((d) => {
        if (mine === seq.current) {
          setData(d);
          setError(null);
        }
      })
      .catch((e: Error) => mine === seq.current && setError(e.message))
      .finally(() => mine === seq.current && setLoading(false));
  }, deps);
  useEffect(reload, [reload]);
  return { data, error, loading, reload, setData };
}

/** Run an action with a busy flag and a captured error message. */
export function useAction() {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async (name: string, fn: () => Promise<unknown>) => {
    setBusy(name);
    setError(null);
    try {
      await fn();
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy(null);
    }
  }, []);
  return { busy, error, run, setError };
}
