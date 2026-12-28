import { useCallback, useState } from "react";
import { api } from "../lib/api";
import type { AppRelease } from "../lib/types";

/**
 * A newer version of the app: `check` asks for one; `install` runs the update (the
 * password window), then the app restarts.
 */
export function useAppUpdate() {
  const [release, setRelease] = useState<AppRelease | null>(null);
  const [installing, setInstalling] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [later, setLater] = useState(false);

  /** Ask now; true when a newer version is there. Rejects when it cannot be asked. */
  const check = useCallback(async () => {
    setError(null);
    const found = await api.checkUpdate();
    setRelease(found);
    setLater(false);
    return found !== null;
  }, []);

  const install = useCallback(async () => {
    if (!release) return;
    setInstalling(true);
    setError(null);
    try {
      await api.installUpdate(release.version);
    } catch (e) {
      setError(String(e));
      setInstalling(false);
    }
  }, [release]);

  /** What changed, one line per change. */
  const changes = (release?.notes ?? "")
    .split("\n")
    .map((l) => l.replace(/^[-*]\s*/, "").trim())
    .filter(Boolean);

  return {
    release: later ? null : release,
    changes,
    check,
    installing,
    error,
    install,
    postpone: () => setLater(true),
  };
}
