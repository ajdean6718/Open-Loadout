import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import type { Tone } from "../lib/types";

export type GlyphKind = "ok" | "warn" | "off" | "err" | "busy";

/** Status shape. Paired with a word everywhere, so meaning never depends on color. */
export function Glyph({ kind }: { kind: GlyphKind }) {
  const common = { width: 9, height: 9, viewBox: "0 0 10 10", "aria-hidden": true } as const;
  if (kind === "ok") return <svg {...common}><circle cx="5" cy="5" r="4" fill="currentColor" /></svg>;
  if (kind === "warn") return <svg {...common}><path d="M5 1l4.5 8h-9z" fill="currentColor" /></svg>;
  if (kind === "err") return <svg {...common}><rect x="1" y="1" width="8" height="8" fill="currentColor" /></svg>;
  if (kind === "busy") return <svg {...common} className="pulse"><circle cx="5" cy="5" r="4" fill="currentColor" /></svg>;
  return <svg {...common}><circle cx="5" cy="5" r="3.4" fill="none" stroke="currentColor" strokeWidth="1.4" /></svg>;
}

const toneClass: Record<Tone, string> = { emerald: "tone-emerald", amber: "tone-amber", crimson: "tone-crimson", info: "tone-info", plain: "" };
const glyphFor: Record<Tone, GlyphKind> = { emerald: "ok", amber: "warn", crimson: "err", info: "ok", plain: "off" };

export function Pill({ tone = "plain", glyph, title, children }: { tone?: Tone; glyph?: GlyphKind | null; title?: string; children: ReactNode }) {
  const g = glyph === undefined ? glyphFor[tone] : glyph;
  return (
    <span className={`pill ${toneClass[tone]}`} title={title}>
      {g && <Glyph kind={g} />}
      {children}
    </span>
  );
}

/** A switch drawn as a console key. On is shown by a filled shape, a pressed key and the word, not by color alone. */
export function Toggle({ on, label, onText = "ON", offText = "OFF", onChange, warn = false, title }: {
  on: boolean; label: string; onText?: string; offText?: string; onChange: (next: boolean) => void; warn?: boolean; title?: string;
}) {
  return (
    <button type="button" className={`btn btn-sm ${on && warn ? "tone-amber" : ""}`} aria-pressed={on} onClick={() => onChange(!on)} title={title}>
      <span className={on ? (warn ? "text-amber" : "text-emerald") : "text-ink-3"}><Glyph kind={on ? "ok" : "off"} /></span>
      <span>{label}</span>
      <span className={on ? "text-ink" : "text-ink-3"}>{on ? onText : offText}</span>
    </button>
  );
}

export function Region({ title, aside, children, className = "", dim = false }: { title: ReactNode; aside?: ReactNode; children: ReactNode; className?: string; dim?: boolean }) {
  return (
    <section className={`region ${className}`}>
      <header className="region-head">
        <h2 className="label text-ink-2 m-0">{title}</h2>
        {aside}
      </header>
      <div className={`region-body transition-opacity duration-200 ${dim ? "opacity-45" : ""}`}>{children}</div>
    </section>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="px-3.5 py-6 text-sm text-ink-2">
      <div className="label mb-1">{title}</div>
      {children}
    </div>
  );
}

export function Notice({ tone, children }: { tone: Tone; children: ReactNode }) {
  return (
    <div className={`flex items-start gap-2 border px-3 py-2 text-sm rounded-sm ${toneClass[tone]}`} role={tone === "crimson" ? "alert" : "status"}>
      <span className="mt-[5px]"><Glyph kind={glyphFor[tone]} /></span>
      <div className="text-ink">{children}</div>
    </div>
  );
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
