/**
 * What the "New database" form asks for.
 */
export type NewDatabase = { label: string, version: string, modules: Array<string>, demoData: boolean, 
/**
 * Run with the enterprise source (only where this computer has it).
 */
enterprise: boolean, };
