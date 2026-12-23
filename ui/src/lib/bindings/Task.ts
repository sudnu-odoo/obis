import type { TaskState } from "./TaskState";

/**
 * A long setup step, as the UI shows it.
 */
export type Task = { state: TaskState, 
/**
 * 0..=100 while downloading; none while waiting on something without progress.
 */
progress: number | null, 
/**
 * What is happening, or what went wrong, in plain words.
 */
message: string, };
