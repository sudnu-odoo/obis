import { inDesktopApp, openUrl } from "./desktop";

/** Open a link in the user's browser (the app's webview cannot open new tabs). */
export async function openExternal(url: string): Promise<void> {
  if (!/^https?:\/\//i.test(url)) return;
  if (inDesktopApp()) await openUrl(url);
  else window.open(url, "_blank", "noreferrer");
}
