import { useCallback, useEffect, useState } from "react";
import Sheet from "./Sheet";
import ProjectContextDialog, { type ProjectContextActions } from "./ProjectContextDialog";
import ProjectDatabaseDetails from "./ProjectDatabaseDetails";
import type { ProjectDatabaseActions } from "./ProjectDatabases";
import type { ProjectDatabase } from "../lib/bindings/ProjectDatabase";

export interface DatabaseDetailsActions
  extends ProjectContextActions,
    Pick<
      ProjectDatabaseActions,
      "projectDatabases" | "installCustomization" | "openDatabase" | "stopDatabase" | "setDefaultDatabase"
    > {
  /** The owner name under which a database outside projects keeps its custom modules and Studio export. */
  ownCustomizations: (database: string) => Promise<string>;
}

export interface DatabaseDetailsProps {
  database: string;
  /** The project it belongs to, if any. */
  project: string | null;
  /** How many sessions use it, in any project. */
  sessions: number;
  actions: DatabaseDetailsActions;
  onClose: () => void;
}

/**
 * One database of the Databases page: its facts, and its custom modules and Studio
 * import, which a database in a project shares with that project.
 */
export default function DatabaseDetails({
  database,
  project,
  sessions,
  actions,
  onClose,
}: DatabaseDetailsProps) {
  const [owner, setOwner] = useState<string | null>(project);
  const [details, setDetails] = useState<ProjectDatabase | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (project) setOwner(project);
    else actions.ownCustomizations(database).then(setOwner, (e) => setError(String(e)));
  }, [actions, database, project]);

  const reload = useCallback(async () => {
    if (!owner) return;
    try {
      const found = (await actions.projectDatabases(owner)).find((d) => d.name === database);
      if (found) setDetails(found);
      else setError("This database is no longer there.");
    } catch (e) {
      setError(String(e));
    }
  }, [actions, owner, database]);
  useEffect(() => void reload(), [reload]);

  const run = async (what: string, action: () => Promise<void>) => {
    setBusy(what);
    setError(null);
    try {
      await action();
      await reload();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Sheet title="Database" className="databases-sheet" onClose={onClose}>
      {owner && details ? (
        <ProjectDatabaseDetails
          database={{ ...details, chats: sessions }}
          busy={busy}
          error={error}
          onOpen={() => run("open", () => actions.openDatabase(database))}
          onStop={() => run("stop", () => actions.stopDatabase(database))}
          onSetDefault={
            project ? () => run("default", () => actions.setDefaultDatabase(project, database)) : undefined
          }
          onInstall={(customization) =>
            run("install", () => actions.installCustomization(owner, [database], customization))
          }
          customizations={(row) => (
            <ProjectContextDialog
              project={owner}
              actions={actions}
              onClose={onClose}
              embedded
              rows={[row]}
              installTarget={project ? undefined : "this database"}
              onChanged={() => void reload()}
            />
          )}
        />
      ) : error ? (
        <div role="alert" className="dialog-error">
          {error}
        </div>
      ) : (
        <div className="sheet-loading" role="status">
          <span className="spinner" aria-hidden="true" /> Loading the database…
        </div>
      )}
    </Sheet>
  );
}
