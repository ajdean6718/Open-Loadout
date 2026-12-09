import { useEffect, useState } from "react";
import { Backdrop } from "./components/Backdrop";
import { SettingsDrawer } from "./components/SettingsDrawer";
import { TitleCard } from "./components/TitleCard";
import { StatusMarks, TopBar, type View } from "./components/TopBar";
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

  return (
    <>
      <Backdrop />
      {ready && (
        <div className="app" data-view={view} data-heat={heat || undefined}>
          <TopBar view={view} onView={go} onSettings={() => setDrawer(true)} />
          <main className="main">
            {view === "deck" && <Deck onBoard={() => go("tracker")} />}
            {view === "tracker" && <Tracker />}
            {view === "vault" && <Vault />}
            {view === "setup" && <Setup />}
          </main>
          <StatusMarks className="foot-marks" />
          {drawer && <SettingsDrawer onClose={() => setDrawer(false)} onSetup={() => { setDrawer(false); go("setup"); }} />}
        </div>
      )}
      <TitleCard ready={ready} />
    </>
  );
}
