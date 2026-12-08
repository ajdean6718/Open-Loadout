import { Comms } from "../components/Comms";
import { Intel } from "../components/Intel";
import { MockBar } from "../components/MockBar";
import { NowBand } from "../components/NowBand";
import { ProfilePanel } from "../components/ProfilePanel";

export function Deck() {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <NowBand />
      <div className="grid min-h-0 flex-1 gap-px bg-line lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)_minmax(0,1fr)]">
        <Comms />
        <ProfilePanel />
        <Intel />
      </div>
      <MockBar />
    </div>
  );
}
