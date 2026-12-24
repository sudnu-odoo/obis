import type { PlanWindow } from "./PlanWindow";
import type { JsonValue } from "./serde_json/JsonValue";

export type ChatEvent = { "kind": "text_delta", text: string, } | { "kind": "tool_started", id: string, name: string, input: JsonValue, } | { "kind": "tool_finished", id: string, is_error: boolean, } | { "kind": "conversation", id: string, } | { "kind": "usage", input_tokens: number, output_tokens: number, context_window?: number | null, } | { "kind": "context_size", tokens: number, } | { "kind": "compacted", } | { "kind": "plan_usage", five_hour: PlanWindow | null, seven_day: PlanWindow | null, } | { "kind": "warning", message: string, } | { "kind": "finished", is_error: boolean, message: string | null, };
