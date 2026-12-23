import type { Cause } from "./Cause";
import type { FixKind } from "./FixKind";

/**
 * One thing the app needs, as the setup screen shows it.
 */
export type Requirement = { 
/**
 * "engine", "postgresql", "git" or "pdf".
 */
key: string, label: string, ok: boolean, 
/**
 * What is wrong, in plain words (empty when ok).
 */
problem: string, cause: Cause | null, 
/**
 * Why it matters, or what the person does when the app cannot fix it.
 */
help: string, fix: FixKind | null, };
