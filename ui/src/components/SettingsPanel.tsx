import type { OdooDownloads } from "../app/useOdooDownloads";
import { Icon, type IconName } from "./Icon";
import Modal from "./Modal";
import Select from "./Select";
import UpdateSettings from "./UpdateSettings";
import { useState } from "react";
import { useAssistants } from "../app/useAssistants";
import { useSettings } from "../app/useSettings";
import VersionsPage from "./VersionsPage";
import { useOdooVersions } from "../app/useOdooVersions";
import { newestFirst } from "../lib/versions";
import { CANVAS_THEMES, setCanvasTheme, useCanvasTheme } from "../lib/canvasTheme";
import { setTextSize, stepTextSize, TEXT_SIZES, useTextSize } from "../lib/textSize";
import type { EnvCheck, ProviderStatus } from "../lib/types";

export interface SettingsPanelProps {
  sourceDownloads: OdooDownloads;
  onClose: () => void;
  /** Open the first-run setup again (check the computer, downloads, logins). */
  onOpenSetup?: () => void;
}

/** Only when nothing is downloaded and GitHub cannot be reached. */
const OFFLINE_VERSIONS = ["19.0", "18.0", "17.0"];

type Page = "general" | "versions" | "ai";

const PAGES: { id: Page; label: string; icon: IconName }[] = [
  { id: "general", label: "General", icon: "settings" },
  { id: "versions", label: "Odoo versions", icon: "download" },
  { id: "ai", label: "AI services", icon: "brain" },
];

export default function SettingsPanel({ onClose, onOpenSetup, sourceDownloads }: SettingsPanelProps) {
  const [page, setPage] = useState<Page>("general");
  const canvasTheme = useCanvasTheme();
  const textSize = useTextSize();
  const odoo = useOdooVersions();
  const { settings, problems, error: settingsError, edit } = useSettings();
  const { assistants, error: assistantsError, login } = useAssistants();
  const error = settingsError ?? assistantsError;

  // The versions on this computer; until it has any, the ones Odoo publishes on GitHub.
  const local = newestFirst(odoo.downloaded.map((v) => v.version));
  const offered = local.length ? local : odoo.available.length ? odoo.available : OFFLINE_VERSIONS;
  const versions =
    settings && !offered.includes(settings.defaultVersion) ? [settings.defaultVersion, ...offered] : offered;

  return (
    <Modal label="Settings" onClose={onClose} width="1120px">
      <div className="settings-panel">
        <header className="settings-header">
          <h1>Settings</h1>
          <button className="icon-btn" aria-label="Close settings" onClick={onClose}>
            <Icon name="close" />
          </button>
        </header>
        <div className="settings-columns">
          <nav className="settings-nav" aria-label="Settings pages">
            {PAGES.map((p) => (
              <button
                key={p.id}
                aria-current={page === p.id ? "page" : undefined}
                onClick={() => setPage(p.id)}
              >
                <Icon name={p.icon} />
                {p.label}
              </button>
            ))}
          </nav>
          <div className="settings-body">
            {error && (
              <div role="alert" className="banner-error">
                {error}
              </div>
            )}

            {page === "general" && (
              <>
                <h2>General</h2>
                <p className="settings-lead">The Odoo that new sessions and screenshots start from.</p>
                {settings && (
                  <div className="settings-card">
                    <Row label="Odoo version" hint="For new sessions; the versions on this computer">
                      <Select
                        label="Odoo version"
                        value={settings.defaultVersion}
                        options={versions}
                        onChange={(v) => edit({ defaultVersion: v })}
                      />
                    </Row>
                    <Row label="Demo data" hint="Screenshots show example records">
                      <div className="segmented" role="radiogroup" aria-label="Demo data">
                        {[true, false].map((on) => (
                          <button
                            key={String(on)}
                            role="radio"
                            aria-checked={settings.demoData === on}
                            onClick={() => edit({ demoData: on })}
                          >
                            {on ? "On" : "Off"}
                          </button>
                        ))}
                      </div>
                    </Row>
                  </div>
                )}
                <h3>Appearance</h3>
                <div className="settings-card">
                  <Row
                    label="Theme"
                    hint="The app and the drawings. Screenshots keep their real colours, a little dimmer in the dark themes"
                  >
                    <div className="theme-choices" role="radiogroup" aria-label="Theme">
                      {CANVAS_THEMES.map((t) => (
                        <button
                          key={t}
                          role="radio"
                          aria-checked={canvasTheme === t}
                          onClick={() => setCanvasTheme(t)}
                        >
                          <span className="theme-swatch" data-theme={t} aria-hidden="true" />
                          {(t[0].toUpperCase() + t.slice(1)).replace("-", " ")}
                        </button>
                      ))}
                    </div>
                  </Row>
                  <Row
                    label="Text size"
                    hint="Everything in the window. Also Ctrl + and Ctrl −, Ctrl 0 to reset"
                  >
                    <div className="text-size">
                      <button
                        className="btn"
                        aria-label="Smaller text"
                        disabled={textSize === TEXT_SIZES[0]}
                        onClick={() => setTextSize(stepTextSize(textSize, -1))}
                      >
                        A−
                      </button>
                      <button
                        className="btn text-size-value"
                        title="Back to 100%"
                        onClick={() => setTextSize(1)}
                      >
                        {Math.round(textSize * 100)}%
                      </button>
                      <button
                        className="btn"
                        aria-label="Larger text"
                        disabled={textSize === TEXT_SIZES[TEXT_SIZES.length - 1]}
                        onClick={() => setTextSize(stepTextSize(textSize, 1))}
                      >
                        A+
                      </button>
                    </div>
                  </Row>
                </div>
                <h3>Updates</h3>
                <div className="settings-card">
                  <UpdateSettings />
                  {settings && (
                    <Row label="Check automatically" hint="At start, then once a day">
                      <div className="segmented" role="radiogroup" aria-label="Check automatically">
                        {[true, false].map((on) => (
                          <button
                            key={String(on)}
                            role="radio"
                            aria-checked={settings.autoUpdateCheck === on}
                            onClick={() => edit({ autoUpdateCheck: on })}
                          >
                            {on ? "On" : "Off"}
                          </button>
                        ))}
                      </div>
                    </Row>
                  )}
                </div>
                {onOpenSetup && (
                  <>
                    <h3>Setup</h3>
                    <div className="settings-card">
                      <Row label="Check this computer" hint="Tools, Odoo versions and AI logins">
                        <button className="btn btn-small" onClick={onOpenSetup}>
                          Open setup
                        </button>
                      </Row>
                    </div>
                  </>
                )}
                {problems.length > 0 && (
                  <>
                    <h3>Needs attention</h3>
                    <div className="settings-card">
                      {problems.map((c) => (
                        <ProblemRow key={c.key} check={c} />
                      ))}
                    </div>
                  </>
                )}
              </>
            )}

            {page === "versions" && <VersionsPage sourceDownloads={sourceDownloads} />}

            {page === "ai" && (
              <>
                <h2>AI services</h2>
                <p className="settings-lead">Pick the model in the chat; log in here or there.</p>
                <div className="settings-card">
                  {assistants?.map((a) => (
                    <AssistantRow key={a.provider} status={a} onLogin={() => login(a.provider)} />
                  ))}
                  {!assistants && <div className="settings-row settings-muted">Checking…</div>}
                </div>
              </>
            )}
          </div>
        </div>
      </div>
    </Modal>
  );
}

function Row({ label, hint, children }: { label: string; hint: string; children: React.ReactNode }) {
  return (
    <div className="settings-row">
      <div className="settings-row-text">
        <span>{label}</span>
        <small>{hint}</small>
      </div>
      {children}
    </div>
  );
}

function ProblemRow({ check }: { check: EnvCheck }) {
  return (
    <div className="settings-row" data-status={check.status}>
      <div className="settings-row-text">
        <span>{check.label}</span>
        <small>{check.hint ?? check.detail}</small>
      </div>
      <span className="status-pill" data-status={check.status}>
        {check.status === "missing" ? "Missing" : "Check"}
      </span>
    </div>
  );
}

function AssistantRow({ status, onLogin }: { status: ProviderStatus; onLogin: () => void }) {
  const hint = status.provider === "claude" ? "Claude Code" : status.name;
  return (
    <div className="settings-row" role="group" aria-label={status.name}>
      <div className="settings-row-text">
        <span>{status.name}</span>
        <small>{hint}</small>
      </div>
      {!status.installed ? (
        <span className="status-pill">Not installed</span>
      ) : status.loggedIn ? (
        <span className="status-pill" data-status="ok">
          Connected
        </span>
      ) : (
        <button className="btn btn-small" aria-label={`Log in to ${status.name}`} onClick={onLogin}>
          Log in
        </button>
      )}
    </div>
  );
}
