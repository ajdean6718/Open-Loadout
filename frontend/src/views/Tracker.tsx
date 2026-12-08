import { useMemo, useRef, useState } from "react";
import { api, categoryLabel } from "../lib/api";
import { useStore } from "../lib/store";
import type { Item } from "../lib/types";
import { CheckBox } from "../components/Intel";
import { Empty, Notice, Region, useAction, useLoad } from "../components/ui";

interface Meta {
  regions: { slug: string; name: string; blurb: string }[];
  categories: Record<string, string>;
  stats: { total: number; found: number; percent: number; by_region: { region: string; category: string; total: number; found: number | null }[]; counts: Record<string, number>; tracked: string[] };
}
interface Hit { ref_type: string; ref_id: string; category: string; title: string; snippet: string; record: Record<string, any> | null }
interface ImportResult { files: { file: string; error?: string; items?: number; docs?: number; missions?: number; zones?: number; skipped?: number; warnings?: string[] }[]; total: Record<string, any> }

function Bar({ found, total }: { found: number; total: number }) {
  const pct = total ? (found / total) * 100 : 0;
  return (
    <span className="block h-1.5 w-full bg-line" role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={found}>
      <span className="block h-full origin-left bg-emerald" style={{ width: `${pct}%` }} />
    </span>
  );
}

/** FTS snippets mark matches with [brackets]. Render those as highlights. */
function Snippet({ text }: { text: string }) {
  const parts = text.split(/(\[[^\]]*\])/g);
  return <>{parts.map((p, i) => (p.startsWith("[") && p.endsWith("]") ? <mark key={i} className="bg-amber-dim text-amber">{p.slice(1, -1)}</mark> : <span key={i}>{p}</span>))}</>;
}

function Importer({ onDone }: { onDone: () => void }) {
  const [over, setOver] = useState(false);
  const [result, setResult] = useState<ImportResult | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const { run, busy, error } = useAction();
  const send = (files: FileList | File[]) => {
    const list = Array.from(files);
    if (!list.length) return;
    const form = new FormData();
    list.forEach((f) => form.append("files", f));
    void run("import", async () => {
      setResult(await api.upload("/api/kb/import", form));
      onDone();
    });
  };
  return (
    <div className="border-b border-line p-3.5">
      <div
        className={`grid place-items-center gap-1 border border-dashed px-3 py-5 text-center transition-colors duration-150 ${over ? "border-emerald bg-emerald-dim" : "border-line-strong bg-sunken"}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); send(e.dataTransfer.files); }}
      >
        <span className="label text-ink-2">{busy ? "Importing" : "Drop files to import"}</span>
        <span className="text-sm text-ink-2">Map marker exports (JSON or CSV) and wiki notes (Markdown).</span>
        <button type="button" className="btn btn-sm mt-1" onClick={() => picker.current?.click()} disabled={!!busy}>Choose files</button>
        <input ref={picker} type="file" multiple accept=".json,.geojson,.csv,.md,.markdown,.txt" className="sr-only" tabIndex={-1} aria-label="Files to import" onChange={(e) => { if (e.target.files) send(e.target.files); e.target.value = ""; }} />
      </div>
      {error && <div className="mt-2"><Notice tone="crimson">{error}</Notice></div>}
      {result && (
        <ul className="m-0 mt-2 list-none p-0 text-sm">
          {result.files.map((f) => (
            <li key={f.file} className="border-t border-line py-1.5 first:border-t-0">
              <span className="data">{f.file}</span>{" "}
              {f.error
                ? <span className="text-crimson">Failed: {f.error}</span>
                : <span className="text-ink-2">{f.items ?? 0} places, {f.docs ?? 0} notes, {f.missions ?? 0} mission briefs, {f.zones ?? 0} new zones{f.skipped ? `, ${f.skipped} skipped` : ""}</span>}
              {f.warnings?.slice(0, 2).map((w) => <div key={w} className="text-xs text-amber">{w}</div>)}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function Tracker() {
  const version = useStore((s) => s.dataVersion);
  const [region, setRegion] = useState("");
  const [category, setCategory] = useState("");
  const [status, setStatus] = useState<"all" | "open" | "found">("open");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const meta = useLoad<Meta>(() => api.get("/api/kb/meta"), [version]);
  const items = useLoad<{ total: number; items: Item[] }>(() => {
    const p = new URLSearchParams({ limit: "400" });
    if (region) p.set("region", region);
    if (category) p.set("category", category);
    if (status !== "all") p.set("found", String(status === "found"));
    return api.get(`/api/kb/items?${p}`);
  }, [region, category, status, version]);
  const hits = useLoad<{ results: Hit[] }>(() => (query ? api.get(`/api/kb/search?q=${encodeURIComponent(query)}`) : Promise.resolve({ results: [] })), [query, version]);

  const byRegion = useMemo(() => {
    const out = new Map<string, { found: number; total: number }>();
    meta.data?.stats.by_region.forEach((r) => {
      const cur = out.get(r.region) ?? { found: 0, total: 0 };
      out.set(r.region, { found: cur.found + (r.found ?? 0), total: cur.total + r.total });
    });
    return out;
  }, [meta.data]);

  const stats = meta.data?.stats;
  return (
    <div className="grid min-h-0 flex-1 gap-px bg-line lg:grid-cols-[17rem_minmax(0,1fr)_22rem]">
      <Region title="100% tracker" aside={stats && <span className="label data">{stats.percent}%</span>}>
        {stats && (
          <div className="border-b border-line px-3.5 py-3">
            <div className="data text-xl font-semibold">{stats.found}<span className="text-ink-3"> / {stats.total}</span></div>
            <div className="label mb-1.5 mt-0.5">Tracked pickups found</div>
            <Bar found={stats.found} total={stats.total} />
          </div>
        )}
        <div className="label px-3.5 pb-1 pt-3">Region</div>
        <ul className="m-0 list-none p-0">
          <li>
            <button type="button" className={`row w-full text-left text-sm ${region === "" ? "bg-raised" : "hover:bg-raised"}`} aria-pressed={region === ""} onClick={() => setRegion("")}>All regions</button>
          </li>
          {meta.data?.regions.map((r) => {
            const p = byRegion.get(r.name) ?? { found: 0, total: 0 };
            return (
              <li key={r.slug}>
                <button type="button" title={r.blurb} className={`row w-full flex-col !items-stretch !gap-1 text-left ${region === r.name ? "bg-raised" : "hover:bg-raised"}`} aria-pressed={region === r.name} onClick={() => setRegion(region === r.name ? "" : r.name)}>
                  <span className="flex justify-between text-sm"><span>{r.name}</span><span className="data text-ink-2">{p.found}/{p.total}</span></span>
                  <Bar found={p.found} total={p.total} />
                </button>
              </li>
            );
          })}
        </ul>
        <div className="grid gap-2 border-t border-line px-3.5 py-3">
          <label className="flex flex-col gap-1">
            <span className="label">Category</span>
            <select className="field" value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="">All categories</option>
              {Object.keys(meta.data?.categories ?? {}).map((c) => <option key={c} value={c}>{categoryLabel(c)}</option>)}
            </select>
          </label>
          <div role="group" aria-label="Status" className="flex gap-1">
            {(["open", "found", "all"] as const).map((s) => (
              <button key={s} type="button" className="btn btn-sm flex-1" aria-pressed={status === s} onClick={() => setStatus(s)}>{s === "open" ? "Unchecked" : s === "found" ? "Found" : "All"}</button>
            ))}
          </div>
        </div>
      </Region>

      <Region title="Collectibles and places" aside={<span className="label data">{items.data ? `${items.data.items.length} of ${items.data.total}` : ""}</span>}>
        {items.error && <div className="p-3.5"><Notice tone="crimson">{items.error}</Notice></div>}
        {items.loading && !items.data && <Empty title="Loading the board" />}
        {items.data && items.data.items.length === 0 && (
          <Empty title="Nothing matches">{status === "open" ? "Everything in this filter is checked off." : "Try a different region, category or status."}</Empty>
        )}
        <ul className="m-0 list-none p-0">
          {items.data?.items.map((item) => (
            <li key={item.id} className={`row items-start ${item.found ? "opacity-60" : ""}`}>
              <div className="pt-0.5"><CheckBox item={item} onDone={items.reload} /></div>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-baseline gap-x-2">
                  <span className={`text-sm font-medium ${item.found ? "line-through" : ""}`}>{item.name}</span>
                  <span className="label">{categoryLabel(item.category)}</span>
                  {!item.verified && <span className="label text-amber" title="Starter sample entry. Position is not verified.">Sample</span>}
                </div>
                <div className="data text-xs text-ink-2">{[item.zone, item.region].filter(Boolean).join(" / ")}{item.x != null ? `  (${Math.round(item.x)}, ${Math.round(item.y ?? 0)})` : ""}</div>
                {item.notes && <div className="mt-0.5 text-xs text-ink-3">{item.notes}</div>}
              </div>
            </li>
          ))}
        </ul>
      </Region>

      <Region title="Knowledge base">
        <form className="flex gap-1.5 border-b border-line p-3.5" onSubmit={(e) => { e.preventDefault(); setQuery(q.trim()); }}>
          <label htmlFor="kb-q" className="sr-only">Search the knowledge base</label>
          <input id="kb-q" className="field" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search tips, missions, places" />
          <button type="submit" className="btn" disabled={!q.trim()}>Search</button>
        </form>
        {query && (
          <div className="border-b border-line">
            <div className="flex items-center justify-between px-3.5 py-1.5">
              <span className="label">{hits.loading ? "Searching" : `${hits.data?.results.length ?? 0} results for "${query}"`}</span>
              <button type="button" className="btn btn-sm btn-ghost" onClick={() => { setQuery(""); setQ(""); }}>Clear</button>
            </div>
            {hits.error && <div className="px-3.5 pb-2"><Notice tone="crimson">{hits.error}</Notice></div>}
            {!hits.loading && hits.data?.results.length === 0 && <Empty title="Nothing on file">Try fewer words, or import notes that cover it.</Empty>}
            <ul className="m-0 list-none p-0">
              {hits.data?.results.map((h) => (
                <li key={`${h.ref_type}-${h.ref_id}`} className="border-t border-line px-3.5 py-2">
                  <div className="flex items-baseline gap-2"><span className="text-sm font-medium">{h.title}</span><span className="label">{h.ref_type === "item" ? categoryLabel(h.category) : h.category || h.ref_type}</span></div>
                  <p className="m-0 mt-0.5 text-xs text-ink-2"><Snippet text={h.snippet} /></p>
                </li>
              ))}
            </ul>
          </div>
        )}
        <Importer onDone={() => { meta.reload(); items.reload(); }} />
        {stats && (
          <dl className="m-0 grid grid-cols-2 gap-x-3 gap-y-1 px-3.5 py-3 text-sm">
            {[["Places and pickups", stats.counts.items], ["Mission briefs", stats.counts.missions], ["Notes and tips", stats.counts.docs], ["Zones", stats.counts.zones]].map(([k, v]) => (
              <div key={k} className="contents"><dt className="text-ink-2">{k}</dt><dd className="data m-0 text-right">{v}</dd></div>
            ))}
          </dl>
        )}
        {stats && stats.counts.sample_items > 0 && (
          <div className="px-3.5 pb-3.5"><Notice tone="amber">{stats.counts.sample_items} entries are starter samples so the app works on day one. Their positions are not verified. Import a real marker export to replace them.</Notice></div>
        )}
      </Region>
    </div>
  );
}
