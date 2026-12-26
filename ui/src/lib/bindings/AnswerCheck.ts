/**
 * How far the assistant checked an answer, and why that far.
 */
export type AnswerCheck = { depth: "balanced" | "deeper", reason: string, };
