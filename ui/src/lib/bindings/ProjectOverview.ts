import type { Drawing } from "./Drawing";
import type { ProjectFile } from "./ProjectFile";

/**
 * Everything a project holds, for its page: each session's drawing and every file.
 */
export type ProjectOverview = { drawings: Array<Drawing>, files: Array<ProjectFile>, };
