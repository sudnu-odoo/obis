import type { CantInstallReason } from "./CantInstallReason";

/**
 * Where a client module stands on one database.
 */
export type ModuleState = { "kind": "upToDate" } | { "kind": "updateReady" } | { "kind": "notInstalled" } | { "kind": "cantInstall", reason: CantInstallReason, } | { "kind": "removedFromFolder" };
