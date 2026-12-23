import { useCallback, useEffect, useState } from "react";
import { api } from "../lib/api";
import type { GithubDevice } from "../lib/types";

const GITHUB_TASK = "github";

/**
 * Signing in to GitHub: the app gets a code, the person approves it on GitHub's
 * page, and the "github" setup task ends when GitHub answers. `onFinished` runs
 * then, whether it worked or not.
 */
export function useGithubSignIn(onFinished: () => void) {
  const [device, setDevice] = useState<GithubDevice | null>(null);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!device) return;
    const unlisten = api.onSetupProgress(({ key, task }) => {
      if (key !== GITHUB_TASK || task.state === "running") return;
      setDevice(null);
      setError(task.state === "done" ? null : task.message);
      onFinished();
    });
    return () => {
      unlisten.then((stop) => stop());
    };
  }, [device, onFinished]);

  const start = useCallback(async () => {
    setStarting(true);
    setError(null);
    try {
      setDevice(await api.githubConnect());
    } catch (e) {
      setError(String(e));
    } finally {
      setStarting(false);
    }
  }, []);

  return { device, starting, error, start };
}
