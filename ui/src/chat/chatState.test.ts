import { describe, expect, it } from "vitest";
import {
  answerCheck,
  chatReducer,
  emptyChat,
  lastArtifact,
  type ChatItem,
  type ChatState,
} from "./chatState";
import type { JsonValue } from "../lib/bindings/serde_json/JsonValue";
import type { ChatEvent } from "../lib/types";

const event = (state: ChatState, e: ChatEvent) => chatReducer(state, { type: "event", event: e, at: 5_000 });
const running: ChatState = {
  items: [{ role: "user", text: "hi" }],
  running: true,
};

describe("chatReducer", () => {
  it("loads a saved transcript", () => {
    const state = chatReducer(running, {
      type: "loaded",
      transcript: [
        { role: "user", text: "hi" },
        { role: "tool", name: "Read", is_error: true },
        { role: "assistant", text: "hello" },
        { role: "error", message: "Stopped." },
      ],
    });
    expect(state).toEqual({
      running: false,
      items: [
        { role: "user", text: "hi" },
        { role: "tool", name: "Read", status: "error" },
        { role: "assistant", text: "hello" },
        { role: "error", message: "Stopped." },
      ],
    });
  });

  it("marks the chat as running when the user sends", () => {
    expect(chatReducer(emptyChat, { type: "sent", text: "hi", at: 0 })).toMatchObject(running);
  });

  it("joins text deltas into one reply", () => {
    let s = event(running, { kind: "text_delta", text: "Hel" });
    s = event(s, { kind: "text_delta", text: "lo" });
    expect(s.items).toEqual([
      { role: "user", text: "hi" },
      { role: "assistant", text: "Hello" },
    ]);
  });

  it("tracks tools by id, also in parallel", () => {
    let s = event(running, { kind: "tool_started", id: "a", name: "Read", input: {} });
    s = event(s, { kind: "tool_started", id: "b", name: "Grep", input: {} });
    s = event(s, { kind: "tool_finished", id: "a", is_error: false });
    expect(s.items.slice(1)).toMatchObject([
      { role: "tool", id: "a", name: "Read", status: "ok" },
      { role: "tool", id: "b", name: "Grep", status: "running" },
    ]);
    s = event(s, { kind: "text_delta", text: "after" });
    expect(s.items.at(-1)).toEqual({ role: "assistant", text: "after" });
  });

  it("knows how full the conversation is now, not all that was ever read", () => {
    let s = event(running, { kind: "context_size", tokens: 40_000 });
    s = event(s, { kind: "context_size", tokens: 52_000 });
    s = event(s, { kind: "usage", input_tokens: 92_000, output_tokens: 10, context_window: 1_000_000 });
    expect(s.context).toEqual({ tokens: 52_000, window: 1_000_000 });
  });

  it("marks where the conversation was shortened, and starts from its new size", () => {
    const full = { ...running, context: { tokens: 90_000, window: 1_000_000 } };
    const s = event(event(full, { kind: "compacted" }), { kind: "context_size", tokens: 3_000 });
    expect(s.items.at(-1)).toEqual({ role: "summarized" });
    expect(s.context).toEqual({ tokens: 3_000, window: 1_000_000 });
  });

  it("times an answer from the question to its end", () => {
    const asked = chatReducer(emptyChat, { type: "sent", text: "hi", at: 1_000 });
    expect(asked.startedAt).toBe(1_000);
    expect(event(asked, { kind: "finished", is_error: false, message: null }).tookMs).toBe(4_000);
  });

  it("records plan limits and keeps them when a transcript loads", () => {
    const plan = {
      five_hour: { utilization: 0.21, resets_at: 1794916800 },
      seven_day: null,
    };
    const s = event(running, { kind: "plan_usage", ...plan });
    expect(s.plan).toEqual(plan);
    expect(chatReducer(s, { type: "loaded", transcript: [] }).plan).toEqual(plan);
  });

  it("ignores Antigravity's conversation event instead of losing the chat", () => {
    const s = event(running, { kind: "conversation", id: "c1" });
    expect(s).toEqual(running);
  });

  it("ignores an event kind it does not know, so a newer backend cannot crash it", () => {
    const s = event(running, { kind: "something_new" } as unknown as ChatEvent);
    expect(s).toEqual(running);
  });

  it("takes over how full the conversation was when a session is opened", () => {
    const context = { tokens: 500, window: null };
    expect(chatReducer(running, { type: "loaded", transcript: [], context }).context).toEqual(context);
  });

  it("stops running on success", () => {
    const s = event(running, { kind: "finished", is_error: false, message: null });
    expect(s).toEqual({ ...running, running: false });
  });

  it("shows the error when a turn fails", () => {
    const s = event(running, { kind: "finished", is_error: true, message: "Not logged in" });
    expect(s.running).toBe(false);
    expect(s.items.at(-1)).toEqual({ role: "error", message: "Not logged in" });
  });

  it("shows an error when sending itself fails", () => {
    const s = chatReducer(running, { type: "sendFailed", message: "Claude Code is not installed." });
    expect(s).toEqual({
      running: false,
      items: [
        {
          role: "error",
          message: "Your message was not sent. Claude Code is not installed.",
          unsent: true,
        },
      ],
    });
  });

  it("never mutates the previous state", () => {
    const before = structuredClone(running);
    event(running, { kind: "text_delta", text: "x" });
    expect(running).toEqual(before);
  });
});

describe("lastArtifact", () => {
  const step = (name: string, status: "ok" | "error" = "ok") =>
    ({ role: "tool", name: `mcp__specs__${name}`, status }) as const;
  const asked = { role: "user", text: "Draw it" } as const;
  const after = (name: string, input: JsonValue) => {
    const started = event(running, { kind: "tool_started", id: "a", name, input });
    return lastArtifact(event(started, { kind: "tool_finished", id: "a", is_error: false }).items);
  };

  it.each([
    "spec_build",
    "spec_change",
    "diagram_add_box",
    "diagram_set_text",
    "diagram_move",
    "diagram_delete",
  ])("counts %s as drawing", (name) =>
    expect(lastArtifact([asked, step(name)])).toEqual({ kind: "drawing" }),
  );

  it("does not count looking, failed steps or an earlier turn", () => {
    expect(lastArtifact([asked, step("diagram_summary"), step("diagram_add_box", "error")])).toBeNull();
    expect(lastArtifact([asked, step("diagram_add_box"), { role: "user", text: "Thanks" }])).toBeNull();
  });

  it("finds the files made for the person, not the assistant's own notes", () => {
    expect(after("mcp__specs__rfp_gap_write", {})).toEqual({ kind: "file", name: "RFP & GAP.xlsx" });
    expect(after("Write", { file_path: "/w/s1/outputs/Check.md" })).toEqual({
      kind: "file",
      name: "Check.md",
    });
    expect(after("Edit", { file_path: "/w/.context/memory.md" })).toBeNull();
    expect(after("Read", { file_path: "/w/s1/outputs/Check.md" })).toBeNull();
  });
});

describe("answerCheck", () => {
  const look = (depth: "balanced" | "deeper", reason: string): ChatItem => ({
    role: "tool",
    name: "mcp__specs__odoo_look_up",
    status: "ok",
    check: { depth, reason },
  });

  it("is the furthest check of the answer's own steps", () => {
    const items: ChatItem[] = [
      { role: "user", text: "a" },
      look("deeper", "Changes costs"),
      { role: "assistant", text: "A" },
      { role: "user", text: "b" },
      look("balanced", "A setting"),
      look("deeper", "Changes dates"),
      { role: "assistant", text: "B" },
      { role: "user", text: "c" },
      { role: "assistant", text: "C" },
    ];
    expect(answerCheck(items, 2)?.reason).toBe("Changes costs");
    expect(answerCheck(items, 6)?.reason).toBe("Changes dates");
    expect(answerCheck(items, 8)).toBeUndefined();
  });
});
