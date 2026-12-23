import type { SessionMeta } from "./SessionMeta";
import type { TranscriptEntry } from "./TranscriptEntry";

export type SessionData = { meta: SessionMeta, 
/**
 * The `.excalidraw` JSON, as stored.
 */
scene: string, transcript: Array<TranscriptEntry>, };
