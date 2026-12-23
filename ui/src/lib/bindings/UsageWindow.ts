/**
 * One limit window: how much is used, and when it starts again.
 */
export type UsageWindow = { 
/**
 * 0–100.
 */
usedPercent: number, 
/**
 * When the window resets: an RFC 3339 date, or Unix seconds as digits.
 */
resetsAt: string | null, };
