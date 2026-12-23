import { useCallback, useEffect, useState } from "react";
import { api } from "../lib/api";
import type { GithubKey } from "../lib/types";

const GITHUB_TASK = "github";

/**
 * Connecting GitHub: the app gives a key, the person adds it on GitHub's
 * page, and the "github" setup task ends when GitHub answers. `onFinished` runs
 * then, whether it worked or not.
 */
export function useGithubSignIn(onFinished: () => void) {
  const [githubKey, setGithubKey] = useState<GithubKey | null>(null);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!githubKey) return;
    const unlisten = api.onSetupProgress(({ key, task }) => {
      if (key !== GITHUB_TASK || task.state === "running") return;
      setGithubKey(null);
      setError(task.state === "done" ? null : task.message);
      onFinished();
    });
    return () => {
      unlisten.then((stop) => stop());
    };
  }, [githubKey, onFinished]);

  const start = useCallback(async () => {
    setStarting(true);
    setError(null);
    try {
      setGithubKey(await api.githubConnect());
    } catch (e) {
      setError(String(e));
    } finally {
      setStarting(false);
    }
  }, []);

  return { githubKey, starting, error, start };
}
