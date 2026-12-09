/** The Chair: a figure in a headset, in silhouette against his monitors. Original art, never a face. */
export function ChairAvatar({ className = "" }: { className?: string }) {
  return <img className={`avatar ${className}`} src="/chair.svg" width={200} height={200} alt="The Chair, seen from behind in a headset" draggable={false} />;
}
