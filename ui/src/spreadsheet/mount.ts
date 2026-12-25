import { Spreadsheet } from "@odoo/o-spreadsheet";
import "./utilities.css";
import "@odoo/o-spreadsheet/dist/o_spreadsheet.css";
import templates from "@odoo/o-spreadsheet/dist/o_spreadsheet.xml?raw";
import { App, type Component } from "@odoo/owl";
import { provideCharts } from "./charts";
import { copyZone } from "./sheetHtml";
import type { OpenWorkbook } from "./engine";

interface WebClipboard {
  write: (content: Record<string, unknown>) => Promise<unknown>;
}

/** Owl takes the whole app away at an error it cannot handle; this says when it did. */
class WatchedApp extends App {
  onStopped = () => {};

  handleError(...args: Parameters<App["handleError"]>) {
    try {
      super.handleError(...args);
    } catch (e) {
      this.onStopped();
      throw e;
    }
  }
}

/**
 * Show a workbook in `element`; returns how to take it away. `onStopped` is called when the
 * engine broke down and the workbook is no longer shown.
 */
export async function mountWorkbook(
  { model }: OpenWorkbook,
  element: HTMLElement,
  onMessage: (text: string) => void,
  onStopped: () => void,
): Promise<() => void> {
  provideCharts();
  const app = new WatchedApp(Spreadsheet, {
    templates,
    // The full grid also in a narrow panel: the phone layout hides what is typed.
    env: { isSmall: false } as InstanceType<typeof Spreadsheet>["env"],
    props: {
      model,
      notifyUser: ({ text }: { text: string }) => onMessage(text),
      raiseError: (text: string, onClose?: () => void) => {
        onMessage(text);
        onClose?.();
      },
      // Asked for destructive actions, none of which are possible here.
      askConfirmation: () => {},
    },
  });
  let isRunning = true;
  app.onStopped = () => {
    isRunning = false;
    onStopped();
  };
  const mounted = (await app.mount(element)) as Component & { env: { clipboard: WebClipboard } };
  copyWithFormatting(model, mounted.env.clipboard);
  const observer = new ResizeObserver(() => window.dispatchEvent(new Event("resize")));
  observer.observe(element);
  return () => {
    observer.disconnect();
    if (isRunning) app.destroy();
  };
}

/**
 * Ctrl+C gives other programs the cells with their borders, sizes and number formats;
 * the engine's own marker stays around them, for pasting back into the workbook.
 */
function copyWithFormatting(model: OpenWorkbook["model"], clipboard: WebClipboard) {
  const write = clipboard.write.bind(clipboard);
  clipboard.write = (content) => {
    const html = content["text/html"];
    const marker = typeof html === "string" ? /^<div data-osheet-clipboard-id=[^>]*>/.exec(html)?.[0] : null;
    if (!marker) return write(content);
    const copied = copyZone(model, model.getters.getSelectedZone());
    return write({ "text/html": `${marker}${copied.html}</div>`, "text/plain": copied.text });
  };
}
