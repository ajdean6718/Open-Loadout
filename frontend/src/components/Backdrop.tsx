import { useEffect, useRef, useState } from "react";
import { useStore } from "../lib/store";

const EVERY_MS = 1500;
const CALM = 0.38; // the brightest a spot behind the screen may be (0 to 1) for white text to stay readable
const MIN_SHADE = 0.3;
const MAX_SHADE = 0.66;

/** How dark the shade must be for this frame: bright pictures get more, dark ones keep their colour. */
async function shadeFor(blob: Blob): Promise<number | null> {
  try {
    const bmp = await createImageBitmap(blob);
    const c = document.createElement("canvas");
    c.width = 16;
    c.height = 9;
    const g = c.getContext("2d", { willReadFrequently: true });
    if (!g) return null;
    g.drawImage(bmp, 0, 0, 16, 9);
    bmp.close();
    const px = g.getImageData(0, 0, 16, 9).data;
    let peak = 0;
    for (let i = 0; i < px.length; i += 4) peak = Math.max(peak, (0.2126 * px[i] + 0.7152 * px[i + 1] + 0.0722 * px[i + 2]) / 255);
    return Math.min(MAX_SHADE, Math.max(MIN_SHADE, 1 - CALM / Math.max(peak, 0.01)));
  } catch {
    return null;
  }
}

/**
 * The game picture behind every screen, blurred and darkened until any picture is calm.
 * A tiny frame is pulled every second or two and cross-faded. With no picture it falls back to dusk art.
 */
export function Backdrop() {
  const alive = useStore((s) => !!s.state?.feed.alive);
  const heat = useStore((s) => (s.state?.obs.wanted_level ?? 0) > 0 && !!s.state?.feed.alive);
  const urls = useRef<[string | null, string | null]>([null, null]);
  const front = useRef(0);
  const [shade, setShade] = useState<number | null>(null);
  const [, redraw] = useState(0);

  useEffect(() => {
    if (!alive) return;
    let live = true;
    const pull = async () => {
      if (document.hidden) return;
      try {
        const res = await fetch("/api/feed/frame.jpg?w=160", { cache: "no-store" });
        if (!res.ok) return;
        const blob = await res.blob();
        const dark = await shadeFor(blob);
        const url = URL.createObjectURL(blob);
        if (!live) return URL.revokeObjectURL(url);
        if (dark != null) setShade(dark);
        const back = 1 - front.current;
        const old = urls.current[back];
        urls.current[back] = url;
        redraw((n) => n + 1);
        if (old) URL.revokeObjectURL(old);
      } catch {
        /* the next pull tries again */
      }
    };
    void pull();
    const t = setInterval(pull, EVERY_MS);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, [alive]);

  const show = (i: number) => {
    front.current = i;
    redraw((n) => n + 1);
  };

  return (
    <div className="backdrop" aria-hidden="true" data-heat={heat || undefined} style={alive && shade != null ? ({ "--shade": shade } as React.CSSProperties) : undefined}>
      <div className="backdrop-art" />
      {alive && [0, 1].map((i) => urls.current[i] && (
        <img key={i} src={urls.current[i]!} alt="" className="backdrop-frame" data-front={front.current === i || undefined} onLoad={() => show(i)} />
      ))}
      <div className="backdrop-shade" />
    </div>
  );
}
