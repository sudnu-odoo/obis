import { useEffect, useMemo, useRef, useState } from "react";
import ConfirmDialog from "./components/ConfirmDialog";
import type { Draft } from "./chat/drafts";
import { lastArtifact, lastQuestion, CHECK_DEEPER } from "./chat/chatState";
import { COMPACT } from "./components/WorkingStatus";
import { useAppTheme } from "./lib/canvasTheme";
import { Panel, PanelGroup, PanelResizeHandle } from "react-resizable-panels";
import { useDatabases } from "./app/useDatabases";
import { useOdooProgress } from "./app/useOdooProgress";
import { useDatabaseQuestion } from "./app/useDatabaseQuestion";
import VersionQuestion from "./components/VersionQuestion";
import type { DatabaseInfo } from "./lib/types";
import { useOdooVersions } from "./app/useOdooVersions";
import { useSetup } from "./app/useSetup";
import { newestFirst, preferredVersion } from "./lib/versions";
import { useSpecsApp } from "./app/useSpecsApp";
import NewDatabaseDialog from "./components/NewDatabaseDialog";
import SetupScreen from "./components/SetupScreen";
import UpdateBanner from "./components/UpdateBanner";
import type { SessionRef } from "./lib/types";
import type { SkillInfo } from "./lib/bindings/SkillInfo";
import { Icon } from "./components/Icon";

const sameSession = (a: SessionRef | null, b: SessionRef | null) =>
  !!a && !!b && a.project === b.project && a.sessionId === b.sessionId;
import ProjectMenu from "./components/ProjectMenu";
import OdooMenu from "./components/OdooMenu";
import Starters from "./components/Starters";
import UndoToast from "./components/UndoToast";
import { useConnection } from "./app/useConnection";
import { useWideWindow } from "./app/useWideWindow";
import { saveAnswer } from "./lib/saveAnswer";
import DatabasesPage from "./components/DatabasesPage";
import ChatPanel from "./components/ChatPanel";
import SessionDiagram from "./components/SessionDiagram";
import SettingsPanel from "./components/SettingsPanel";
import Sidebar from "./components/Sidebar";
import { useAssistants } from "./app/useAssistants";
import { useSpecPanel } from "./app/useSpecPanel";
import SessionHeader from "./components/SessionHeader";
import SkillsPage, { type SkillActions } from "./components/SkillsPage";
import { pickSavePath } from "./lib/pickSavePath";
import { ArtifactFile, ArtifactList, type ArtifactSource } from "./components/SessionArtifacts";
import NewProjectDialog from "./components/NewProjectDialog";
import ProjectContextDialog from "./components/ProjectContextDialog";
import ProjectPage, { type ProjectPageActions } from "./components/ProjectPage";
import { api } from "./lib/api";
import { pickFile } from "./lib/pickFile";
import { pickFolder } from "./lib/pickFolder";
import { openExternal } from "./lib/openExternal";

const contextActions: ProjectPageActions & DatabaseDetailsActions = {
  overview: api.projectOverview,
  renameProject: api.renameProject,
  setDescription: api.setProjectDescription,
  openDrawing: api.openDiagramWindow,
  loadScene: api.loadScene,
  load: api.projectContext,
  saveInstructions: api.setProjectInstructions,
  addFile: api.addProjectFile,
  removeFile: api.removeProjectFile,
  launchFile: api.launchProjectFile,
  filePreview: api.projectFilePreview,
  forgetMemory: api.forgetProjectMemory,
  importStudio: api.importProjectStudio,
  importModules: api.importProjectModules,
  removeModule: api.removeProjectModule,
  addModuleFolder: api.addProjectModuleFolder,
  removeModuleFolder: api.removeProjectModuleFolder,
  leaveOutModule: api.leaveOutProjectModule,
  installModules: api.installProjectModules,
  projectDatabases: api.projectDatabases,
  databaseForm: api.databaseForm,
  createProjectDatabase: api.createProjectDatabase,
  setDefaultDatabase: api.setDefaultProjectDatabase,
  installCustomization: api.installProjectCustomization,
  clientModulesVersion: api.clientModulesVersion,
  openDatabase: async (name) => openExternal(await api.startDatabase(name)),
  ownCustomizations: api.ownDatabaseCustomizations,
  startDatabase: async (name) => void (await api.startDatabase(name)),
  stopDatabase: api.stopDatabase,
  deleteDatabase: api.deleteProjectDatabase,
  pickFile,
  pickFolder,
};
import SearchPalette from "./components/SearchPalette";
import DatabaseDetails, { type DatabaseDetailsActions } from "./components/DatabaseDetails";
import { useShortcut } from "./app/useShortcut";
import { getTextSize, setTextSize, stepTextSize, useAppTextSize } from "./lib/textSize";

/**
 * The databases a chat may pick, in any Odoo version: its project's own (a database
 * belongs to one project), or, outside projects, those of no project.
 */
function chatDatabases(all: DatabaseInfo[], owners: Record<string, string>, project: string): DatabaseInfo[] {
  return all.filter((d) => (owners[d.name] ?? "") === project);
}

const SKILLS: SkillActions = {
  list: api.listSkills,
  read: api.readSkill,
  save: api.saveSkill,
  remove: api.deleteSkill,
  duplicate: api.duplicateSkill,
  exportTo: api.exportSkill,
  writeWithAi: api.writeSkillWithAi,
  pickSavePath: (name) => pickSavePath("Export the skill", name, { name: "Skill", extensions: ["md"] }),
};

const ARTIFACTS: ArtifactSource = {
  overview: (project, sessionId) => (project ? api.projectOverview(project) : api.sessionResults(sessionId)),
  openFile: api.openProjectFile,
  launchFile: api.launchProjectFile,
  spreadsheet: {
    open: api.openSpreadsheet,
    version: api.spreadsheetVersion,
    edit: api.editSpreadsheet,
  },
};

function deletedWith(project: string, sessions: number): string {
  const count = sessions === 1 ? "its session" : `its ${sessions} sessions`;
  return `${project} is deleted with ${sessions ? `${count}, ` : ""}its drawings, files and databases. This cannot be undone.`;
}

export default function App() {
  useAppTheme();
  useAppTextSize();
  useShortcut("=", () => setTextSize(stepTextSize(getTextSize(), 1)));
  useShortcut("+", () => setTextSize(stepTextSize(getTextSize(), 1)));
  useShortcut("-", () => setTextSize(stepTextSize(getTextSize(), -1)));
  useShortcut("0", () => setTextSize(1));
  const app = useSpecsApp();
  const spec = useSpecPanel(app.selected?.sessionId ?? null);
  const [dialog, setDialog] = useState<"search" | "project" | "startIn" | null>(null);
  const [contextProject, setContextProject] = useState<string | null>(null);
  useShortcut("k", () => setDialog("search"));
  const startNew = (project = "") => {
    setView("session");
    app.newSession(project);
  };
  useShortcut("n", () => startNew());
  const wide = useWideWindow();
  const connected = useConnection(() => {
    void app.refresh();
    if (app.selected) void app.open(app.selected);
  });
  const dbs = useDatabases();
  const versions = useOdooVersions();
  // Only versions on this computer are offered, the newest stable one first.
  const localVersions = newestFirst(versions.downloaded.map((v) => v.version));
  const startVersion = preferredVersion(localVersions) ?? "19.0";
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [deletingProject, setDeletingProject] = useState<string | null>(null);
  const [deletingSessionDb, setDeletingSessionDb] = useState<DatabaseInfo | null>(null);
  const [view, setView] = useState<"session" | "databases" | "skills" | "project">("session");
  // Skills for the chat's "/" menu; read again after the Skills page is left.
  const [chatSkills, setChatSkills] = useState<SkillInfo[]>([]);
  useEffect(() => {
    if (view !== "skills") api.listSkills().then(setChatSkills, () => {});
  }, [view]);
  const [pageProject, setPageProject] = useState<string | null>(null);
  const main = useRef<HTMLDivElement>(null);
  const focusCreatedProject = useRef(false);
  useEffect(() => {
    if (view !== "project" || !focusCreatedProject.current) return;
    const composer = main.current?.querySelector<HTMLElement>(".project-composer textarea");
    if (composer) {
      composer.focus({ preventScroll: true });
      focusCreatedProject.current = false;
    }
  }, [view, pageProject]);
  // A project to show in the sidebar, chosen in the search (`at` makes each pick new).
  const [reveal, setReveal] = useState<{ project: string; at: number } | null>(null);
  // "New database…" from a session's chip: the form, then the session it is for.
  const [newDatabaseFor, setNewDatabaseFor] = useState<SessionRef | null>(null);
  const [creatingFor, setCreatingFor] = useState<SessionRef | null>(null);
  const projects = app.projects.map((p) => p.name).filter(Boolean);
  // The project picked before may be renamed or deleted since.
  const startIn = projects.includes(app.startProject) ? app.startProject : "";
  // A database being made for a session: a message sent there waits for it, so the
  // assistant does not pick or make another one meanwhile.
  const creations = useRef(new Map<string, Promise<void>>());
  const [waitingFor, setWaitingFor] = useState<string | null>(null);
  const send = async (message: Draft) => {
    const id = app.selected?.sessionId;
    if (!id) return app.startSession(startIn, message);
    const pending = creations.current.get(id);
    if (pending) {
      setWaitingFor(id);
      await pending.catch(() => {});
      setWaitingFor(null);
    }
    await app.send(message);
  };
  const say = (text: string) => send({ text, attachments: [] });

  // Which database each session uses, from the session list (refreshed after each
  // answer, when the assistant may have picked one).
  const sessions = useMemo(
    () => app.projects.flatMap((p) => p.sessions.map((s) => ({ project: p.name, ...s }))),
    [app.projects],
  );
  const usage = useMemo(() => {
    const count: Record<string, number> = {};
    for (const s of sessions) if (s.database) count[s.database] = (count[s.database] ?? 0) + 1;
    return count;
  }, [sessions]);
  const openSession = sessions.find(
    (s) => s.project === app.selected?.project && s.id === app.selected?.sessionId,
  );
  const projectActions = useMemo(
    () => ({ ...contextActions, renameProject: app.renameProject }),
    [app.renameProject],
  );
  const [viewedDatabase, setViewedDatabase] = useState<string | null>(null);
  const odooProgress = useOdooProgress(app.selected?.sessionId ?? null, app.chat.running);
  const databaseQuestion = useDatabaseQuestion(app.selected?.sessionId ?? null, app.chat.running);
  const refreshApp = app.refresh;
  const pickVersion = async (version: string) => {
    if (await databaseQuestion.create(version)) {
      await refreshApp();
      reloadDatabases();
      await say(`The Odoo ${version} database is ready. Continue.`);
    }
  };
  const chatProject = app.selected?.project ?? "";
  const pickable = useMemo(
    () => chatDatabases(dbs.databases, dbs.owners, chatProject),
    [dbs.databases, dbs.owners, chatProject],
  );
  const sessionDatabase = openSession?.database ?? null;
  const reloadDatabases = dbs.reload;
  useEffect(() => {
    reloadDatabases();
  }, [app.projects, reloadDatabases]);
  // First run: the setup shows by itself until the computer is ready.
  const setup = useSetup(versions.reload);
  // Shown by itself while the computer is not ready, until the person opens or closes it.
  const [setupChoice, setSetupOpen] = useState<boolean | null>(null);
  const setupOpen = setupChoice ?? (setup.status ? !setup.complete : null);
  useEffect(() => {
    if (setupChoice === null && setup.status) setSetupOpen(!setup.complete);
  }, [setupChoice, setup.status, setup.complete]);
  const providers = useAssistants(!!setupOpen).assistants ?? [];
  const download = setup.downloading
    ? {
        label: "Downloading Odoo",
        percent: setup.downloading.progress,
      }
    : null;

  // What an answer makes shows by itself as soon as it is there, when there is room
  // beside the chat. Once per answer, so a panel the person closes stays closed.
  const { show } = spec;
  const answering = useRef<{ sessionId: string; shown: Set<string> } | null>(null);
  useEffect(() => {
    const id = app.selected?.sessionId;
    if (answering.current?.sessionId !== id) answering.current = null;
    if (id && app.chat.running) answering.current ??= { sessionId: id, shown: new Set() };
    const answer = answering.current;
    if (!answer) return;
    if (!app.chat.running) answering.current = null;
    const made = lastArtifact(app.chat.items);
    if (!made || !wide || app.diagramDetached) return;
    const key = made.kind === "file" ? made.name : "";
    if (answer.shown.has(key)) return;
    answer.shown.add(key);
    show(
      made.kind === "drawing"
        ? { kind: "drawing", sessionId: answer.sessionId, title: app.session?.meta.title ?? "" }
        : { kind: "file", name: made.name, shown: made.name, sessionId: answer.sessionId, output: true },
    );
  }, [app.chat.running, app.chat.items, app.selected, app.session, app.diagramDetached, wide, show]);

  const question = lastQuestion(app.chat.items);
  // Shortening is Claude's own command, on a conversation that already exists.
  const canCompact = !!app.selected && !!openSession?.started && openSession.provider === "claude";
  const problem = app.error ?? (view === "session" ? dbs.error : null);
  const chat = (
    <ChatPanel
      key={app.selected?.sessionId ?? "start"}
      items={app.chat.items}
      running={app.chat.running}
      draft={app.draft}
      onDraftChange={app.setDraft}
      onSend={(message) => void send(message)}
      onAskAgain={question ? () => void say(question) : undefined}
      onSaveAnswer={(html) => saveAnswer(app.session?.meta.title ?? "Answer", html)}
      loading={!!app.selected && !app.session && !app.loadError}
      loadError={app.loadError}
      onReload={() => app.selected && void app.open(app.selected)}
      welcome={(begin) => <Starters versions={localVersions} onBegin={begin} />}
      notice={
        waitingFor && waitingFor === app.selected?.sessionId
          ? "Your message will be sent as soon as the new database is ready."
          : (odooProgress ?? undefined)
      }
      onAttach={app.attach}
      onOpenSpec={() =>
        app.diagramDetached
          ? app.dockDiagram()
          : app.selected &&
            spec.show({
              kind: "drawing",
              sessionId: app.selected.sessionId,
              title: app.session?.meta.title ?? "",
            })
      }
      onStop={app.stop}
      models={app.models}
      selectedModel={app.selectedModel}
      onModelChange={app.setSelectedModel}
      effort={app.effort}
      onEffortChange={app.setEffort}
      onLogin={app.login}
      mode={app.selected ? (openSession?.mode ?? "auto") : app.startMode}
      onModeChange={(mode) => void app.setMode(mode)}
      onCheckDeeper={() => void say(CHECK_DEEPER)}
      startedAt={app.chat.startedAt}
      tookMs={app.chat.tookMs}
      context={app.chat.context}
      onCompact={canCompact ? () => void say(COMPACT) : undefined}
      versions={localVersions}
      skills={chatSkills}
      question={
        databaseQuestion.waiting !== null ? (
          <VersionQuestion
            versions={localVersions}
            suggested={databaseQuestion.waiting}
            progress={databaseQuestion.progress}
            error={databaseQuestion.error}
            onPick={(v) => void pickVersion(v)}
          />
        ) : undefined
      }
      composerExtras={
        !app.selected ? (
          <ProjectMenu
            projects={projects}
            selected={startIn}
            onChange={app.setStartProject}
            onCreate={() => setDialog("startIn")}
          />
        ) : (
          <OdooMenu
            onProtect={(on) => {
              const db = dbs.databases.find((d) => d.name === sessionDatabase);
              if (db) void dbs.protect(db, on);
            }}
            databases={pickable}
            selected={sessionDatabase}
            disabled={app.chat.running}
            onChange={(name) => app.setSessionDatabase(name)}
            onCustomize={
              !chatProject && sessionDatabase ? () => setViewedDatabase(sessionDatabase) : undefined
            }
            onCreate={() => setNewDatabaseFor(app.selected)}
            creating={!!creatingFor && sameSession(creatingFor, app.selected)}
            onOpen={() => {
              const db = dbs.databases.find((d) => d.name === sessionDatabase);
              if (db) dbs.open(db);
            }}
            opening={!!sessionDatabase && dbs.busy[sessionDatabase] === "starting"}
            onStop={() => {
              const db = dbs.databases.find((d) => d.name === sessionDatabase);
              if (db) void dbs.stop(db);
            }}
            onDelete={() => {
              const db = dbs.databases.find((d) => d.name === sessionDatabase);
              if (db) setDeletingSessionDb(db);
            }}
            usedElsewhere={sessionDatabase ? Math.max(0, (usage[sessionDatabase] ?? 0) - 1) : 0}
          />
        )
      }
    />
  );

  // The side panel: the session's artifacts, or one of them.
  const artifactPane = (ref: SessionRef, title: string) => {
    const item = spec.item;
    const backButton = (
      <button type="button" className="btn btn-small artifact-back" onClick={spec.back}>
        <Icon name="chevron" size={14} /> Artifacts
      </button>
    );
    if (item.kind === "drawing") {
      const own = item.sessionId === ref.sessionId;
      return (
        <SessionDiagram
          key={item.sessionId}
          sessionRef={{ project: ref.project, sessionId: item.sessionId }}
          title={own ? title : item.title}
          leading={backButton}
          menu={own ? [{ text: "Open in its own window", icon: "external", run: app.detachDiagram }] : []}
        />
      );
    }
    return (
      <div className="artifact-pane">
        <div className="artifact-pane-bar">
          {item.kind === "file" ? (
            <>
              {backButton}
              <span className="artifact-pane-title" title={item.shown}>
                {item.shown}
              </span>
              <button
                type="button"
                className="btn btn-small"
                onClick={() => void ARTIFACTS.launchFile(ref.project, item.name, item.sessionId, item.output)}
              >
                <Icon name="external" size={14} /> Open in its app
              </button>
            </>
          ) : (
            <span className="artifact-pane-title">Artifacts</span>
          )}
          <button type="button" className="icon-btn" aria-label="Close artifacts" onClick={spec.toggle}>
            <Icon name="close" />
          </button>
        </div>
        {item.kind === "file" ? (
          <ArtifactFile project={ref.project} item={item} source={ARTIFACTS} />
        ) : (
          <ArtifactList
            project={ref.project}
            sessionId={ref.sessionId}
            title={title}
            refreshKey={app.chat.running}
            source={ARTIFACTS}
            onShow={spec.show}
          />
        )}
      </div>
    );
  };

  return (
    <div className="app">
      <Sidebar
        loadUsage={api.aiUsage}
        projects={app.projects}
        sessionPosition={app.sessionPosition}
        onReorderProject={app.reorderProject}
        onReorderSession={app.reorderSession}
        reveal={reveal}
        selected={app.selected}
        onSelect={(ref) => {
          setView("session");
          app.open(ref);
        }}
        databasesOpen={view === "databases"}
        skillsOpen={view === "skills"}
        onOpenSkills={() => setView("skills")}
        running={app.runningSessions}
        download={download}
        onOpenSetup={() => setSetupOpen(true)}
        onOpenDatabases={() => setView("databases")}
        onNewSession={() => startNew()}
        incomplete={!!app.listError}
        onNewProject={() => setDialog("project")}
        onMoveSession={app.moveSession}
        onPinSession={app.pinSession}
        onPinProject={app.pinProject}
        onSearch={() => setDialog("search")}
        onCreateSession={startNew}
        onDeleteSession={app.deleteSession}
        onDeleteProject={setDeletingProject}
        onOpenProjectContext={setContextProject}
        projectOpen={view === "project" ? pageProject : null}
        onOpenProject={(name) => {
          setPageProject(name);
          setView("project");
        }}
        onRenameSession={app.renameSession}
        onOpenSettings={() => setSettingsOpen(true)}
      />
      <div className="main" ref={main}>
        <UpdateBanner />
        {!connected && (
          <div role="status" className="banner-warning">
            Obis is reconnecting. What you typed is kept.
          </div>
        )}
        {problem && (
          <div role="alert" className="banner-error">
            <Icon name="alert" />
            <span className="banner-text">{problem}</span>
            <button
              className="icon-btn"
              aria-label="Dismiss"
              onClick={app.error ? app.dismissError : dbs.dismissError}
            >
              ×
            </button>
          </div>
        )}
        {app.listError && (
          <div role="alert" className="banner-error">
            <Icon name="alert" />
            <span className="banner-text">Your sessions could not be listed. {app.listError}</span>
            <button className="btn btn-small" onClick={() => void app.refresh()}>
              Try again
            </button>
          </div>
        )}
        {setupOpen === false && setup.status && !setup.complete && !setup.downloading && (
          <div role="alert" className="banner-warning">
            The setup is not finished, so some things will not work.
            <button className="btn btn-small" onClick={() => setSetupOpen(true)}>
              Open setup
            </button>
          </div>
        )}
        {view === "skills" ? (
          <SkillsPage actions={SKILLS} />
        ) : view === "databases" ? (
          <DatabasesPage
            dbs={dbs}
            usage={usage}
            defaultVersion={startVersion}
            versions={localVersions}
            onShowDetails={setViewedDatabase}
            onAddCustomization={async (names, kind) => {
              const path =
                kind === "clientModules"
                  ? await pickFolder("Folder of the custom modules")
                  : await pickFile("Studio export", [{ name: "Zip", extensions: ["zip"] }]);
              if (path) await dbs.addCustomization(names, kind, path);
            }}
          />
        ) : view === "project" && pageProject && app.projects.some((p) => p.name === pageProject) ? (
          <ProjectPage
            project={app.projects.find((p) => p.name === pageProject)!}
            defaultVersion={startVersion}
            versions={localVersions}
            onOpenSession={(ref) => {
              setView("session");
              app.open(ref);
            }}
            actions={projectActions}
            onStartSession={(project, text) => {
              setView("session");
              void app.startSession(project, { text, attachments: [] });
            }}
            onDeleteProject={setDeletingProject}
            onRenamed={setPageProject}
          />
        ) : (
          <div className="session-view">
            {app.selected && app.session && (
              <SessionHeader
                project={app.selected.project}
                title={app.session.meta.title}
                specOpen={spec.open && !app.diagramDetached}
                onToggleSpec={() => (app.diagramDetached ? app.dockDiagram() : spec.toggle())}
                onOpenProject={() => {
                  setPageProject(app.selected!.project);
                  setView("project");
                }}
                onRename={(title) => void app.renameSession(app.selected!, title)}
              />
            )}
            {app.diagramDetached ? (
              <div className="main-panels detached">
                <div className="detached-bar">
                  The drawing is open in its own window.
                  <button className="btn btn-small" onClick={app.dockDiagram}>
                    Bring it back here
                  </button>
                </div>
                {chat}
              </div>
            ) : spec.open && app.selected && app.session && !wide ? (
              <div className="main-panels">{artifactPane(app.selected, app.session.meta.title)}</div>
            ) : spec.open && app.selected && app.session ? (
              // autoSaveId keeps the chat/spec split the user dragged to.
              <PanelGroup direction="horizontal" autoSaveId="main-split" className="main-panels">
                <Panel defaultSize={45} minSize={42}>
                  {chat}
                </Panel>
                <PanelResizeHandle className="resize-handle" />
                <Panel defaultSize={55} minSize={30}>
                  {artifactPane(app.selected, app.session.meta.title)}
                </Panel>
              </PanelGroup>
            ) : (
              <div className="main-panels chat-only">{chat}</div>
            )}
          </div>
        )}
      </div>
      {dialog === "search" && (
        <SearchPalette
          projects={app.projects}
          onClose={() => setDialog(null)}
          onOpenProject={(name) => {
            setDialog(null);
            setReveal({ project: name, at: Date.now() });
            const latest = app.projects.find((p) => p.name === name)?.sessions[0];
            if (latest) {
              setView("session");
              app.open({ project: name, sessionId: latest.id });
            }
          }}
          onOpen={(ref) => {
            setDialog(null);
            setView("session");
            app.open(ref);
          }}
        />
      )}
      {contextProject && (
        <ProjectContextDialog
          project={contextProject}
          actions={contextActions}
          onClose={() => setContextProject(null)}
        />
      )}
      {(dialog === "project" || dialog === "startIn") && (
        <NewProjectDialog
          existing={app.projects.map((p) => p.name)}
          onCancel={() => setDialog(null)}
          onCreate={async (name) => {
            await app.createProject(name);
            if (dialog === "startIn") {
              // Made from the start screen: the message being typed is for this project.
              app.setStartProject(name);
              setDialog(null);
              return;
            }
            focusCreatedProject.current = true;
            app.close();
            setPageProject(name);
            setView("project");
            setReveal({ project: name, at: Date.now() });
            setDialog(null);
          }}
        />
      )}
      {app.deleted && (
        <div className="toast-region">
          <UndoToast
            key={app.deleted.ref.sessionId}
            title={app.deleted.title}
            onUndo={() => void app.undoDelete()}
            onClose={app.forgetDeleted}
          />
        </div>
      )}
      {deletingProject && (
        <ConfirmDialog
          title="Delete project?"
          message={deletedWith(
            deletingProject,
            app.projects.find((p) => p.name === deletingProject)?.sessions.length ?? 0,
          )}
          action="Delete"
          danger
          onCancel={() => setDeletingProject(null)}
          onConfirm={() => {
            setDeletingProject(null);
            void app.deleteProject(deletingProject);
          }}
        />
      )}
      {deletingSessionDb && (
        <ConfirmDialog
          title="Delete database?"
          message={`${deletingSessionDb.label} and all its data will be deleted. This cannot be undone.`}
          action="Delete"
          danger
          onCancel={() => setDeletingSessionDb(null)}
          onConfirm={() => {
            const db = deletingSessionDb;
            setDeletingSessionDb(null);
            const session = app.selected;
            // Still there after a failure: the session keeps using it.
            void dbs.remove(db).then((gone) => (gone ? app.setSessionDatabase(null, session) : undefined));
          }}
        />
      )}
      {viewedDatabase && (
        <DatabaseDetails
          database={viewedDatabase}
          project={dbs.owners[viewedDatabase] ?? null}
          sessions={usage[viewedDatabase] ?? 0}
          actions={contextActions}
          onClose={() => {
            setViewedDatabase(null);
            void dbs.reload();
          }}
        />
      )}
      {newDatabaseFor && (
        <NewDatabaseDialog
          defaultVersion={startVersion}
          versions={localVersions}
          formFor={dbs.formFor}
          onCancel={() => setNewDatabaseFor(null)}
          onCreate={async (db) => {
            const session = newDatabaseFor;
            setNewDatabaseFor(null);
            if (!session) return;
            const making = (async () => {
              setCreatingFor(session);
              try {
                const made = await dbs.create(db);
                // Made for this session, even if another one is open by now.
                if (made) await app.setSessionDatabase(made.name, session);
              } finally {
                setCreatingFor(null);
                creations.current.delete(session.sessionId);
              }
            })();
            creations.current.set(session.sessionId, making);
            await making;
          }}
        />
      )}
      {setupOpen && (
        <SetupScreen
          setup={setup}
          versions={versions}
          providers={providers}
          onLogin={app.login}
          onDone={() => {
            setSetupOpen(false);
            versions.reload();
            app.reloadModels();
          }}
        />
      )}
      {settingsOpen && (
        <SettingsPanel
          sourceDownloads={setup.sourceDownloads}
          onClose={() => {
            setSettingsOpen(false);
            // A provider may have been logged in: refresh the model picker.
            app.reloadModels();
            setup.refresh();
          }}
          onOpenSetup={() => {
            setSettingsOpen(false);
            setSetupOpen(true);
          }}
        />
      )}
    </div>
  );
}
