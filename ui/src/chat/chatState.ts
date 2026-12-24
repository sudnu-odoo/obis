import type { ContextUse } from "../lib/bindings/ContextUse";
import type { ChatEvent, TranscriptEntry } from "../lib/types";
import { describeStep } from "./steps";

export type ChatItem =
  | { role: "user"; text: string }
  | { role: "assistant"; text: string }
  /** `label` and `detail`: what the step is about, known while the assistant works. */
  | {
      role: "tool";
      id?: string;
      name: string;
      status: "running" | "ok" | "error";
      label?: string;
      detail?: string;
    }
  /** From here on, the assistant knows what came before only as a summary. */
  | { role: "summarized" }
  /** `unsent`: the message itself never left; it is back in the message box. */
  | { role: "error"; message: string; unsent?: boolean };

export interface PlanWindow {
  /** Fraction of the window used, 0..1. */
  utilization: number;
  /** Unix seconds when the window resets. */
  resets_at: number;
}

export interface PlanUsage {
  five_hour: PlanWindow | null;
  seven_day: PlanWindow | null;
}

export interface ChatState {
  items: ChatItem[];
  /** True while the assistant is answering. */
  running: boolean;
  /** When the answer being given was asked for; unknown after the window was reloaded. */
  startedAt?: number;
  /** How long the last answer took. */
  tookMs?: number;
  /** How full the conversation is; unknown until the assistant answered. */
  context?: ContextUse;
  /** Subscription limit usage, once the CLI has reported it. Account-wide, so it survives session switches. */
  plan?: PlanUsage;
}

export type ChatAction =
  | { type: "loaded"; transcript: TranscriptEntry[]; context?: ContextUse }
  | { type: "sent"; text: string; at: number }
  | { type: "sendFailed"; message: string }
  | { type: "event"; event: ChatEvent; at: number };

export const emptyChat: ChatState = { items: [], running: false };

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.type) {
    case "loaded":
      return {
        running: false,
        items: action.transcript.map(fromTranscript),
        context: action.context,
        plan: state.plan,
      };
    case "sent":
      return {
        ...state,
        running: true,
        startedAt: action.at,
        tookMs: undefined,
        items: [
          ...state.items.filter((i) => !(i.role === "error" && i.unsent)),
          { role: "user", text: action.text },
        ],
      };
    case "sendFailed":
      return {
        ...state,
        running: false,
        items: [
          ...withoutLastMessage(state.items),
          { role: "error", message: `Your message was not sent. ${action.message}`, unsent: true },
        ],
      };
    case "event":
      return applyEvent(state, action.event, action.at);
  }
}

function withoutLastMessage(items: ChatItem[]): ChatItem[] {
  return items.at(-1)?.role === "user" ? items.slice(0, -1) : items;
}

/** What the person asked last, to ask it again. */
export function lastQuestion(items: ChatItem[]): string | null {
  const asked = items.filter((i) => i.role === "user").at(-1);
  return asked?.role === "user" ? asked.text : null;
}

/** Whether the latest answer finished a drawing. */
export function lastTurnDrew(items: ChatItem[]): boolean {
  const start = items.map((i) => i.role).lastIndexOf("user");
  return items.slice(start + 1).some(isFinishedDrawing);
}

/** Steps that change the session's drawing; looking at it (diagram_summary) does not count. */
const DRAWING_STEP = /(?:^|__)(?:spec_build|diagram_(?:add_\w+|set_text|move|delete))$/;

export function isFinishedDrawing(item: ChatItem): boolean {
  return item.role === "tool" && item.status === "ok" && DRAWING_STEP.test(item.name);
}

function fromTranscript(entry: TranscriptEntry): ChatItem {
  if (entry.role === "tool") {
    return { role: "tool", name: entry.name, status: entry.is_error ? "error" : "ok" };
  }
  return entry;
}

function applyEvent(state: ChatState, event: ChatEvent, at: number): ChatState {
  const items = state.items;
  switch (event.kind) {
    case "text_delta": {
      const last = items.at(-1);
      if (last?.role === "assistant") {
        return { ...state, items: [...items.slice(0, -1), { ...last, text: last.text + event.text }] };
      }
      return { ...state, items: [...items, { role: "assistant", text: event.text }] };
    }
    case "tool_started":
      return {
        ...state,
        items: [
          ...items,
          {
            role: "tool",
            id: event.id,
            name: event.name,
            status: "running",
            ...describeStep(event.name, event.input),
          },
        ],
      };
    case "tool_finished":
      return {
        ...state,
        items: items.map((item) =>
          item.role === "tool" && item.id === event.id
            ? { ...item, status: event.is_error ? "error" : "ok" }
            : item,
        ),
      };
    case "usage":
      return {
        ...state,
        context: state.context && {
          ...state.context,
          window: event.context_window ?? state.context.window,
        },
      };
    case "context_size":
      return { ...state, context: { tokens: event.tokens, window: state.context?.window ?? null } };
    case "compacted":
      return { ...state, items: [...items, { role: "summarized" }] };
    case "plan_usage":
      return { ...state, plan: { five_hour: event.five_hour, seven_day: event.seven_day } };
    case "finished":
      return {
        ...state,
        running: false,
        startedAt: undefined,
        tookMs: state.startedAt === undefined ? undefined : at - state.startedAt,
        items: event.is_error
          ? [...items, { role: "error", message: event.message ?? "Something went wrong." }]
          : items,
      };
    case "warning":
      return { ...state, items: [...items, { role: "error", message: event.message }] };
    case "conversation":
      // Only the backend needs it (to resume the conversation).
      return state;
    default:
      // An event this UI does not know yet: never lose the chat over it.
      return state;
  }
}
