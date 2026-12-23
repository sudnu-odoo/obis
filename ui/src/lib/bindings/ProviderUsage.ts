import type { Provider } from "./Provider";
import type { UsageWindow } from "./UsageWindow";

/**
 * What the status bar shows for one AI service.
 */
export type ProviderUsage = { provider: Provider, 
/**
 * The plan, e.g. "Team"; None when unknown.
 */
plan: string | null, session: UsageWindow | null, weekly: UsageWindow | null, 
/**
 * False when the service does not report usage (Antigravity) or is not signed in.
 */
available: boolean, 
/**
 * Why the last refresh failed; the windows are then the last good ones.
 */
error: string | null, 
/**
 * When the windows were fetched, in Unix milliseconds; None before any success.
 */
updatedAt: number | null, };
