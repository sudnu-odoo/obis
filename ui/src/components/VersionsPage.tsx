import { useEffect } from "react";
import type { Download, DownloadStep, OdooDownloads } from "../app/useOdooDownloads";
import { useOdooVersions } from "../app/useOdooVersions";
import { useGithub, useVersionActions } from "../app/useVersionActions";
import { useGithubSignIn } from "../app/useGithubSignIn";
import GithubKeyStep from "./GithubKeyStep";
import { sizeText } from "../lib/odooApps";
import type { Edition, VersionInfo } from "../lib/types";
import DownloadVersionForm from "./DownloadVersionForm";

const edition = (v: VersionInfo) =>
  [
    v.community.state === "ready" ? "Community" : null,
    v.enterprise.state === "ready" ? "Enterprise" : null,
    v.community.state === "ready" && v.community.linked ? "your own folder" : null,
  ]
    .filter(Boolean)
    .join(" + ");

function whereText(v: VersionInfo): string {
  const c = v.communityPath;
  const e = v.enterprisePath;
  const parent = (p: string) => p.replace(/\/[^/]+\/?$/, "");
  if (c && e && parent(c) === parent(e)) return parent(c);
  return [c, e].filter(Boolean).join(" · ");
}

function updatedText(ms: number): string {
  if (!ms) return "never updated";
  const days = Math.floor((Date.now() - ms) / 86_400_000);
  return days <= 0 ? "updated today" : days === 1 ? "updated yesterday" : `updated ${days} days ago`;
}

function stepText(which: Edition, step: DownloadStep): string {
  const name = which === "community" ? "Community" : "Enterprise";
  switch (step.state) {
    case "starting":
      return `${name}: starting…`;
    case "running":
      return step.progress === null
        ? `${name}: ${step.message.replace(/…$/, "").toLowerCase()}…`
        : `${name}: downloading… ${step.progress}%`;
    case "done":
      return `${name}: ready`;
    case "noAccess":
      return `${name}: no access (needs a GitHub account with Odoo Enterprise access)`;
    default:
      return `${name}: failed (${step.message})`;
  }
}

/** The running step's share done, or `null` while it cannot tell. */
function downloadPercent(d: Download): number | null {
  const step = [d.community, d.enterprise].find((s) => s?.state === "running");
  return step?.progress ?? null;
}

function downloadText(d: Download): string {
  return (["community", "enterprise"] as const)
    .filter((which) => d[which])
    .map((which) => stepText(which, d[which]!))
    .join(" · ");
}

export default function VersionsPage({ sourceDownloads }: { sourceDownloads: OdooDownloads }) {
  const versions = useOdooVersions();
  const { downloads, download, addEnterprise, inProgress } = sourceDownloads;
  const completed = Object.entries(downloads)
    .filter(([, task]) => task.listed)
    .map(([version, task]) => `${version}:${task.community?.state}:${task.enterprise?.state}`)
    .join("|");
  const reload = versions.reload;
  useEffect(() => {
    if (completed) void reload();
  }, [completed, reload]);
  const { busy, error, update, remove, chooseFolders } = useVersionActions(versions.reload);
  const { github, check } = useGithub();
  const signIn = useGithubSignIn(check);
  const canEnterprise = !!github?.enterprise;
  const here = new Set(versions.downloaded.map((v) => v.version));
  const pending = Object.keys(downloads).filter((v) => !here.has(v));
  const folder = versions.downloadsFolder;

  return (
    <>
      <h2>Odoo versions</h2>
      <p className="settings-lead">
        Downloaded when a session needs them and updated every week by themselves.
        {folder && (
          <>
            {" "}
            Downloads go to <code>{folder}/&lt;version&gt;/odoo</code> (Community) and{" "}
            <code>/enterprise</code> (Enterprise).
          </>
        )}
      </p>
      {error && (
        <div role="alert" className="banner-error">
          {error}
        </div>
      )}
      <div className="settings-card">
        {versions.downloaded.map((v) => {
          const d = downloads[v.version];
          const own = v.community.state === "ready" && v.community.linked;
          return (
            <div
              key={v.version}
              className="settings-row"
              role="group"
              aria-label={`Odoo ${v.version}`}
              aria-busy={inProgress(v.version) || !!busy[v.version] || undefined}
            >
              <div className="settings-row-text">
                <span>Odoo {v.version}</span>
                <small>
                  {busy[v.version] ?? `${edition(v)} · ${sizeText(v.sizeBytes)} · ${updatedText(v.updated)}`}
                </small>
                <small className="settings-path">{whereText(v)}</small>
                {d && <small>{downloadText(d)}</small>}
              </div>
              {(inProgress(v.version) || busy[v.version]) && <span className="spinner" aria-hidden="true" />}
              {canEnterprise && v.community.state === "ready" && v.enterprise.state !== "ready" && (
                <button
                  className="btn btn-small"
                  disabled={!!busy[v.version] || inProgress(v.version)}
                  onClick={() => addEnterprise(v.version)}
                >
                  Add Enterprise
                </button>
              )}
              <button
                className="btn btn-small"
                disabled={!!busy[v.version] || inProgress(v.version) || own}
                onClick={() => update(v.version)}
              >
                Update now
              </button>
              {!own && (
                <button
                  className="btn btn-small"
                  disabled={!!busy[v.version] || inProgress(v.version)}
                  onClick={() => chooseFolders(v.version)}
                >
                  Use a folder…
                </button>
              )}
              <button
                className="btn btn-small"
                disabled={!!busy[v.version] || inProgress(v.version)}
                onClick={() => remove(v.version)}
              >
                Remove
              </button>
            </div>
          );
        })}
        {pending.map((version) => (
          <div
            key={version}
            className="settings-row"
            role="group"
            aria-label={`Odoo ${version}`}
            aria-busy={inProgress(version) || undefined}
          >
            <div className="settings-row-text">
              <span>Odoo {version}</span>
              <small>{downloadText(downloads[version])}</small>
              {downloadPercent(downloads[version]) !== null && (
                <progress
                  className="download-bar"
                  max={100}
                  value={downloadPercent(downloads[version])!}
                  aria-label={`Odoo ${version} download`}
                />
              )}
              {folder && <small className="settings-path">{`${folder}/${version}`}</small>}
            </div>
            {inProgress(version) && downloadPercent(downloads[version]) === null && (
              <span className="spinner" aria-hidden="true" />
            )}
          </div>
        ))}
        {versions.loading && (
          <div className="settings-row settings-muted" role="status">
            <span className="spinner" aria-hidden="true" /> Looking for the versions on this computer…
          </div>
        )}
        {!versions.loading && versions.downloaded.length === 0 && pending.length === 0 && (
          <div className="settings-row settings-muted">No version yet.</div>
        )}
      </div>
      <h3>Download from GitHub</h3>
      <div className="settings-card">
        <div className="settings-row" role="group" aria-label="GitHub">
          <div className="settings-row-text">
            <span>GitHub</span>
            <small>
              {github?.connected
                ? "Connected: versions can be downloaded and are updated every week."
                : "Needed for Enterprise: connect your GitHub account once."}
            </small>
            {github?.connected && (
              <small>
                {github.enterprise
                  ? "Odoo Enterprise: this account has access."
                  : "Odoo Enterprise: no access with this account, so only Community can be downloaded."}
              </small>
            )}
            {signIn.githubKey && <GithubKeyStep githubKey={signIn.githubKey} />}
            {signIn.error && <p className="form-error">{signIn.error}</p>}
          </div>
          {github && !github.connected && !signIn.githubKey && (
            <button className="btn btn-small" disabled={signIn.starting} onClick={signIn.start}>
              Connect GitHub
            </button>
          )}
        </div>
      </div>
      <h3>Add a version</h3>
      <DownloadVersionForm
        versions={versions}
        github={github}
        downloads={downloads}
        onDownload={download}
        onChooseFolder={chooseFolders}
      />
    </>
  );
}
