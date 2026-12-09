import { CallPanel } from "../components/CallPanel";
import { Cash } from "../components/Cash";
import { ChairLine } from "../components/ChairLine";
import { GotYou } from "../components/GotYou";
import { LiveView } from "../components/LiveView";
import { Radar } from "../components/Radar";
import { CopsKnow, Scanner } from "../components/Scanner";
import { TalkBar } from "../components/TalkBar";

/**
 * ON THE LINE: your side of the call. His line is the loud thing, he is watching your picture,
 * and around it sits what he knows and what he is handling. The styles place these for each screen size.
 */
export function Deck({ onBoard }: { onBoard: () => void }) {
  return (
    <div className="deck">
      <CallPanel />
      <div className="deck-mid">
        <ChairLine />
        <LiveView />
        <TalkBar />
      </div>
      <div className="deck-right">
        <Scanner />
        <CopsKnow />
        <Cash />
        <Radar onBoard={onBoard} />
      </div>
      <GotYou />
    </div>
  );
}
