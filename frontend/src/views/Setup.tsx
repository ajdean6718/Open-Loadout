import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { api, money } from "../lib/api";
import { audioSnapshot, audioSubscribe, setOpenMic, startMic, stopMic, testTone } from "../lib/audio";
import { useStore } from "../lib/store";
import type { RoiBox } from "../lib/types";
import { ROI_META, RoiEditor } from "../components/RoiEditor";
import { SourcePicker } from "../components/SourcePicker";
import { Glyph, Notice, Pill, Region, useAction, useLoad } from "../components/ui";

type StepId = "source" | "calibrate" | "lights" | "voice";

function SourceStep() {
  const feed = useStore((s) => s.state!.feed);
  return (
    <div className="grid min-h-0 flex-1 gap-px bg-line xl:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <Region title="1. Pick the video source"><SourcePicker /></Region>
      <Region title="Live preview" aside={<span className="label data">{feed.alive ? `${feed.width}x${feed.height} at ${Math.round(feed.fps ?? 0)} fps` : "no picture"}</span>}>
        <div className="p-3.5">
          <img src="/api/feed/mjpeg?w=960&fps=6" alt="Live picture from the chosen video source" className="aspect-video w-full border border-line-strong bg-sunken object-contain" />
          <p className="m-0 mt-2 max-w-[62ch] text-sm text-ink-2">You should see the game here. If it is black, check the HDMI cable or the Remote Play window, then press Test on the source.</p>
        </div>
      </Region>
    </div>
  );
}

function CalibrateStep() {
  const obs = useStore((s) => s.state!.obs);
  const engines = useStore((s) => s.state!.engines);
  const loaded = useLoad<{ rois: Record<string, RoiBox>; customized: boolean }>(() => api.get("/api/rois"), []);
  const [rois, setRois] = useState<Record<string, RoiBox> | null>(null);
  const [active, setActive] = useState("wanted");
  const [dirty, setDirty] = useState(false);
  const [saved, setSaved] = useState(false);
  const map = useRef<HTMLInputElement>(null);
  const { run, busy, error } = useAction();
  useEffect(() => { if (loaded.data && !dirty) setRois(loaded.data.rois); }, [loaded.data, dirty]);

  const save = () => run("save", async () => { await api.put("/api/rois", { rois }); setDirty(false); setSaved(true); loaded.reload(); });
  const reset = () => run("reset", async () => { const d = await api.del("/api/rois"); setRois(d.rois); setDirty(false); setSaved(false); loaded.reload(); });
  const reads: [string, string, boolean][] = [
    ["wanted", `${obs.wanted_level} star${obs.wanted_level === 1 ? "" : "s"}`, true],
    ["zone", obs.zone ? `${obs.zone}${obs.street ? ", " + obs.street : ""}` : "not read", !!obs.zone],
    ["cash", obs.cash != null ? money(obs.cash) : "not read", obs.cash != null],
    ["pause", obs.paused ? "paused" : "not paused", true],
    ["minimap", engines.gps === "locked" ? "position locked" : engines.gps === "searching" ? "searching" : "no map loaded", engines.gps === "locked"],
    ["banner", "reads when a banner shows", true],
  ];

  return (
    <div className="grid min-h-0 flex-1 gap-px bg-line xl:grid-cols-[minmax(0,1.7fr)_minmax(19rem,1fr)]">
      <Region title="2. Line the boxes up with the HUD" aside={<span className="label">{dirty ? "Unsaved changes" : loaded.data?.customized ? "Your calibration" : "Default layout"}</span>}>
        <div className="p-3.5">
          {loaded.error && <Notice tone="crimson">{loaded.error}</Notice>}
          {rois && <RoiEditor rois={rois} active={active} onActive={setActive} onChange={(next) => { setRois(next); setDirty(true); setSaved(false); }} />}
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <button type="button" className="btn btn-primary" disabled={!dirty || busy !== null} onClick={() => void save()}>{busy === "save" ? "Saving" : "Save calibration"}</button>
            <button type="button" className="btn" disabled={busy !== null || (!dirty && !loaded.data?.customized)} onClick={() => void reset()}>Reset to defaults</button>
            {saved && <span className="label text-emerald" role="status">Saved. The watcher is using the new boxes.</span>}
            {error && <span className="text-sm text-crimson" role="alert">{error}</span>}
          </div>
          <p className="m-0 mt-2 max-w-[70ch] text-sm text-ink-2">Drag a box to move it and drag its corner to resize. Keep each box tight around its HUD element. The readings on the right update as soon as you save.</p>
        </div>
      </Region>
      <Region title="What the watcher reads">
        <ul className="m-0 list-none p-0">
          {reads.map(([key, value, ok]) => (
            <li key={key}>
              <button type="button" className={`row w-full text-left ${active === key ? "bg-raised" : "hover:bg-raised"}`} aria-pressed={active === key} onClick={() => setActive(key)}>
                <span className="block h-3 w-3 flex-none" style={{ background: ROI_META[key].color }} aria-hidden="true" />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm font-medium">{ROI_META[key].label}</span>
                  <span className="label block">{ROI_META[key].help}</span>
                </span>
                <span className={`data text-right text-sm ${ok ? "text-ink" : "text-amber"}`}>{value}</span>
              </button>
            </li>
          ))}
        </ul>
        <div className="border-t border-line p-3.5">
          <div className="label mb-1">Text reader: {engines.ocr === "none" ? "not installed" : engines.ocr}</div>
          {engines.ocr === "none" && <Notice tone="amber">No text reader was found, so zone, cash, pause and banners cannot be read. On the Mac, run ./start.sh again: it installs the Apple Vision reader.</Notice>}
          <div className="label mb-1 mt-3">Minimap GPS map: {engines.map === "user" ? "your map image" : engines.map === "synthetic" ? "built-in test map (mock only)" : "none yet"}</div>
          <p className="m-0 mb-2 text-sm text-ink-2">Optional. Add a full map image of Leonida and the minimap is matched against it for exact position and "ahead on your right" callouts. Without it the app uses zone names.</p>
          <button type="button" className="btn btn-sm" disabled={busy !== null} onClick={() => map.current?.click()}>{busy === "map" ? "Reading map" : "Upload map image"}</button>
          <input ref={map} type="file" accept="image/png,image/jpeg" className="sr-only" tabIndex={-1} aria-label="Map image"
            onChange={(e) => { const f = e.target.files?.[0]; if (f) { const form = new FormData(); form.append("file", f); void run("map", async () => { const r = await api.upload("/api/map", form); if (!r.ok) throw new Error(r.error); }); } e.target.value = ""; }} />
        </div>
      </Region>
    </div>
  );
}

function LightsStep() {
  const lights = useStore((s) => s.state!.lights);
  const [bridges, setBridges] = useState<{ id: string; ip: string }[] | null>(null);
  const [ip, setIp] = useState("");
  const [hint, setHint] = useState<string | null>(null);
  const rooms = useLoad<{ rooms: { group_id: string; name: string; kind: string }[]; selected?: string; error?: string }>(() => api.get("/api/hue/rooms"), [lights.configured]);
  const scenes = useLoad<{ scenes: { name: string; label: string }[] }>(() => api.get("/api/lights"), []);
  const { run, busy, error } = useAction();
  const hue = lights.adapters.find((a) => a.adapter === "hue");

  const discover = () => run("discover", async () => {
    const r = await api.get("/api/hue/discover");
    setBridges(r.bridges);
    if (r.bridges[0]) setIp(r.bridges[0].ip);
    setHint(r.bridges.length ? null : "No bridge answered. Type the bridge's IP address from the Hue app (Settings, My Hue system, Bridge).");
  });
  const pair = () => run("pair", async () => {
    const r = await api.post("/api/hue/pair", { ip });
    if (!r.ok) throw new Error(r.error);
    setHint("Paired. Now pick the room below.");
    rooms.reload();
  });

  return (
    <div className="grid min-h-0 flex-1 gap-px bg-line xl:grid-cols-2">
      <Region title="3. Pair the Hue bridge" aside={hue ? <Pill tone={hue.error ? "crimson" : "emerald"}>{hue.error ? "Unreachable" : "Paired"}</Pill> : <Pill glyph="off">Not paired</Pill>}>
        <ol className="m-0 list-none p-0">
          <li className="border-b border-line px-3.5 py-3">
            <div className="label mb-1.5">Step A: find the bridge</div>
            <div className="flex flex-wrap gap-1.5">
              <button type="button" className="btn" disabled={busy !== null} onClick={() => void discover()}>{busy === "discover" ? "Searching" : "Find my bridge"}</button>
              <label className="flex flex-1 items-center gap-2"><span className="label flex-none">IP</span><input className="field" value={ip} onChange={(e) => setIp(e.target.value.trim())} placeholder="192.168.1.20" inputMode="decimal" /></label>
            </div>
            {bridges && bridges.length > 1 && <p className="m-0 mt-1 text-sm text-ink-2">Found {bridges.length}: {bridges.map((b) => b.ip).join(", ")}</p>}
          </li>
          <li className="border-b border-line px-3.5 py-3">
            <div className="label mb-1.5">Step B: press the round button on the bridge, then pair within 30 seconds</div>
            <button type="button" className="btn btn-primary" disabled={!ip || busy !== null} onClick={() => void pair()}>{busy === "pair" ? "Pairing" : "Pair now"}</button>
          </li>
          <li className="px-3.5 py-3">
            <div className="label mb-1.5">Step C: choose the room with the TV</div>
            {rooms.data?.rooms.length ? (
              <ul className="m-0 flex list-none flex-wrap gap-1.5 p-0">
                {rooms.data.rooms.map((r) => (
                  <li key={r.group_id}>
                    <button type="button" className="btn btn-sm" aria-pressed={rooms.data?.selected === r.group_id} onClick={() => void run("room", () => api.post("/api/hue/select", { group_id: r.group_id, name: r.name })).then(rooms.reload)}>{r.name}</button>
                  </li>
                ))}
              </ul>
            ) : <p className="m-0 text-sm text-ink-2">{rooms.data?.error ?? "Rooms list here after pairing."}</p>}
          </li>
        </ol>
        <div className="px-3.5 pb-3.5">
          {error && <Notice tone="crimson">{error}</Notice>}
          {hint && !error && <Notice tone="info">{hint}</Notice>}
        </div>
        <p className="m-0 border-t border-line px-3.5 py-3 text-sm text-ink-2">Using Home Assistant instead? Add its address and a long-lived token in Settings. Scenes named scene.overwatch_wanted_chase, scene.overwatch_night_cruise and so on are triggered automatically.</p>
      </Region>
      <Region title="Test scenes" aside={<span className="label">Now: {lights.label || "none"}</span>}>
        {!lights.configured && <div className="p-3.5 pb-0"><Notice tone="info">No lights are paired, so scenes are only logged. You can still press these to see the log react.</Notice></div>}
        <div className="flex flex-wrap gap-1.5 p-3.5">
          {scenes.data?.scenes.map((sc) => (
            <button key={sc.name} type="button" className="btn" aria-pressed={lights.scene === sc.name} onClick={() => void run(sc.name, () => api.post("/api/lights/scene", { scene: sc.name }))}>{sc.label}</button>
          ))}
          <button type="button" className="btn btn-primary" onClick={() => void run("auto", () => api.post("/api/lights/scene", { scene: "auto" }))}>Back to auto</button>
        </div>
        <div className="label border-t border-line bg-raised px-3.5 py-1.5 text-ink-2">Scene log</div>
        <ul className="m-0 list-none p-0">
          {lights.log.length === 0 && <li className="px-3.5 py-2 text-sm text-ink-2">No scene changes yet.</li>}
          {lights.log.map((l, i) => (
            <li key={`${l.at}-${i}`} className="row text-sm">
              <span className="label data w-16 flex-none">{new Date(l.at * 1000).toLocaleTimeString("en-US", { hour12: false })}</span>
              <span className="font-medium">{l.label}</span>
              <span className="text-ink-2">{l.reason}</span>
              <span className="label ml-auto">{l.delivered.join(", ")}</span>
            </li>
          ))}
        </ul>
      </Region>
    </div>
  );
}

function VoiceStep() {
  const agent = useStore((s) => s.state!.agent);
  const a = useSyncExternalStore(audioSubscribe, audioSnapshot);
  const [key, setKey] = useState("");
  const [verdict, setVerdict] = useState<{ ok: boolean; model?: string; fallback?: boolean; error?: string } | null>(null);
  const [macAudio, setMacAudio] = useState<{ available: boolean; reason: string; devices: { name: string; inputs: number; outputs: number }[] } | null>(null);
  const { run, busy, error } = useAction();
  useEffect(() => { void api.get("/api/audio/devices").then(setMacAudio).catch(() => undefined); }, []);

  const saveKey = () => run("key", async () => {
    await api.put("/api/settings", { gemini_api_key: key });
    setKey("");
    setVerdict(await api.post("/api/agent/verify"));
  });

  return (
    <div className="grid min-h-0 flex-1 gap-px bg-line xl:grid-cols-2">
      <Region title="4. Connect the voice" aside={<Pill tone={agent.state === "live" ? "emerald" : agent.state === "error" ? "crimson" : "plain"} glyph={agent.state === "live" ? "ok" : agent.state === "error" ? "err" : "off"}>{agent.state === "live" ? `Live on ${agent.model}` : agent.configured ? agent.state : "No key yet"}</Pill>}>
        <div className="grid gap-3 p-3.5">
          <p className="m-0 max-w-[62ch] text-sm text-ink-2">The handler's voice runs on Gemini Live. Paste an API key from Google AI Studio. It is stored only on this Mac, in the data folder, and is never shown again.</p>
          <form className="flex gap-1.5" onSubmit={(e) => { e.preventDefault(); if (key) void saveKey(); }}>
            <label htmlFor="gkey" className="sr-only">Gemini API key</label>
            <input id="gkey" type="password" className="field" value={key} onChange={(e) => setKey(e.target.value.trim())} placeholder={agent.configured ? "A key is saved. Paste a new one to replace it." : "Paste your Gemini API key"} autoComplete="off" />
            <button type="submit" className="btn btn-primary" disabled={!key || busy !== null}>{busy === "key" ? "Checking" : "Save and verify"}</button>
          </form>
          <div className="flex flex-wrap gap-1.5">
            <button type="button" className="btn" disabled={!agent.configured || busy !== null} onClick={() => void run("verify", async () => setVerdict(await api.post("/api/agent/verify")))}>{busy === "verify" ? "Checking" : "Verify saved key"}</button>
            <button type="button" className="btn" disabled={!agent.configured || busy !== null} onClick={() => void run("restart", () => api.post("/api/agent/restart"))}>Reconnect</button>
          </div>
          {verdict && (verdict.ok
            ? <Notice tone={verdict.fallback ? "amber" : "emerald"}>Key works. Connected on {verdict.model}.{verdict.fallback ? " The main model was not available to this key, so the fallback model is in use. Proactive video needs the main model." : ""}</Notice>
            : <Notice tone="crimson">The key did not work: {verdict.error}</Notice>)}
          {agent.error && agent.state !== "live" && !verdict && <Notice tone="amber">Last connection problem: {agent.error}</Notice>}
          {error && <Notice tone="crimson">{error}</Notice>}
          {!agent.configured && <Notice tone="info">Without a key the co-pilot still runs: callouts appear on the deck, typed commands work, and this device can read callouts aloud.</Notice>}
        </div>
      </Region>
      <Region title="Mic and speaker check">
        <ul className="m-0 list-none p-0">
          <li className="border-b border-line px-3.5 py-3">
            <div className="label mb-1.5">Speaker on this device</div>
            <button type="button" className="btn" onClick={testTone}>Play test tone</button>
            <p className="m-0 mt-1 text-sm text-ink-2">You should hear a short beep. If not, check this device's volume and silent switch.</p>
          </li>
          <li className="border-b border-line px-3.5 py-3">
            <div className="label mb-1.5">Microphone on this device</div>
            <div className="flex flex-wrap items-center gap-2">
              {a.mic === "live"
                ? <button type="button" className="btn" onClick={() => { void setOpenMic(false); stopMic(); }}>Stop mic check</button>
                : <button type="button" className="btn" onClick={() => void startMic().then((ok) => { if (ok) void setOpenMic(true); })}>Start mic check</button>}
              <span className="flex h-3 w-40 bg-line" role="meter" aria-label="Microphone level" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(a.micLevel * 100)}>
                <span className="block h-full origin-left bg-emerald" style={{ width: `${Math.round(a.micLevel * 100)}%` }} />
              </span>
              <span className="label">{a.mic === "live" ? "Speak: the bar should move" : a.mic}</span>
            </div>
            {a.error && <div className="mt-2"><Notice tone="amber">{a.error} On an iPad or phone, open the https address that start.sh --https prints, or use the Mac's own microphone below.</Notice></div>}
          </li>
          <li className="px-3.5 py-3">
            <div className="label mb-1.5">Mac microphone and speakers</div>
            <div className="flex flex-wrap items-center gap-2">
              <button type="button" className="btn" aria-pressed={agent.local_audio.running} disabled={!macAudio?.available || busy !== null}
                onClick={() => void run("mac", () => api.put("/api/settings", { local_audio: !agent.local_audio.running }))}>
                <Glyph kind={agent.local_audio.running ? "ok" : "off"} />{agent.local_audio.running ? "On" : "Off"}
              </button>
              <span className="label">{macAudio == null ? "Checking" : macAudio.available ? `${macAudio.devices.length} audio devices on the Mac` : "Not available on this machine"}</span>
            </div>
            <p className="m-0 mt-1 max-w-[62ch] text-sm text-ink-2">Use this when the Mac sits near the couch, or with a USB speakerphone plugged into it. Then no browser needs microphone access at all.</p>
            {agent.local_audio.error && <div className="mt-2"><Notice tone="amber">{agent.local_audio.error}</Notice></div>}
          </li>
        </ul>
      </Region>
    </div>
  );
}

export function Setup() {
  const s = useStore((x) => x.state)!;
  const [step, setStep] = useState<StepId>("source");
  const steps: { id: StepId; label: string; done: boolean; note: string }[] = [
    { id: "source", label: "Video source", done: s.feed.alive && !s.feed.synthetic && !s.feed.fallback_reason, note: s.feed.synthetic ? "Mock frames" : s.feed.alive ? "Picture OK" : "No picture" },
    { id: "calibrate", label: "Calibrate HUD", done: !!s.obs.zone && s.engines.ocr !== "none", note: s.obs.zone ? "Reading the HUD" : "Not reading yet" },
    { id: "lights", label: "Room lights", done: s.lights.configured, note: s.lights.configured ? "Paired" : "Optional" },
    { id: "voice", label: "Voice", done: s.agent.state === "live", note: s.agent.state === "live" ? "Live" : s.agent.configured ? "Key saved" : "No key" },
  ];
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <nav aria-label="Setup steps" className="border-b border-line bg-surface">
        <ol className="m-0 grid list-none grid-cols-2 gap-px bg-line p-0 md:grid-cols-4">
          {steps.map((st, i) => (
            <li key={st.id} className="bg-surface">
              <button type="button" className={`flex w-full items-center gap-2.5 px-3.5 py-2.5 text-left transition-colors duration-150 ${step === st.id ? "bg-raised shadow-[inset_0_-2px_0_var(--color-ink)]" : "hover:bg-raised"}`} aria-current={step === st.id ? "step" : undefined} onClick={() => setStep(st.id)}>
                <span className={`data grid h-6 w-6 flex-none place-items-center border text-xs ${st.done ? "border-emerald text-emerald" : "border-line-strong text-ink-2"}`}>{i + 1}</span>
                <span className="min-w-0">
                  <span className="block text-sm font-semibold">{st.label}</span>
                  <span className={`label block ${st.done ? "text-emerald" : ""}`}>{st.done ? "Done: " : ""}{st.note}</span>
                </span>
              </button>
            </li>
          ))}
        </ol>
      </nav>
      {step === "source" && <SourceStep />}
      {step === "calibrate" && <CalibrateStep />}
      {step === "lights" && <LightsStep />}
      {step === "voice" && <VoiceStep />}
    </div>
  );
}
