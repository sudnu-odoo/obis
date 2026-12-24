import { useEffect, useRef, useState } from "react";
import { onConnectionChange } from "../lib/desktop";

/**
 * Whether the backend is there. `onBack` runs when it returns: what it said meanwhile
 * was missed and has to be read again.
 */
export function useConnection(onBack: () => void): boolean {
  const [connected, setConnected] = useState(true);
  const back = useRef(onBack);
  back.current = onBack;
  useEffect(
    () =>
      onConnectionChange((now) => {
        setConnected(now);
        if (now) back.current();
      }),
    [],
  );
  return connected;
}
