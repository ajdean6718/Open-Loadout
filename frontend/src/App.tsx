import { useEffect, useState } from "react";
import { TopBar, type View } from "./components/TopBar";
import { SettingsDrawer } from "./components/SettingsDrawer";
import { Deck } from "./views/Deck";
import { Tracker } from "./views/Tracker";
import { Vault } from "./views/Vault";
import { Setup } from "./views/Setup";
import { onSpeak, useStore } from "./lib/store";
import { speakLocally } from "./lib/audio";

const VIEWS: View[] = ["deck", "tracker", "vault", "setup"];

function viewFromHash(): View {
  const h = location.hash.replace("#", "") as View;
  return VIEWS.includes(h) ? h : "deck";
}

export function App() {
  const [view, setView] = useState<View>(viewFromHash);
  const [drawer, setDrawer] = useState(false);
  const ready = useStore((s) => s.state !== null);
  const connected = useStore((s) => s.connected);
  const heat = useStore((s) => (s.state?.obs.wanted_level ?? 0) > 0 && !!s.state?.feed.alive);

  useEffect(() => {
    const onHash = () => setView(viewFromHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  useEffect(() => onSpeak(speakLocally), []);

  const go = (v: View) => {
    location.hash = v;
    setView(v);
  };

  if (!ready) {
    return (
      <main className="grid h-full place-items-center p-8">
        <div className="max-w-sm">
          <div className="data text-lg tracking-[0.2em]">OVERWATCH</div>
          <p className="label mt-3">{connected ? "Loading the deck" : "Reaching the Mac"}</p>
          <p className="mt-2 text-sm text-ink-2">
            {connected ? "One moment." : "If this stays here, check that the server is running on the Mac and that this device is on the same Wi-Fi."}
          </p>
        </div>
      </main>
    );
  }

  return (
    <div className="flex min-h-full flex-col lg:h-full" data-heat={heat || undefined}>
      <TopBar view={view} onView={go} onSettings={() => setDrawer(true)} />
      <main className="flex min-h-0 flex-1 flex-col">
        {view === "deck" && <Deck />}
        {view === "tracker" && <Tracker />}
        {view === "vault" && <Vault />}
        {view === "setup" && <Setup />}
      </main>
      {drawer && <SettingsDrawer onClose={() => setDrawer(false)} onSetup={() => { setDrawer(false); go("setup"); }} />}
    </div>
  );
}
