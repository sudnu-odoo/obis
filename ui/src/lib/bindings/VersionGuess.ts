/**
 * The Odoo version the client modules' manifests are written for.
 */
export type VersionGuess = { "kind": "unknown" } | { "kind": "one", "versions": string } | { "kind": "mixed", "versions": Array<string> };
