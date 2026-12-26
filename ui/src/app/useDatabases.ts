import { useCallback, useEffect, useState } from "react";
import { api } from "../lib/api";
import { openExternal } from "../lib/openExternal";
import type { DatabaseForm, DatabaseInfo, NewDatabase } from "../lib/types";

/** What is happening to a database right now, shown on its row. */
export type DatabaseBusy = "starting" | "stopping" | "copying" | "resetting" | "deleting" | "installing";

/** The local Odoo databases and the actions on them. */
export function useDatabases() {
  const [databases, setDatabases] = useState<DatabaseInfo[]>([]);
  /** Database name → the project it belongs to. */
  const [owners, setOwners] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<Record<string, DatabaseBusy>>({});
  const [creating, setCreating] = useState(false);
  /** Why the last action failed. */
  const [error, setError] = useState<string | null>(null);
  /** Why the list could not be read; it goes away by itself once it can. */
  const [listError, setListError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      setDatabases(await api.listDatabases());
      setListError(null);
      // Which project owns each database only refines the list: never let it hide the databases.
      const byProject = await api.databaseProjects().catch(() => null);
      if (byProject)
        // A fresh but equal map would re-render every reader for nothing.
        setOwners((old) => (JSON.stringify(old) === JSON.stringify(byProject) ? old : byProject));
    } catch (e) {
      setListError(String(e));
    }
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  /** Run an action on one database, marking it busy and reloading the list after. */
  const act = useCallback(
    async <T>(name: string, what: DatabaseBusy, action: () => Promise<T>): Promise<T | undefined> => {
      setBusy((b) => ({ ...b, [name]: what }));
      try {
        const out = await action();
        setError(null);
        return out;
      } catch (e) {
        setError(String(e));
        return undefined;
      } finally {
        setBusy((b) => {
          const next = { ...b };
          delete next[name];
          return next;
        });
        await reload();
      }
    },
    [reload],
  );

  /**
   * Add a module folder or a Studio export to databases outside projects and
   * install it on each, one database after the other.
   */
  const addCustomization = useCallback(
    async (names: string[], kind: "clientModules" | "studio", path: string) => {
      for (const name of names) {
        await act(name, "installing", async () => {
          const owner = await api.ownDatabaseCustomizations(name);
          if (kind === "clientModules") await api.addProjectModuleFolder(owner, path);
          else await api.importProjectStudio(owner, path);
          await api.installProjectModules(owner);
        });
      }
    },
    [act],
  );

  const create = useCallback(
    async (database: NewDatabase) => {
      setCreating(true);
      try {
        const made = await api.createDatabase(database);
        setError(null);
        return made;
      } catch (e) {
        setError(String(e));
        return undefined;
      } finally {
        setCreating(false);
        await reload();
      }
    },
    [reload],
  );

  const open = useCallback(
    (db: DatabaseInfo) =>
      act(db.name, "starting", async () => {
        await openExternal(await api.startDatabase(db.name));
      }),
    [act],
  );

  const start = useCallback(
    (db: DatabaseInfo) =>
      act(db.name, "starting", async () => {
        await api.startDatabase(db.name);
      }),
    [act],
  );

  const stop = useCallback(
    (db: DatabaseInfo) => act(db.name, "stopping", () => api.stopDatabase(db.name)),
    [act],
  );

  const rename = useCallback(
    async (db: DatabaseInfo, label: string) => {
      try {
        await api.renameDatabase(db.name, label);
        setError(null);
      } catch (e) {
        setError(String(e));
      }
      await reload();
    },
    [reload],
  );

  const protect = useCallback(
    async (db: DatabaseInfo, on: boolean) => {
      try {
        await api.protectDatabase(db.name, on);
        setError(null);
      } catch (e) {
        setError(String(e));
      }
      await reload();
    },
    [reload],
  );

  const duplicate = useCallback(
    (db: DatabaseInfo, label: string) => act(db.name, "copying", () => api.duplicateDatabase(db.name, label)),
    [act],
  );

  /** Reset without asking: the page confirms first. */
  const reset = useCallback(
    (db: DatabaseInfo) => act(db.name, "resetting", () => api.resetDatabase(db.name)),
    [act],
  );

  /** Delete without asking: the page confirms first. Whether it is gone. */
  const remove = useCallback(
    async (db: DatabaseInfo) =>
      !!(await act(db.name, "deleting", async () => {
        await api.deleteDatabase(db.name);
        return true;
      })),
    [act],
  );

  /** What the form suggests for a version; a plain default when it cannot be asked. */
  const formFor = useCallback(
    (version: string): Promise<DatabaseForm> =>
      api.databaseForm(version).catch(() => ({ suggestedLabel: "", enterpriseAvailable: false })),
    [],
  );

  return {
    databases,
    owners,
    formFor,
    busy,
    creating,
    error,
    listError,
    dismissError: () => setError(null),
    reload,
    create,
    open,
    start,
    stop,
    rename,
    protect,
    duplicate,
    reset,
    remove,
    addCustomization,
  };
}

export type Databases = ReturnType<typeof useDatabases>;
