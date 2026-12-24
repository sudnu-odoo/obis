/**
 * How full the conversation with the assistant is. `window`: what fits in it, `null`
 * until an answer told.
 */
export type ContextUse = { tokens: number, window: number | null, };
