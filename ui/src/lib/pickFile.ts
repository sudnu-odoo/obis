import { inDesktopApp, pickFileDialog } from "./desktop";

/** Ask the user for one file of the given kinds; null when they cancel (or outside the app). */
export async function pickFile(
  title: string,
  kinds: { name: string; extensions: string[] }[],
): Promise<string | null> {
  if (!inDesktopApp()) return null;
  return pickFileDialog(
    title,
    kinds.flatMap((k) => k.extensions),
  );
}
