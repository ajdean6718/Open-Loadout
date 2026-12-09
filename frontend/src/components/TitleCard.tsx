import { useEffect, useState } from "react";
import sky from "../art/title-sky.svg?raw";
import palm from "../art/title-palm.svg?raw";
import room from "../art/title-room.svg?raw";

// The art is our own drawing, bundled with the app. It is placed as it is, back to front.
const ART = { __html: sky + palm + room };

const SEEN = "overwatch.title";
const MIN_MS = 1400; // how long the title stays on the first visit of a session
const SLOW_MS = 6000; // after this long with no link, say so plainly

function seenThisSession() {
  try {
    return sessionStorage.getItem(SEEN) === "1";
  } catch {
    return false;
  }
}

/**
 * The opening card. It is the whole screen until the Mac answers, then it shows "On the line"
 * for a beat (first visit of a session only) and gets out of the way. Any key or tap skips it.
 * On later visits the words wait a moment before showing, so a quick reload does not flash them.
 */
export function TitleCard({ ready }: { ready: boolean }) {
  const [first] = useState(() => !seenThisSession());
  const [held, setHeld] = useState(first);
  const [slow, setSlow] = useState(false);
  const [gone, setGone] = useState(false);
  const leaving = ready && !held;

  useEffect(() => {
    if (!first) return;
    const t = setTimeout(() => setHeld(false), MIN_MS);
    return () => clearTimeout(t);
  }, [first]);

  useEffect(() => {
    if (ready) return setSlow(false);
    const t = setTimeout(() => setSlow(true), SLOW_MS);
    return () => clearTimeout(t);
  }, [ready]);

  useEffect(() => {
    if (!leaving) return;
    try {
      sessionStorage.setItem(SEEN, "1");
    } catch {
      /* private browsing: the title simply shows again next time */
    }
    const t = setTimeout(() => setGone(true), 450);
    return () => clearTimeout(t);
  }, [leaving]);

  // While the card is up it owns the keyboard, so Space skips instead of opening the mic.
  useEffect(() => {
    if (gone || leaving) return;
    const key = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || e.key === "Tab") return;
      e.stopImmediatePropagation();
      if (ready) {
        e.preventDefault();
        setHeld(false);
      }
    };
    window.addEventListener("keydown", key, true);
    return () => window.removeEventListener("keydown", key, true);
  }, [gone, leaving, ready]);

  if (gone) return null;
  const state = ready ? "ready" : slow ? "unreachable" : "connecting";

  return (
    <div className="title" data-state={state} data-first={first || undefined} data-leaving={leaving || undefined} onClick={() => ready && setHeld(false)}>
      <div className="title-art" role="img" aria-label="The Chair, seen from behind in a headset at three glowing monitors, looking out over a coastal city at dusk" dangerouslySetInnerHTML={ART} />
      <div className="title-copy">
        <h1 className="title-name">OVERWATCH</h1>
        <p className="title-sub">The man in the chair</p>
        <div className="title-status" role="status" aria-live="polite">
          {state === "unreachable" ? (
            <div className="title-alert">
              <p className="title-line"><span className="title-mark" aria-hidden="true" />Can't reach the Mac.</p>
              <p className="title-help">Check that OVERWATCH is running on the Mac and that this device is on the same Wi-Fi. This screen will connect by itself.</p>
            </div>
          ) : (
            <>
              <p className="title-line">{state === "ready" ? <><span className="title-mark" aria-hidden="true" />On the line.</> : "Connecting to the Chair..."}</p>
              <div className="title-bar" aria-hidden="true"><i /></div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
