import type { Provider } from "./Provider";

/**
 * Readiness of one provider, shown in Settings and used to lock its models.
 */
export type ProviderStatus = { provider: Provider, 
/**
 * Display name, e.g. "Antigravity".
 */
name: string, installed: boolean, loggedIn: boolean, };
