import { inDesktopApp, pickFolderDialog } from "./desktop";

/** Ask the user for a folder; null when they cancel (or outside the app). */
export async function pickFolder(title: string): Promise<string | null> {
  if (!inDesktopApp()) return null;
  return pickFolderDialog(title);
}
