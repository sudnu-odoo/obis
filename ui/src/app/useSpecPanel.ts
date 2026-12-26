import { useCallback, useEffect, useState } from "react";

/** What the side panel shows: the session's artifacts, or one of them. */
export type PanelItem =
  | { kind: "list" }
  | { kind: "drawing"; sessionId: string; title: string }
  | { kind: "file"; name: string; shown: string; sessionId: string | null; output: boolean };

const LIST: PanelItem = { kind: "list" };

/**
 * The side panel of the open session. Each session has its own: hidden at first so
 * the chat has the room, and as it was left when the person comes back to it. Ctrl+B
 * (Cmd+B on a Mac) or the header button shows the session's artifacts.
 */
export function useSpecPanel(sessionId: string | null) {
  // Only sessions with an open panel are in here.
  const [panels, setPanels] = useState<Record<string, PanelItem>>({});
  const item = sessionId ? panels[sessionId] : undefined;

  /** Open the panel on one artifact (or the list). */
  const show = useCallback(
    (next: PanelItem) => {
      if (sessionId) setPanels((all) => ({ ...all, [sessionId]: next }));
    },
    [sessionId],
  );
  const toggle = useCallback(() => {
    if (!sessionId) return;
    setPanels(({ [sessionId]: shown, ...others }) => (shown ? others : { ...others, [sessionId]: LIST }));
  }, [sessionId]);
  const back = useCallback(() => show(LIST), [show]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "b") {
        e.preventDefault();
        toggle();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggle]);

  return { open: !!item, item: item ?? LIST, toggle, show, back };
}
