import type { ModuleSource } from "./ModuleSource";

export type ContextModule = { name: string, source: ModuleSource, 
/**
 * Where a custom module was imported from.
 */
path: string | null, };
