import { useEffect } from "react";
import { api } from "../lib/api";

const DAY = 24 * 60 * 60 * 1000;

/** Runs `check` at start and once a day, unless turned off in Settings. */
export function useDailyUpdateCheck(check: () => Promise<boolean>) {
  useEffect(() => {
    const run = () =>
      void api
        .getSettings()
        .then((s) => (s.autoUpdateCheck ? check() : false))
        // Quiet without a network: tomorrow, or the button in Settings.
        .catch(() => false);
    run();
    const daily = setInterval(run, DAY);
    return () => clearInterval(daily);
  }, [check]);
}
