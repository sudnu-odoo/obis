import type { CellEdit } from "../lib/bindings/CellEdit";
import { openWorkbook } from "./engine";

declare global {
  interface Window {
    calculate: (base64: string) => Promise<CellEdit[]>;
  }
}

/**
 * The page behind the AI's own changes: it runs without a window, so that a file the AI
 * filled in has the same results as one opened in the panel.
 */
window.calculate = async (base64) => {
  const bytes = Uint8Array.from(atob(base64), (letter) => letter.charCodeAt(0));
  return (await openWorkbook(bytes.buffer)).takeResults();
};
