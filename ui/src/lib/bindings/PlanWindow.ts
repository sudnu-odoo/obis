/**
 * One rate-limit window: fraction used (0..=1) and when it resets (unix seconds).
 */
export type PlanWindow = { utilization: number, resets_at: number, };
