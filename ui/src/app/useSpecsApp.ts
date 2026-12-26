import type { Mode } from "../lib/bindings/Mode";
import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import { emptyChat } from "../chat/chatState";
import { EMPTY_DRAFT, changeDraft, draftOf, giveBack, type Draft, type Drafts } from "../chat/drafts";
import { emptySessionChats, sessionChatsReducer } from "../chat/sessionChats";
import { DEFAULT_TITLE, isUnnamed, titleFromMessage } from "../chat/title";
import { api } from "../lib/api";
import type { Model, ProjectInfo, Provider, SessionData, SessionMeta, SessionRef } from "../lib/types";
import type { Attachment } from "../lib/bindings/Attachment";
import { useWorkspaceOrder } from "./useWorkspaceOrder";
import { pickFile } from "../lib/pickFile";

/** The draft of the start screen, before its session exists. */
const START = "";

const sameRef = (a: SessionRef | null, b: SessionRef | null) =>
  !!a && !!b && a.project === b.project && a.sessionId === b.sessionId;

/** App-level state and actions: projects, the open session, and its chat. */
export function useSpecsApp() {
  const [projects, setProjects] = useState<ProjectInfo[]>([]);
  const ordered = useWorkspaceOrder(projects);
  const addProject = ordered.addProject;
  const addSession = ordered.addSession;
  const [selected, setSelected] = useState<SessionRef | null>(null);
  const [session, setSession] = useState<SessionData | null>(null);
  // Every session's chat, so one can keep answering while another is open.
  const [chats, dispatch] = useReducer(sessionChatsReducer, emptySessionChats);
  const chat = {
    ...((selected && chats.chats[selected.sessionId]) || emptyChat),
    plan: chats.plan,
  };
  const [error, setError] = useState<string | null>(null);
  /** Why the open session could not be read. */
  /** Why the projects and sessions could not be listed; it goes away once they can. */
  const [listError, setListError] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [drafts, setDrafts] = useState<Drafts>({});
  /** The project a session started from the start screen goes to ("" = none). */
  const [startProject, setStartProject] = useState("");
  /** The mode of the session the start screen will make. */
  const [startMode, setStartMode] = useState<Mode>("auto");
  /** The session deleted last, while it can be brought back. */
  const [deleted, setDeleted] = useState<{ ref: SessionRef; title: string; wasOpen: boolean } | null>(null);
  const [diagramDetached, setDiagramDetached] = useState(false);
  const [models, setModels] = useState<Model[]>([]);
  const [selectedModel, setSelectedModel] = useState("");
  // Reasoning effort for the next message ("" = the CLI's default); remembered across runs.
  const [effort, setEffortState] = useState(() => {
    try {
      return localStorage.getItem("effort") ?? "";
    } catch {
      return "";
    }
  });
  const setEffort = useCallback((value: string) => {
    setEffortState(value);
    try {
      localStorage.setItem("effort", value);
    } catch {
      // Not remembered; still used for this run.
    }
  }, []);

  const reloadModels = useCallback(async () => {
    try {
      const list = await api.listModels();
      setModels(list);
      setSelectedModel((current) => {
        const usable = list.filter((m) => !m.locked);
        return usable.some((m) => m.id === current) ? current : (usable[0]?.id ?? "");
      });
    } catch (e) {
      setError(String(e));
    }
  }, []);
  // A session belongs to the provider of its first message ("Claude", "Antigravity").
  const sessionProvider =
    session?.meta.started && session.meta.provider ? displayName(session.meta.provider) : undefined;
  useEffect(() => {
    if (!sessionProvider) return;
    setSelectedModel((current) => {
      const own = models.filter((m) => m.provider === sessionProvider && !m.locked);
      return own.some((m) => m.id === current) ? current : (own[0]?.id ?? current);
    });
  }, [sessionProvider, models]);

  // Read inside the event listener, which is registered only once.
  const selectedRef = useRef<SessionRef | null>(null);
  selectedRef.current = selected;

  const refresh = useCallback(async () => {
    try {
      setProjects(await api.listProjects());
      setListError(null);
    } catch (e) {
      setListError(String(e));
    }
  }, []);

  useEffect(() => {
    refresh();
    reloadModels();
    const unlisten = api.onChatEvent(({ sessionId, event }) => {
      dispatch({ type: "event", sessionId, event, at: Date.now() });
      if (event.kind === "finished") refresh();
    });
    const unlistenDocked = api.onDiagramDocked(() => setDiagramDetached(false));
    // Logging in happens in a terminal window: unlock its models when the user comes back.
    window.addEventListener("focus", reloadModels);
    return () => {
      window.removeEventListener("focus", reloadModels);
      unlisten.then((stop) => stop());
      unlistenDocked.then((stop) => stop());
    };
  }, [refresh, reloadModels]);

  const openTitle = session?.meta.title;
  useEffect(() => {
    if (diagramDetached && selected && openTitle) {
      api.openDiagramWindow(selected, openTitle).catch((e) => setError(String(e)));
    }
  }, [diagramDetached, selected, openTitle]);

  const draftKey = selected?.sessionId ?? START;
  const setDraft = useCallback(
    (change: (draft: Draft) => Draft) => setDrafts((all) => changeDraft(all, draftKey, change)),
    [draftKey],
  );

  const open = useCallback(async (ref: SessionRef) => {
    setSelected(ref);
    selectedRef.current = ref;
    setLoadError(null);
    // Never pair the new selection with the previous session's data while loading.
    setSession(null);
    try {
      const [data, running] = await Promise.all([
        api.loadSession(ref),
        // The backend knows which turns are still going, also after a UI reload.
        api.runningSessions().catch(() => [] as string[]),
      ]);
      // A slower answer for a session left meanwhile must not replace the open one.
      if (sameRef(ref, selectedRef.current)) setSession(data);
      dispatch({
        type: "opened",
        sessionId: ref.sessionId,
        transcript: data.transcript,
        running: running.includes(ref.sessionId),
        context: data.meta.context,
      });
    } catch (e) {
      if (sameRef(ref, selectedRef.current)) setLoadError(String(e));
    }
  }, []);

  /** Leave the open session for the start screen. */
  const close = useCallback(() => {
    setSelected(null);
    selectedRef.current = null;
    setSession(null);
    setLoadError(null);
  }, []);

  /** The start screen, for a project ("" = none). Its session is made by the first message. */
  const newSession = useCallback(
    (project = "") => {
      close();
      setStartProject(project);
      setStartMode("auto");
    },
    [close],
  );

  const createProject = useCallback(
    async (name: string) => {
      await api.createProject(name);
      addProject(name);
      await refresh();
    },
    [refresh, addProject],
  );

  /** Send a message of a session; one that could not leave goes back to its message box. */
  const deliver = useCallback(
    async (ref: SessionRef, message: Draft) => {
      const { text, attachments } = message;
      const model = selectedModel || null;
      const supported = models.find((m) => m.id === model)?.supportedEfforts;
      const level = supported && !supported.some((value) => value === effort) ? null : effort || null;
      dispatch({ type: "chat", sessionId: ref.sessionId, action: { type: "sent", text, at: Date.now() } });
      try {
        if (attachments.length) await api.sendMessage(ref, text, model, level, attachments);
        else await api.sendMessage(ref, text, model, level);
      } catch (e) {
        dispatch({
          type: "chat",
          sessionId: ref.sessionId,
          action: { type: "sendFailed", message: String(e) },
        });
        setDrafts((all) => giveBack(all, ref.sessionId, message));
      }
    },
    [selectedModel, effort, models],
  );

  /** Show a session that was just made: there is nothing to read from the disk yet. */
  const openNew = useCallback(
    (ref: SessionRef, meta: SessionMeta) => {
      addSession(meta.id);
      dispatch({ type: "opened", sessionId: meta.id, transcript: [], running: false });
      setSelected(ref);
      selectedRef.current = ref;
      setLoadError(null);
      setSession({ meta, scene: "", transcript: [] });
    },
    [addSession],
  );

  /** A new session in a project ("" = none), opened with its first message already sent. */
  const startSession = useCallback(
    async (project: string, message: Draft) => {
      let meta: SessionMeta;
      try {
        meta = await api.createSession(project, titleFromMessage(message.text) || DEFAULT_TITLE);
        if (startMode !== meta.mode) await api.setSessionMode(meta.id, startMode);
      } catch (e) {
        setError(String(e));
        setDrafts((all) => giveBack(all, START, message));
        return;
      }
      const ref = { project, sessionId: meta.id };
      const provider = models.find((m) => m.id === selectedModel)?.provider;
      openNew(
        ref,
        provider ? { ...meta, started: true, provider: provider.toLowerCase() as Provider } : meta,
      );
      void refresh();
      await deliver(ref, message);
    },
    [deliver, models, openNew, refresh, selectedModel, startMode],
  );

  /** Rename a project; an open session of it is closed, since its place changed. */
  const renameProject = useCallback(
    async (project: string, name: string) => {
      await api.renameProject(project, name);
      if (selectedRef.current?.project === project) close();
      await refresh();
    },
    [close, refresh],
  );

  const pinSession = useCallback(
    async (ref: SessionRef, pinned: boolean) => {
      try {
        await api.pinSession(ref.sessionId, pinned);
        await refresh();
      } catch (e) {
        setError(String(e));
      }
    },
    [refresh],
  );
  const pinProject = useCallback(
    async (project: string, pinned: boolean) => {
      try {
        await api.pinProject(project, pinned);
        await refresh();
      } catch (e) {
        setError(String(e));
      }
    },
    [refresh],
  );

  /** Put a session in a project ("" = none); its files stay where they are. */
  const moveSession = useCallback(
    async (ref: SessionRef, project: string) => {
      try {
        await api.moveSession(ref.sessionId, project);
        if (sameRef(ref, selectedRef.current)) setSelected({ project, sessionId: ref.sessionId });
        await refresh();
      } catch (e) {
        setError(String(e));
      }
    },
    [refresh],
  );

  /** Delete a session at once; `undoDelete` brings it back. */
  const deleteSession = useCallback(
    async (ref: SessionRef) => {
      const title =
        projects.find((p) => p.name === ref.project)?.sessions.find((s) => s.id === ref.sessionId)?.title ??
        "";
      const wasOpen = sameRef(ref, selectedRef.current);
      try {
        await api.deleteSession(ref);
        if (wasOpen) close();
        setDeleted({ ref, title, wasOpen });
        await refresh();
      } catch (e) {
        setError(String(e));
      }
    },
    [close, projects, refresh],
  );

  const undoDelete = useCallback(async () => {
    if (!deleted) return;
    setDeleted(null);
    try {
      await api.restoreSession(deleted.ref);
      await refresh();
      if (deleted.wasOpen && !selectedRef.current) await open(deleted.ref);
    } catch (e) {
      setError(String(e));
    }
  }, [deleted, open, refresh]);
  const forgetDeleted = useCallback(() => setDeleted(null), []);

  /** Delete a project with all its sessions; the page asks first. */
  const deleteProject = useCallback(
    async (project: string) => {
      try {
        await api.deleteProject(project);
        if (selectedRef.current?.project === project) close();
        await refresh();
      } catch (e) {
        setError(String(e));
      }
    },
    [close, refresh],
  );

  const renameSession = useCallback(
    async (ref: SessionRef, title: string) => {
      try {
        const meta = await api.renameSession(ref, title);
        if (sameRef(ref, selectedRef.current)) setSession((s) => (s ? { ...s, meta } : s));
        await refresh();
      } catch (e) {
        setError(String(e));
      }
    },
    [refresh],
  );

  /** Send a message in the open session. */
  const send = useCallback(
    async (message: Draft) => {
      if (!selected || !session) return;
      const provider = models.find((m) => m.id === selectedModel)?.provider;
      const change = (meta: Partial<SessionMeta>) =>
        setSession((s) =>
          s && sameRef(selected, selectedRef.current) ? { ...s, meta: { ...s.meta, ...meta } } : s,
        );
      if (!session.meta.started && provider)
        change({ started: true, provider: provider.toLowerCase() as Provider });
      const isFirstMessage = !chat.items.some((i) => i.role === "user");
      const title = titleFromMessage(message.text);
      if (isFirstMessage && isUnnamed(session.meta.title) && title) {
        // Rename first: a rename holds the session, so a turn started meanwhile is refused.
        await api.renameSession(selected, title).then(
          (meta) => {
            change({ title: meta.title });
            void refresh();
          },
          () => {}, // Only its name: the message matters more.
        );
      }
      await deliver(selected, message);
    },
    [chat.items, deliver, models, refresh, selected, selectedModel, session],
  );

  /**
   * Attach any file; the app removes the personal data it recognises from its text.
   * On the start screen the file needs a session to live in: it is made here, opened
   * with what was typed so far, and null is returned.
   */
  const attach = useCallback(async (): Promise<Attachment | null> => {
    const path = await pickFile("Attach a file", []);
    if (!path) return null;
    if (selected) return api.attachFile(selected, path);
    const meta = await api.createSession(startProject, DEFAULT_TITLE);
    const ref = { project: startProject, sessionId: meta.id };
    let file: Attachment;
    try {
      if (startMode !== meta.mode) await api.setSessionMode(meta.id, startMode);
      file = await api.attachFile(ref, path);
    } catch (e) {
      await api.deleteSession(ref).catch(() => {});
      throw e;
    }
    setDrafts((all) => ({
      ...all,
      [START]: EMPTY_DRAFT,
      [meta.id]: { ...draftOf(all, START), attachments: [file] },
    }));
    openNew(ref, meta);
    void refresh();
    return null;
  }, [openNew, refresh, selected, startMode, startProject]);

  const setSessionDatabase = useCallback(
    /** `ref`: the session to change, when it may no longer be the open one. */
    async (database: string | null, ref: SessionRef | null = selected) => {
      if (!ref) return;
      try {
        await api.setSessionDatabase(ref, database);
        await refresh();
      } catch (e) {
        setError(String(e));
      }
    },
    [refresh, selected],
  );

  /** On the start screen it is kept for the session the first message makes. */
  const setMode = useCallback(
    async (mode: Mode) => {
      if (!selected) {
        setStartMode(mode);
        return;
      }
      try {
        await api.setSessionMode(selected.sessionId, mode);
        await refresh();
      } catch (e) {
        setError(String(e));
      }
    },
    [refresh, selected],
  );

  const login = useCallback((provider: string) => {
    api.loginProvider(provider).catch((e) => setError(String(e)));
  }, []);

  const stop = useCallback(() => {
    if (selected) api.cancelTurn(selected.sessionId);
  }, [selected]);

  const detachDiagram = useCallback(() => setDiagramDetached(true), []);
  const dockDiagram = useCallback(() => {
    // The window's closing event switches the layout back (also when closed directly).
    api.dockDiagramWindow().catch((e) => setError(String(e)));
  }, []);

  return {
    projects: ordered.projects,
    reorderProject: ordered.reorderProject,
    reorderSession: ordered.reorderSession,
    sessionPosition: ordered.sessionPosition,
    selected,
    session,
    chat,
    /** Ids of the sessions whose assistant is answering right now. */
    runningSessions: Object.entries(chats.chats)
      .filter(([, c]) => c.running)
      .map(([id]) => id),
    error,
    dismissError: () => setError(null),
    listError,
    refresh,
    loadError,
    /** What is typed for the open session, or on the start screen. */
    draft: draftOf(drafts, draftKey),
    setDraft,
    startProject,
    setStartProject,
    deleted,
    undoDelete,
    forgetDeleted,
    open,
    close,
    createProject,
    newSession,
    moveSession,
    pinSession,
    pinProject,
    startSession,
    renameProject,
    deleteSession,
    deleteProject,
    renameSession,
    send,
    attach,
    stop,
    diagramDetached,
    detachDiagram,
    dockDiagram,
    models,
    selectedModel,
    setSelectedModel,
    reloadModels,
    effort,
    setEffort,
    login,
    setSessionDatabase,
    startMode,
    setMode,
    sessionProvider,
  };
}

/** "antigravity" -> "Antigravity", as providers are named in the model list. */
function displayName(providerId: Provider) {
  return providerId.charAt(0).toUpperCase() + providerId.slice(1);
}
