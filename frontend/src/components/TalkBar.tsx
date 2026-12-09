import { useEffect, useRef, useSyncExternalStore } from "react";
import { api } from "../lib/api";
import { audioSnapshot, audioSubscribe, setTalking } from "../lib/audio";
import { useClipFlash, useStore } from "../lib/store";

const clip = () => void api.post("/api/clips", { label: "" }).catch(() => undefined);
const focusSay = () => document.getElementById("say")?.focus();

/** The two things you do most: talk to the Chair and save a clip. Keys: hold Space, C, and / to type. */
export function TalkBar() {
  const cloud = useStore((s) => s.state!.agent.state === "live");
  const micMuted = useStore((s) => s.state!.toggles.mic_muted);
  const clipper = useStore((s) => s.state!.clipper);
  const a = useSyncExternalStore(audioSubscribe, audioSnapshot);
  const clipped = useClipFlash();
  const canTalk = cloud && !micMuted;
  const can = useRef(canTalk);
  can.current = canTalk;

  // Keyboard: hold Space to talk, / to type, C to clip. Ignored while typing in a field.
  useEffect(() => {
    const typing = (e: KeyboardEvent) => e.target instanceof HTMLElement && /INPUT|TEXTAREA|SELECT/.test(e.target.tagName);
    const down = (e: KeyboardEvent) => {
      if (typing(e) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.code === "Space") {
        if (!can.current) return; // no voice: leave Space to whatever has focus
        e.preventDefault();
        if (!e.repeat) void setTalking(true);
      } else if (e.key === "/") {
        e.preventDefault();
        focusSay();
      } else if (e.key.toLowerCase() === "c" && !e.repeat) {
        clip();
      }
    };
    const up = (e: KeyboardEvent) => {
      if (e.code === "Space" && !typing(e)) void setTalking(false);
    };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
    };
  }, []);

  const clipReady = clipper.running && clipper.buffered_seconds >= 4;
  const ready = Math.round(Math.min(clipper.buffered_seconds, clipper.clip_seconds));
  // Each button gets a long note (shown where there is room) and a short word (shown on a phone).
  const [clipNote, clipShort] = clipper.error ? [clipper.error, "Clips down"]
    : !clipper.available ? ["Clips are off. ffmpeg is not installed on the Mac.", "Clips off"]
    : !clipper.running ? ["The clip buffer is off.", "Buffer off"]
    : clipReady ? [`Saves the last ${ready} seconds.`, `Last ${ready} s`]
    : ["The clip buffer is still filling.", "Buffer filling"];
  const talkWord = a.open ? "Mic open" : a.talking ? "Transmitting" : micMuted ? "Mic muted" : "Hold to talk";
  const talkNote = !cloud ? "The voice is off, so this takes you to the typing box." : micMuted ? "The mic is muted. Turn it on in the call panel." : a.open ? "The mic is open. He hears you without the button." : "Hold it down while you talk.";

  return (
    <div className="talk">
      <div className="talk-cell talk-cell-main">
        {cloud ? (
          <button
            type="button"
            className="btn btn-primary talk-btn"
            disabled={micMuted}
            aria-pressed={a.talking || a.open}
            onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); void setTalking(true); }}
            onPointerUp={() => void setTalking(false)}
            onPointerCancel={() => void setTalking(false)}
            onKeyDown={(e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); void setTalking(true); } }}
            onKeyUp={(e) => { if (e.key === " " || e.key === "Enter") { e.preventDefault(); void setTalking(false); } }}
            onContextMenu={(e) => e.preventDefault()}
          >
            <span className="talk-word">{talkWord}</span>
            <kbd>Space</kbd>
          </button>
        ) : (
          <button type="button" className="btn btn-primary talk-btn" onClick={focusSay}>
            <span className="talk-word">Type to the Chair</span>
            <kbd>/</kbd>
          </button>
        )}
        <p className="talk-note">{talkNote}</p>
      </div>
      <div className="talk-cell">
        <button type="button" className="btn talk-btn" disabled={!clipReady} onClick={clip} title={clipNote}>
          <span className="talk-word">{clipped ? "Clipped" : "Clip that"}</span>
          <span className="talk-sub">{clipShort}</span>
          <kbd>C</kbd>
        </button>
        <p className="talk-note">{clipNote}</p>
      </div>
    </div>
  );
}
