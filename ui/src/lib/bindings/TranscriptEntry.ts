import type { AnswerCheck } from "./AnswerCheck";

export type TranscriptEntry = { "role": "user", text: string, } | { "role": "assistant", text: string, } | { "role": "tool", name: string, is_error: boolean, check?: AnswerCheck, } | { "role": "error", message: string, } | { "role": "summarized", };
