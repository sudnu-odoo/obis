/**
 * Why a client module cannot be installed on a database.
 */
export type CantInstallReason = { "kind": "missingDependency", module: string, } | { "kind": "otherVersion", version: string, } | { "kind": "odooError", log: string, };
