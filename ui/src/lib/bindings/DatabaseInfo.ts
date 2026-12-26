/**
 * One database, as the app shows it.
 */
export type DatabaseInfo = { 
/**
 * PostgreSQL name, always `specs_*`.
 */
name: string, 
/**
 * The name people see, e.g. "Sales demo".
 */
label: string, version: string, 
/**
 * Apps asked for (technical names).
 */
modules: Array<string>, demoData: boolean, enterprise: boolean, 
/**
 * Made by the assistant for screenshots rather than by a person.
 */
auto: boolean, 
/**
 * Folders of the client's modules this database runs with (its project's).
 */
extraAddons: Array<string>, 
/**
 * The person wants it kept as it is: nothing is installed, made or changed in it.
 */
protected: boolean, 
/**
 * Unix time in milliseconds.
 */
createdAt: number, lastUsed: number, sizeBytes: number, running: boolean, };
