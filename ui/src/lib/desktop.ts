// The UI's only link to the Python backend: commands over HTTP, events over one
// WebSocket. Outside the desktop app (vite preview, tests) there is no token and
// `inDesktopApp()` is false.

const TOKEN_KEY = "appToken";

function readToken(): string | null {
  const params = new URLSearchParams(window.location.search);
  const fromUrl = params.get("token");
  if (fromUrl) sessionStorage.setItem(TOKEN_KEY, fromUrl);
  return fromUrl ?? sessionStorage.getItem(TOKEN_KEY);
}

const token = typeof window === "undefined" ? null : readToken();

export function inDesktopApp(): boolean {
  return token !== null;
}

export async function invoke<T>(command: string, args: Record<string, unknown> = {}): Promise<T> {
  const response = await fetch(`/api/invoke/${command}`, {
    method: "POST",
    headers: { "content-type": "application/json", "x-app-token": token ?? "" },
    body: JSON.stringify(args),
  });
  const text = await response.text();
  const body: unknown = text ? JSON.parse(text) : null;
  if (!response.ok) throw typeof body === "string" ? body : JSON.stringify(body);
  return body as T;
}

export type UnlistenFn = () => void;
export interface AppEvent<T> {
  event: string;
  payload: T;
}

type Handler = (message: AppEvent<unknown>) => void;
const handlers = new Map<string, Set<Handler>>();
let socket: WebSocket | null = null;

function connect() {
  if (socket || !token) return;
  const url = new URL(`/api/events?token=${encodeURIComponent(token)}`, window.location.href);
  url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
  socket = new WebSocket(url);
  socket.onmessage = (raw) => {
    const message = JSON.parse(String(raw.data)) as AppEvent<unknown>;
    handlers.get(message.event)?.forEach((handle) => handle(message));
  };
  socket.onclose = () => {
    socket = null;
    setTimeout(connect, 500);
  };
}

export function listen<T>(event: string, handler: (message: AppEvent<T>) => void): Promise<UnlistenFn> {
  connect();
  const set = handlers.get(event) ?? new Set();
  set.add(handler as Handler);
  handlers.set(event, set);
  return Promise.resolve(() => set.delete(handler as Handler));
}

export function pickFolderDialog(title: string): Promise<string | null> {
  return invoke("pick_folder", { title });
}

export function pickFileDialog(title: string, extensions: string[]): Promise<string | null> {
  return invoke("pick_file", { title, extensions });
}

export function pickSavePathDialog(
  title: string,
  suggestedName: string,
  extensions: string[],
): Promise<string | null> {
  return invoke("pick_save_path", { title, suggestedName, extensions });
}

export function confirmDialog(message: string, title: string): Promise<boolean> {
  return invoke("confirm", { message, title });
}

export function openUrl(url: string): Promise<void> {
  return invoke("open_url", { url });
}

/** Zoom the whole window like a browser does, so the diagram stays exact. */
export function setZoom(size: number) {
  if (inDesktopApp()) invoke("set_zoom", { size }).catch(() => {});
}
