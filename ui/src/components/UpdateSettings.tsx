import { useEffect, useState } from "react";
import { useAppUpdate } from "../app/useAppUpdate";
import { api } from "../lib/api";

/** The installed version, and a button to look for a newer one and install it. */
export default function UpdateSettings() {
  const { release, check, installing, error, install } = useAppUpdate();
  const [version, setVersion] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => {
    api.appVersion().then(setVersion, () => {});
  }, []);

  const look = async () => {
    setStatus("Checking…");
    try {
      setStatus((await check()) ? null : "You have the latest version.");
    } catch {
      setStatus("Could not check. Is this computer online?");
    }
  };

  const ready = release && (installing ? "Installing the update…" : `Version ${release.version} is ready.`);

  return (
    <div className="settings-row">
      <div className="settings-row-text">
        <span>{version ? `Version ${version}` : "Version"}</span>
        <small role="status">{error ?? ready ?? status ?? "Look for a newer version"}</small>
      </div>
      {release ? (
        <button className="btn btn-small btn-primary" disabled={installing} onClick={install}>
          Update now
        </button>
      ) : (
        <button className="btn btn-small" disabled={status === "Checking…"} onClick={look}>
          Check for updates
        </button>
      )}
    </div>
  );
}
