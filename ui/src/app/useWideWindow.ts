import { useEffect, useState } from "react";

/** Below this width the chat and the results do not fit side by side. */
const query = () => window.matchMedia?.("(min-width: 1100px)");

export function useWideWindow(): boolean {
  const [wide, setWide] = useState(() => query()?.matches ?? true);
  useEffect(() => {
    const media = query();
    if (!media) return;
    const change = () => setWide(media.matches);
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);
  return wide;
}
