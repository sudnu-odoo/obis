import { useCallback, useEffect, useRef, useState } from "react";
import { Icon } from "../components/Icon";
import { copyAnswer } from "../lib/copyAnswer";
import type { CellEdit } from "../lib/bindings/CellEdit";
import type { SpreadsheetFile } from "../lib/bindings/SpreadsheetFile";
import { saveFile } from "../lib/saveFile";
import type { FileRef } from "../lib/types";
import { openWorkbook, type OpenWorkbook } from "./engine";
import { mountWorkbook } from "./mount";
import { copySheet } from "./sheetHtml";

export interface SpreadsheetSource {
  open: (file: FileRef) => Promise<SpreadsheetFile>;
  version: (file: FileRef) => Promise<string>;
  /** The new version, or null when the file changed since `version`: nothing was saved. */
  edit: (file: FileRef, version: string, edits: CellEdit[], results: CellEdit[]) => Promise<string | null>;
}

/** How often the file is looked at for changes made by Obis. */
const LOOK_EVERY = 2000;
/** Quiet time after typing before saving. */
const SAVE_AFTER = 500;
const MESSAGE_FOR = 6000;

function bytesOf(file: SpreadsheetFile): ArrayBuffer {
  return Uint8Array.from(atob(file.contents), (c) => c.charCodeAt(0)).buffer as ArrayBuffer;
}

/** The sheet shown, to come back to it when the file is opened again. */
function showSheet({ model }: OpenWorkbook, name: string | null) {
  const { getters } = model;
  const sheetIdTo = name === null ? undefined : getters.getSheetIdByName(name);
  const sheetIdFrom = getters.getActiveSheetId();
  if (sheetIdTo && sheetIdTo !== sheetIdFrom) model.dispatch("ACTIVATE_SHEET", { sheetIdFrom, sheetIdTo });
}

/**
 * A spreadsheet to read, fill in and copy from. What is typed is saved in the file at
 * once, and what Obis changes in the file shows here.
 */
export default function SpreadsheetView({
  file,
  source,
  onUnreadable,
}: {
  file: FileRef;
  source: SpreadsheetSource;
  onUnreadable: () => void;
}) {
  const grid = useRef<HTMLDivElement>(null);
  const workbook = useRef<OpenWorkbook | null>(null);
  const [state, setState] = useState<"opening" | "open" | "stopped">("opening");
  const isOpen = state === "open";
  const [openings, setOpenings] = useState(1);
  const [message, setMessage] = useState("");
  const messageTimer = useRef<ReturnType<typeof setTimeout>>();
  const tell = useCallback((text: string) => {
    clearTimeout(messageTimer.current);
    setMessage(text);
    messageTimer.current = setTimeout(() => setMessage(""), MESSAGE_FOR);
  }, []);
  const giveUp = useRef(onUnreadable);
  giveUp.current = onUnreadable;

  useEffect(() => {
    const element = grid.current;
    if (!element) return;
    let isCurrent = true;
    let version = "";
    let sheetShown: string | null = null;
    let close = () => {};
    let saveTimer: ReturnType<typeof setTimeout> | undefined;
    // One thing at a time: opening, saving, and looking for changes.
    let turn = Promise.resolve();
    const next = (work: () => Promise<void>) => {
      turn = turn.then(work).catch((e) => {
        if (isCurrent) tell(String(e));
      });
    };

    const show = async () => {
      const read = await source.open(file);
      const opened = await openWorkbook(bytesOf(read), file.output ? tell : undefined);
      if (!isCurrent) return;
      close();
      element.replaceChildren();
      showSheet(opened, sheetShown);
      const unmount = await mountWorkbook(opened, element, tell, () => isCurrent && setState("stopped"));
      version = read.version;
      workbook.current = opened;
      const onUpdate = () => {
        sheetShown = opened.model.getters.getActiveSheetName();
        clearTimeout(saveTimer);
        saveTimer = setTimeout(() => next(save), SAVE_AFTER);
      };
      opened.model.on("update", element, onUpdate);
      close = () => {
        opened.model.off("update", element);
        unmount();
      };
      if (!isCurrent) return close();
      setState("open");
    };

    const save = async () => {
      const edits = workbook.current?.takeEdits() ?? [];
      if (!workbook.current || !edits.length) return;
      try {
        const saved = await source.edit(file, version, edits, workbook.current.takeResults());
        if (saved !== null) {
          version = saved;
          return tell("Saved");
        }
        tell("Obis changed this spreadsheet at the same time. Your last entry was not saved: type it again.");
      } catch (e) {
        tell(String(e));
      }
      if (isCurrent) await show();
    };

    const look = async () => {
      const isTyping = element.querySelector(".o-grid-composer") !== null;
      if (!isCurrent || isTyping || (await source.version(file)) === version) return;
      await save();
      if ((await source.version(file)) !== version) await show();
    };

    next(() => show().catch(() => giveUp.current()));
    const timer = setInterval(() => version && next(look), LOOK_EVERY);
    return () => {
      clearInterval(timer);
      clearTimeout(saveTimer);
      next(async () => {
        await save();
        close();
      });
      isCurrent = false;
      setState("opening");
    };
  }, [file, source, tell, openings]);

  const copy = async () => {
    if (!workbook.current) return;
    const { html, text } = copySheet(workbook.current.model);
    await copyAnswer(html, text);
    tell("Copied. Paste it in Google Sheets or Excel.");
  };
  const download = async () => {
    const bytes = bytesOf(await source.open(file));
    const isSaved = await saveFile(new Blob([bytes]), file.name, "Spreadsheet", "xlsx");
    if (isSaved) tell("Downloaded with its formulas. In Google Sheets: File, Import.");
  };

  return (
    <div className="workbook" onKeyDown={(e) => isOpen && e.stopPropagation()}>
      <div className="workbook-bar">
        <span className="workbook-status" role="status">
          {message}
        </span>
        <button type="button" className="btn btn-small" disabled={!isOpen} onClick={() => void copy()}>
          <Icon name="copy" size={14} /> Copy sheet
        </button>
        <button type="button" className="btn btn-small" disabled={!isOpen} onClick={() => void download()}>
          <Icon name="download" size={14} /> Download
        </button>
      </div>
      {state === "stopped" && (
        <div className="artifact-placeholder" role="alert">
          <p>This spreadsheet could not be shown any further.</p>
          <button type="button" className="btn" onClick={() => setOpenings((n) => n + 1)}>
            Open it again
          </button>
        </div>
      )}
      {state === "opening" && (
        <div className="sheet-loading">
          <span className="spinner" aria-hidden="true" /> Opening the spreadsheet…
        </div>
      )}
      <div className="workbook-grid" ref={grid} />
    </div>
  );
}
