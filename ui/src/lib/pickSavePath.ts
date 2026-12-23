import { inDesktopApp, pickSavePathDialog } from "./desktop";

/** Ask where to save a file; null when they cancel (or outside the app). */
export async function pickSavePath(
  title: string,
  suggestedName: string,
  kind: { name: string; extensions: string[] },
): Promise<string | null> {
  if (!inDesktopApp()) return null;
  return pickSavePathDialog(title, suggestedName, kind.extensions);
}
