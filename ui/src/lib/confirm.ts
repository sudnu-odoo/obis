import { confirmDialog, inDesktopApp } from "./desktop";

/** Yes/no question with a native dialog in the app, the browser's confirm otherwise. */
export async function confirmAction(message: string, title: string): Promise<boolean> {
  if (!inDesktopApp()) return window.confirm(message);
  return confirmDialog(message, title);
}
