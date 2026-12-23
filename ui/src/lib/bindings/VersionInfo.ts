import type { SourceState } from "./SourceState";

/**
 * A version on this computer, for the versions list.
 */
export type VersionInfo = { version: string, community: SourceState, enterprise: SourceState, 
/**
 * Unix time in milliseconds of the last update (0 when unknown).
 */
updated: number, 
/**
 * The version's own files on this computer.
 */
sizeBytes: number, 
/**
 * Where each edition's files really are (a download or the person's folder).
 */
communityPath: string | null, enterprisePath: string | null, 
/**
 * The version's Odoo engine is on this computer.
 */
pythonReady: boolean, };
