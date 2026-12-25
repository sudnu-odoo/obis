import { lazy, Suspense, useEffect, useMemo, useState, type ReactNode } from "react";
import type { PanelItem } from "../app/useSpecPanel";
import type { FileContent } from "../lib/bindings/FileContent";
import type { ProjectFile } from "../lib/bindings/ProjectFile";
import type { ProjectOverview } from "../lib/bindings/ProjectOverview";
import { Icon, type IconName } from "./Icon";
import type { SpreadsheetSource } from "../spreadsheet/SpreadsheetView";
import Markdown from "./Markdown";

const SpreadsheetView = lazy(() => import("../spreadsheet/SpreadsheetView"));

export interface ArtifactSource {
  /** What the session and its project hold; only the session's own without a project. */
  overview: (project: string, sessionId: string) => Promise<ProjectOverview>;
  openFile: (
    project: string,
    sessionId: string | null,
    name: string,
    output: boolean,
  ) => Promise<FileContent>;
  launchFile: (project: string, name: string, sessionId: string | null, output: boolean) => Promise<void>;
  spreadsheet: SpreadsheetSource;
}

/** How a file kind looks in the list: an icon on a tinted tile, as in Orca. */
function kindOf(name: string): { icon: IconName; tone: string } {
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  if (["png", "jpg", "jpeg", "gif", "webp", "svg"].includes(ext)) return { icon: "eye", tone: "purple" };
  if (ext === "pdf") return { icon: "note", tone: "red" };
  if (["xlsx", "xls", "csv", "ods"].includes(ext)) return { icon: "grid", tone: "green" };
  if (["md", "txt", "docx", "doc", "odt"].includes(ext)) return { icon: "note", tone: "blue" };
  return { icon: "files", tone: "grey" };
}

function Row({
  icon,
  tone,
  label,
  meta,
  onOpen,
}: {
  icon: IconName;
  tone: string;
  label: string;
  meta?: string;
  onOpen: () => void;
}) {
  return (
    <li>
      <button type="button" className="artifact-item" onClick={onOpen}>
        <span className={`artifact-tile tone-${tone}`} aria-hidden="true">
          <Icon name={icon} size={16} />
        </span>
        <span className="artifact-item-label">{label}</span>
        {meta && <span className="artifact-item-meta">{meta}</span>}
      </button>
    </li>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="artifact-section" aria-label={title}>
      <h3>{title}</h3>
      <ul>{children}</ul>
    </section>
  );
}

/**
 * The session's artifacts, like Orca's side panel: its drawing and files,
 * the project's files, and the drawings of the project's other sessions.
 */
export function ArtifactList({
  project,
  sessionId,
  title,
  refreshKey,
  source,
  onShow,
}: {
  project: string;
  sessionId: string;
  title: string;
  /** Changes when the session may have made something new. */
  refreshKey?: unknown;
  source: ArtifactSource;
  onShow: (item: PanelItem) => void;
}) {
  const [overview, setOverview] = useState<ProjectOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let current = true;
    setError(null);
    source
      .overview(project, sessionId)
      .then((o) => current && setOverview(o))
      .catch((e) => current && setError(String(e)));
    return () => {
      current = false;
    };
  }, [project, sessionId, refreshKey, source, attempt]);

  if (error)
    return (
      <div className="artifact-panel-home">
        <div role="alert" className="artifact-placeholder">
          <p>The artifacts could not be read. {error}</p>
          <button type="button" className="btn" onClick={() => setAttempt((n) => n + 1)}>
            Try again
          </button>
        </div>
      </div>
    );
  if (!overview)
    return (
      <div className="artifact-panel-home">
        <div className="sheet-loading" role="status">
          <span className="spinner" aria-hidden="true" /> Looking for artifacts…
        </div>
      </div>
    );
  const own = overview.drawings.find((d) => d.sessionId === sessionId);
  const others = overview.drawings.filter((d) => d.sessionId !== sessionId);
  const attached = overview.files.filter((f) => f.sessionId === sessionId && !f.output);
  const outputs = overview.files.filter((f) => f.sessionId === sessionId && f.output);
  const projectFiles = overview.files.filter((f) => f.sessionId === null);
  const file = (f: ProjectFile) => {
    const kind = kindOf(f.shown);
    return (
      <Row
        key={`${f.sessionId}/${f.output}/${f.name}`}
        {...kind}
        label={f.shown}
        onOpen={() =>
          onShow({ kind: "file", name: f.name, shown: f.shown, sessionId: f.sessionId, output: f.output })
        }
      />
    );
  };

  return (
    <div className="artifact-panel-home">
      <div className="artifact-panel-list">
        <Section title="This session">
          <Row
            icon="shapes"
            tone="pink"
            label="Drawing"
            meta={own ? undefined : "Empty"}
            onOpen={() => onShow({ kind: "drawing", sessionId, title })}
          />
          {outputs.map(file)}
        </Section>
        {attached.length > 0 && <Section title="Attached to this session">{attached.map(file)}</Section>}
        {projectFiles.length > 0 && <Section title="Project files">{projectFiles.map(file)}</Section>}
        {others.length > 0 && (
          <Section title="Other drawings for this project">
            {others.map((d) => (
              <Row
                key={d.sessionId}
                icon="shapes"
                tone="orange"
                label={d.title}
                onOpen={() => onShow({ kind: "drawing", sessionId: d.sessionId, title: d.title })}
              />
            ))}
          </Section>
        )}
        {!own && !outputs.length && (
          <p className="artifact-panel-hint">
            Ask Obis to draw a process or a solution, and it appears here. You can also draw yourself.
          </p>
        )}
      </div>
    </div>
  );
}

interface ArtifactFileProps {
  project: string;
  item: Extract<PanelItem, { kind: "file" }>;
  source: ArtifactSource;
}

/** One file in the panel: a spreadsheet to work in, or a file to read. */
export function ArtifactFile(props: ArtifactFileProps) {
  const { project, item, source } = props;
  const { sessionId, name, output } = item;
  const [isUnreadable, setUnreadable] = useState(false);
  const file = useMemo(() => ({ project, sessionId, name, output }), [project, sessionId, name, output]);
  useEffect(() => setUnreadable(false), [file]);
  if (!/\.xlsx$/i.test(name) || isUnreadable) return <ReadFile {...props} />;
  return (
    <Suspense fallback={<Opening />}>
      <SpreadsheetView file={file} source={source.spreadsheet} onUnreadable={() => setUnreadable(true)} />
    </Suspense>
  );
}

function Opening() {
  return (
    <div className="sheet-loading" role="status">
      <span className="spinner" aria-hidden="true" /> Opening…
    </div>
  );
}

/** A file to read: text, a picture, or a PDF's first page. */
function ReadFile({ project, item, source }: ArtifactFileProps) {
  const [content, setContent] = useState<FileContent | { error: string } | null>(null);
  useEffect(() => {
    let current = true;
    setContent(null);
    source
      .openFile(project, item.sessionId, item.name, item.output)
      .then((c) => current && setContent(c))
      .catch((e) => current && setContent({ error: String(e) }));
    return () => {
      current = false;
    };
  }, [project, item.sessionId, item.name, item.output, source]);

  if (!content) return <Opening />;
  if ("error" in content)
    return (
      <div className="artifact-placeholder">
        <p>No preview for this file here.</p>
        <button
          type="button"
          className="btn"
          onClick={() => void source.launchFile(project, item.name, item.sessionId, item.output)}
        >
          Open in its app
        </button>
      </div>
    );
  return (
    <div className="artifact-file">
      {content.image ? (
        <img src={content.image} alt={item.shown} />
      ) : /\.(md|xlsx|xls|xlsm|ods)$/i.test(item.name) ? (
        <div className="artifact-file-text">
          <Markdown text={content.text ?? ""} />
        </div>
      ) : (
        <pre className="artifact-file-text">{content.text}</pre>
      )}
    </div>
  );
}
