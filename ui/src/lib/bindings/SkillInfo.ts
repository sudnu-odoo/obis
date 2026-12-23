/**
 * A skill as listed: what it is for, without its instructions.
 */
export type SkillInfo = { 
/**
 * Its `/` token in a message, e.g. "impact-check".
 */
id: string, name: string, 
/**
 * When to use it; the AI decides from this.
 */
description: string, 
/**
 * Shipped with the app: it can be read and duplicated, not changed.
 */
builtIn: boolean, 
/**
 * Unix time in milliseconds; 0 for built-in skills.
 */
updatedAt: number, };
