import type { ReactNode } from "react";
import { useSessionScene } from "../app/useSessionScene";
import type { SessionRef } from "../lib/types";
import ExcalidrawPanel from "./ExcalidrawPanel";
import type { RowMenuItem } from "./RowMenu";

export interface SessionDiagramProps {
  sessionRef: SessionRef;
  title: string;
  /** Before the title (e.g. the way back to the list). */
  leading?: ReactNode;
  /** More actions for the drawing's menu (e.g. open in its own window). */
  menu?: RowMenuItem[];
}

/**
 * The diagram of one session. The canvas only ever starts from the scene of the
 * session it shows.
 */
export default function SessionDiagram({ sessionRef, title, leading, menu }: SessionDiagramProps) {
  const diagram = useSessionScene(sessionRef);
  if (diagram.loadError) {
    return (
      <div role="alert" className="artifact-placeholder">
        {diagram.loadError}
      </div>
    );
  }
  if (diagram.scene === null) return <div className="artifact-placeholder">Opening the drawing…</div>;
  return (
    <div className="session-diagram">
      {diagram.saveError && (
        <div role="alert" className="banner-error">
          {diagram.saveError}
        </div>
      )}
      <ExcalidrawPanel
        key={diagram.key}
        name={title}
        scene={diagram.scene}
        incoming={diagram.incoming}
        holdSaves={diagram.assistantBusy}
        leading={leading}
        menu={menu}
        onSceneChange={diagram.save}
      />
    </div>
  );
}
