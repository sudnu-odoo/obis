import type { Provider } from "./Provider";

export type Settings = { 
/**
 * AI assistant used for new sessions.
 */
provider: Provider, 
/**
 * Odoo version used for screenshots when the user does not name one.
 */
defaultVersion: string, 
/**
 * Create screenshot databases with Odoo demo data (realistic records).
 */
demoData: boolean, 
/**
 * Look for a new version of the app at start, then once a day.
 */
autoUpdateCheck: boolean, };
