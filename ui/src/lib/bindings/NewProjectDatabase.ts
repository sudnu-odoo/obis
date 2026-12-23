/**
 * A database the person makes in a project.
 */
export type NewProjectDatabase = { label: string, version: string, enterprise: boolean, demoData: boolean, 
/**
 * Odoo apps to install with it (technical names).
 */
apps: Array<string>, 
/**
 * Install the client modules on it.
 */
clientModules: boolean, 
/**
 * Install the Studio customizations on it.
 */
studio: boolean, };
