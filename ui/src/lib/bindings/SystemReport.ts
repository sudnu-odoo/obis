import type { Requirement } from "./Requirement";

/**
 * Everything the app needs from the system, with what is missing.
 */
export type SystemReport = { requirements: Array<Requirement>, 
/**
 * Nothing to install or start.
 */
ready: boolean, };
