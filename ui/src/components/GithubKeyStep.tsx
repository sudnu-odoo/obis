import { useState } from "react";
import type { GithubKey } from "../lib/types";

/** The key to add on GitHub, shown until GitHub knows it. */
export default function GithubKeyStep({ githubKey }: { githubKey: GithubKey }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    await navigator.clipboard.writeText(githubKey.publicKey);
    setCopied(true);
  };
  return (
    <div className="github-code" role="group" aria-label="GitHub key">
      <ol className="github-steps">
        <li>
          <button className="btn btn-primary btn-small" onClick={copy}>
            {copied ? "Copied" : "Copy the key"}
          </button>
        </li>
        <li>On the GitHub page that just opened, paste it in the Key box.</li>
        <li>Click Add SSH key. GitHub may ask for your password.</li>
      </ol>
      <p role="status">
        <span className="spinner spinner-small" aria-hidden="true" /> Waiting for GitHub…
      </p>
    </div>
  );
}
