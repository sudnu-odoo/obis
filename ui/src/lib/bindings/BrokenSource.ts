import type { Edition } from "./Edition";

/**
 * A folder the app used for a version that is no longer there (moved or deleted).
 */
export type BrokenSource = { version: string, edition: Edition, 
/**
 * Where it was.
 */
path: string, };
