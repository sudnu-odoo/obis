import { openExternal } from "../lib/openExternal";
import type { GithubDevice } from "../lib/types";

/** The code to approve on GitHub, shown until GitHub answers. */
export default function GithubCode({ device }: { device: GithubDevice }) {
  const copyAndOpen = async () => {
    await navigator.clipboard.writeText(device.userCode).catch(() => {});
    await openExternal(device.verificationUri);
  };
  return (
    <div className="github-code" role="group" aria-label="GitHub sign-in code">
      <code className="github-code-value">{device.userCode}</code>
      <button className="btn btn-primary btn-small" onClick={copyAndOpen}>
        Copy code & open GitHub
      </button>
      <p>Paste the code on the GitHub page, then click Authorize.</p>
      <p role="status">
        <span className="spinner spinner-small" aria-hidden="true" /> Waiting for GitHub…
      </p>
    </div>
  );
}
