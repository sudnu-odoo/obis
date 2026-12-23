/**
 * Whether a version's source is there.
 */
export type SourceState = { "state": "missing" } | { "state": "ready", linked: boolean, };
