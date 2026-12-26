import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import type { ChatItem } from "../chat/chatState";
import { EMPTY_DRAFT, type Draft } from "../chat/drafts";
import ChatPanel, { type ChatPanelProps } from "./ChatPanel";

const MODELS = [
  { id: "sonnet", label: "Sonnet 5.5", provider: "Claude", locked: false },
  { id: "opus", label: "Opus 5.5", provider: "Claude", locked: false },
];

type PanelProps = Omit<ChatPanelProps, "draft" | "onDraftChange"> & { typed?: Draft };

/** The panel with its draft kept beside it, as the app does. */
function Panel({ typed = EMPTY_DRAFT, ...props }: PanelProps) {
  const [draft, setDraft] = useState(typed);
  return <ChatPanel {...props} draft={draft} onDraftChange={setDraft} />;
}

function setup(overrides: Partial<PanelProps> = {}) {
  const props: PanelProps = {
    items: [],
    running: false,
    onSend: vi.fn(),
    onStop: vi.fn(),
    models: MODELS,
    selectedModel: "sonnet",
    onModelChange: vi.fn(),
    ...overrides,
  };
  render(<Panel {...props} />);
  return props;
}

const input = () => screen.getByRole("textbox", { name: "Message" });

const QUOTE = {
  name: "quotation.pdf",
  storedFile: "attachments/quotation.md",
  layoutImage: "attachments/quotation-layout.png",
  pages: 2,
  removed: 5,
  scanned: false,
};

describe("ChatPanel", () => {
  it("attaches a report, shows it, and sends it with the next message", async () => {
    const onAttach = vi.fn(async () => QUOTE);
    const props = setup({ onAttach });
    await userEvent.click(screen.getByRole("button", { name: "Attach a file" }));
    expect(onAttach).toHaveBeenCalled();
    expect(await screen.findByText("quotation.pdf")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Attached" })).toHaveTextContent("2 pages · 5 items removed");
    await userEvent.type(input(), "Map this report{Enter}");
    expect(props.onSend).toHaveBeenCalledWith({ text: "Map this report", attachments: [QUOTE] });
    expect(screen.queryByText("quotation.pdf")).not.toBeInTheDocument();
  });

  it("can take an attachment back, and says when a PDF is a scan", async () => {
    const onAttach = vi.fn(async () => ({ ...QUOTE, scanned: true, removed: 0 }));
    const props = setup({ onAttach });
    await userEvent.click(screen.getByRole("button", { name: "Attach a file" }));
    expect(await screen.findByRole("group", { name: "Attached" })).toHaveTextContent("scan: layout only");
    await userEvent.click(screen.getByRole("button", { name: "Remove quotation.pdf" }));
    await userEvent.type(input(), "hi{Enter}");
    expect(props.onSend).toHaveBeenCalledWith({ text: "hi", attachments: [] });
  });

  it("shows why a file could not be attached", async () => {
    setup({ onAttach: vi.fn(async () => Promise.reject("Only PDF files can be attached for now.")) });
    await userEvent.click(screen.getByRole("button", { name: "Attach a file" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only PDF files");
  });

  it("sends the trimmed message on Enter and clears the box", async () => {
    const props = setup();
    await userEvent.type(input(), "  Add a field  {Enter}");
    expect(props.onSend).toHaveBeenCalledWith({ text: "Add a field", attachments: [] });
    expect(input()).toHaveValue("");
  });

  it("adds a new line on Shift+Enter instead of sending", async () => {
    const props = setup();
    await userEvent.type(input(), "line 1{Shift>}{Enter}{/Shift}line 2");
    expect(props.onSend).not.toHaveBeenCalled();
    expect(input()).toHaveValue("line 1\nline 2");
  });

  it("does not send blank messages", async () => {
    const props = setup();
    await userEvent.type(input(), "   {Enter}");
    await userEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(props.onSend).not.toHaveBeenCalled();
  });

  it("offers Stop instead of Send while the assistant answers", async () => {
    const props = setup({ running: true });
    expect(screen.queryByRole("button", { name: "Send" })).not.toBeInTheDocument();
    await userEvent.type(input(), "next{Enter}");
    expect(props.onSend).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(props.onStop).toHaveBeenCalled();
  });

  it("shows every kind of message", () => {
    setup({
      items: [
        { role: "user", text: "Add a delivery window" },
        { role: "tool", name: "Read", status: "ok" },
        { role: "tool", name: "Grep", status: "running" },
        { role: "assistant", text: "Here is the spec." },
        { role: "error", message: "Not logged in" },
      ],
    });
    expect(screen.getByText("Add a delivery window")).toBeInTheDocument();
    expect(screen.getByText("Here is the spec.")).toBeInTheDocument();
    // The steps fold into one line showing the latest.
    expect(screen.getByRole("button", { name: /2 steps/ })).toHaveTextContent("Searching the Odoo source");
    expect(screen.getByRole("button", { name: /2 steps/ })).toHaveAttribute("data-status", "running");
    expect(screen.getByRole("alert")).toHaveTextContent("Not logged in");
  });

  it("cannot be written in while the session opens", () => {
    setup({ loading: true });
    expect(input()).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent("Opening…");
  });

  it("says why a session could not be opened, and tries again", async () => {
    const props = setup({ loadError: "The file is damaged.", onReload: vi.fn() });
    expect(screen.getByRole("alert")).toHaveTextContent(
      "This session could not be opened. The file is damaged.",
    );
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(props.onReload).toHaveBeenCalled();
  });

  it("shows the ways to begin only until something is said, and puts the chosen one in the box", async () => {
    setup({
      welcome: (begin) => (
        <>
          <button onClick={() => begin("/process-map Draw ")}>Draw</button>
          <button onClick={() => begin("/dev-spec ")}>Spec</button>
        </>
      ),
    });
    await userEvent.click(screen.getByRole("button", { name: "Draw" }));
    expect(input()).toHaveValue("/process-map Draw ");
    await waitFor(() => expect(input()).toHaveFocus());
    await userEvent.type(input(), "returns");
    await userEvent.click(screen.getByRole("button", { name: "Spec" }));
    expect(input()).toHaveValue("/dev-spec returns");
  });

  it("shows no ways to begin once the conversation started", () => {
    setup({ items: [{ role: "user", text: "Hi" }], welcome: () => <p>Begin here</p> });
    expect(screen.queryByText("Begin here")).not.toBeInTheDocument();
  });

  it("offers to ask again after a failed answer", async () => {
    const props = setup({
      items: [
        { role: "user", text: "Hi" },
        { role: "error", message: "The assistant stopped." },
      ],
      onAskAgain: vi.fn(),
    });
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(props.onAskAgain).toHaveBeenCalled();
    expect(props.onSend).not.toHaveBeenCalled();
  });

  it("sends the text that came back after a message that never left", async () => {
    const props = setup({
      typed: { text: "Compare 18 and 19", attachments: [] },
      items: [{ role: "error", message: "Your message was not sent.", unsent: true }],
      onAskAgain: vi.fn(),
    });
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(props.onSend).toHaveBeenCalledWith({ text: "Compare 18 and 19", attachments: [] });
    expect(props.onAskAgain).not.toHaveBeenCalled();
  });

  it("offers to copy each finished answer, and to ask again only for the last", () => {
    const items = [
      { role: "user" as const, text: "One" },
      { role: "assistant" as const, text: "First" },
      { role: "user" as const, text: "Two" },
      { role: "assistant" as const, text: "Second" },
    ];
    setup({ items, onAskAgain: vi.fn() });
    expect(screen.getAllByRole("button", { name: "Copy" })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "Ask again" })).toHaveLength(1);
  });

  it("offers nothing on an answer still being written", () => {
    setup({ running: true, items: [{ role: "assistant", text: "Fir" }] });
    expect(screen.queryByRole("button", { name: "Copy" })).not.toBeInTheDocument();
  });
});

describe("ChatPanel formatting", () => {
  it("renders assistant markdown instead of raw symbols", () => {
    const { container } = render(
      <Panel
        items={[
          {
            role: "assistant",
            text: "**Bold** and `code`\n\n- first\n- second\n\n| A | B |\n|---|---|\n| 1 | 2 |",
          },
        ]}
        running={false}
        onSend={vi.fn()}
        onStop={vi.fn()}
      />,
    );
    expect(screen.getByText("Bold").tagName).toBe("STRONG");
    expect(screen.getByText("code").tagName).toBe("CODE");
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(container.textContent).not.toContain("**");
  });

  it("never renders raw HTML from the assistant", () => {
    const { container } = render(
      <Panel
        items={[{ role: "assistant", text: 'Hi <img src=x onerror="alert(1)"> <b>bold</b>' }]}
        running={false}
        onSend={vi.fn()}
        onStop={vi.fn()}
      />,
    );
    expect(container.querySelector("img, b")).toBeNull();
  });

  it("opens links outside the app", () => {
    render(
      <Panel
        items={[{ role: "assistant", text: "[docs](https://www.odoo.com/documentation)" }]}
        running={false}
        onSend={vi.fn()}
        onStop={vi.fn()}
      />,
    );
    expect(screen.getByRole("link", { name: "docs" })).toHaveAttribute("target", "_blank");
  });

  it("keeps the user's own text as typed", () => {
    render(
      <Panel
        items={[{ role: "user", text: "**not bold**" }]}
        running={false}
        onSend={vi.fn()}
        onStop={vi.fn()}
      />,
    );
    expect(screen.getByText("**not bold**")).toBeInTheDocument();
  });
});

describe("ChatPanel progress", () => {
  const props = { onSend: vi.fn(), onStop: vi.fn() };

  it("shows a thinking indicator until the answer starts", () => {
    const { rerender } = render(<Panel {...props} running items={[{ role: "user", text: "hi" }]} />);
    expect(screen.getByRole("status")).toHaveTextContent("Thinking");
    rerender(
      <Panel
        {...props}
        running
        items={[
          { role: "user", text: "hi" },
          { role: "assistant", text: "Hel" },
        ]}
      />,
    );
    expect(screen.getByRole("status")).toHaveTextContent("Writing the answer");
    rerender(<Panel {...props} running={false} items={[{ role: "user", text: "hi" }]} />);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("shows the stop button as busy while answering", () => {
    render(<Panel {...props} running items={[]} />);
    expect(screen.getByRole("button", { name: "Stop" })).toHaveAttribute("aria-busy", "true");
  });
});

describe("ChatPanel model picker and usage", () => {
  const modelButton = () => screen.getByRole("button", { name: /^Model/ });

  it("shows the chosen model on a chip and changes it from a menu", async () => {
    const props = setup();
    expect(modelButton()).toHaveTextContent("Sonnet");
    expect(modelButton()).not.toHaveTextContent("balanced");
    await userEvent.click(modelButton());
    const opus = screen.getByRole("menuitemradio", { name: "Opus 5.5" });
    expect(screen.getByRole("menuitemradio", { name: /Sonnet 5.5/ })).toHaveAttribute("aria-checked", "true");
    await userEvent.click(opus);
    expect(props.onModelChange).toHaveBeenCalledWith("opus");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("shows models that need a newer Claude Code, but cannot pick them", async () => {
    const props = setup({
      models: [
        { id: "claude-opus-5-6", label: "Opus 5.6", provider: "Claude", locked: false, needsUpdate: true },
        ...MODELS,
      ],
    });
    await userEvent.click(modelButton());
    expect(screen.getByText("Needs a newer Claude Code")).toBeInTheDocument();
    const newer = screen.getByRole("menuitemradio", { name: /Opus 5.6/ });
    expect(newer).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(newer);
    expect(props.onModelChange).not.toHaveBeenCalled();
  });

  it("offers commands and skills after /, and completes the skill's token", async () => {
    const props = setup({
      skills: [
        { id: "impact-check", name: "Impact check", description: "Before changing behaviour." },
        { id: "returns", name: "Returns", description: "Customer returns." },
      ],
    });
    await userEvent.type(input(), "/");
    const list = screen.getByRole("listbox", { name: "Commands and skills" });
    expect(within(list).getByRole("option", { name: "/compact" })).toBeInTheDocument();
    expect(within(list).getByText("Before changing behaviour.")).toBeInTheDocument();
    await userEvent.type(input(), "ret");
    expect(within(list).queryByRole("option", { name: "/impact-check" })).toBeNull();
    await userEvent.keyboard("{Enter}");
    expect(input()).toHaveValue("/returns ");
    // The chosen skill shows as a chip; an unknown "/word" does not.
    await userEvent.type(input(), "check /nope ");
    const marks = document.querySelectorAll(".composer-highlight mark");
    expect([...marks].map((m) => m.textContent)).toEqual(["/returns"]);
    await userEvent.clear(input());
    await userEvent.type(input(), "/returns check this{Enter}");
    expect(props.onSend).toHaveBeenCalledWith({ text: "/returns check this", attachments: [] });
  });

  it("closes the model menu with Escape", async () => {
    setup();
    await userEvent.click(modelButton());
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  const TWO_SERVICES = [
    { id: "sonnet", label: "Sonnet 5.5", provider: "Claude", locked: false },
    { id: "opus", label: "Opus 5.5", provider: "Claude", locked: false },
    {
      id: "gemini-3.8-flash-low",
      label: "Gemini 3.8 Flash (Low)",
      provider: "Antigravity",
      effort: "low" as const,
      locked: false,
    },
  ];

  it("first picks the AI service, then lists only that service's models", async () => {
    const props = setup({ models: TWO_SERVICES, effort: "low", onEffortChange: vi.fn() });
    await userEvent.click(modelButton());
    const services = screen.getByRole("group", { name: "AI service" });
    expect(
      within(services)
        .getAllByRole("menuitemradio")
        .map((s) => s.getAttribute("aria-label")),
    ).toEqual(["Claude", "Antigravity"]);
    expect(screen.getByRole("group", { name: "Claude models" })).toHaveTextContent(/Sonnet.*Opus/);
    expect(screen.queryByText(/Gemini/)).not.toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Effort" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("menuitemradio", { name: "Antigravity" }));
    expect(screen.getByRole("group", { name: "Antigravity models" })).toHaveTextContent("Gemini 3.8 Flash");
    expect(screen.queryByRole("menuitemradio", { name: /Sonnet/ })).not.toBeInTheDocument();
    // Effort belongs to the chosen Claude model, not to another service's list.
    expect(screen.queryByRole("group", { name: "Effort" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("menuitemradio", { name: /Gemini/ }));
    expect(props.onModelChange).toHaveBeenCalledWith("gemini-3.8-flash-low");
  });

  it("a model with its level in its name has no effort, and the chip shows that level", async () => {
    setup({
      models: TWO_SERVICES,
      selectedModel: "gemini-3.8-flash-low",
      effort: "high",
      onEffortChange: vi.fn(),
    });
    expect(modelButton()).toHaveTextContent(/^Gemini 3.8 FlashLow$/);
    await userEvent.click(modelButton());
    expect(screen.getByRole("group", { name: "Antigravity models" })).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Effort" })).not.toBeInTheDocument();
  });

  it("picks an effort level in one row of the same menu", async () => {
    const props = setup({ effort: "", onEffortChange: vi.fn() });
    await userEvent.click(modelButton());
    const effort = screen.getByRole("group", { name: "Effort" });
    expect(effort).toHaveTextContent(/Default.*Low.*Med.*High.*XHigh.*Max/);
    await userEvent.click(screen.getByRole("menuitemradio", { name: "High" }));
    expect(props.onEffortChange).toHaveBeenCalledWith("high");
  });

  it("shows the chosen effort on the chip", () => {
    setup({ effort: "high", onEffortChange: vi.fn() });
    expect(modelButton()).toHaveTextContent(/Sonnet.*High/);
  });

  it("locks a service that is not logged in and offers to log in", async () => {
    const props = setup({
      models: [
        { id: "sonnet", label: "Sonnet", provider: "Claude", locked: false },
        { id: "gem", label: "Gemini Pro", provider: "Antigravity", locked: true },
      ],
      onLogin: vi.fn(),
    });
    await userEvent.click(modelButton());
    await userEvent.click(screen.getByRole("menuitemradio", { name: "Antigravity" }));
    expect(screen.getByRole("menuitemradio", { name: "Gemini Pro" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
    await userEvent.click(screen.getByRole("button", { name: "Log in to Antigravity" }));
    expect(props.onLogin).toHaveBeenCalledWith("antigravity");
  });

  it("disables the model chip while the assistant is answering", () => {
    setup({ running: true });
    expect(modelButton()).toBeDisabled();
  });

  it("shows Thinking… only when no running step already shows the work", () => {
    const { rerender } = render(
      <Panel items={[{ role: "user", text: "Hi" }]} running onSend={vi.fn()} onStop={vi.fn()} />,
    );
    expect(screen.getByRole("status")).toHaveTextContent("Thinking");
    rerender(
      <Panel
        items={[
          { role: "user", text: "Hi" },
          { role: "tool", name: "Read", status: "running" },
        ]}
        running
        onSend={vi.fn()}
        onStop={vi.fn()}
      />,
    );
    expect(screen.queryByText("Thinking…")).not.toBeInTheDocument();
  });

  it("says when the drawing is ready, with a way to open it", async () => {
    const onOpenSpec = vi.fn();
    setup({
      onOpenSpec,
      items: [
        { role: "user", text: "Spec it" },
        { role: "tool", name: "Read", status: "ok" },
        { role: "tool", name: "mcp__specs__spec_build", status: "ok" },
        { role: "assistant", text: "Done." },
      ],
    });
    await userEvent.click(screen.getByRole("button", { name: "Open drawing" }));
    expect(onOpenSpec).toHaveBeenCalled();
  });

  it("offers a drawing made step by step once, when the turn is over", () => {
    const items: ChatItem[] = [
      { role: "user", text: "Draw it" },
      { role: "tool", name: "mcp__specs__diagram_add_box", status: "ok" },
      { role: "assistant", text: "Now the arrows." },
      { role: "tool", name: "mcp__specs__diagram_add_arrow", status: "ok" },
      { role: "assistant", text: "Done." },
    ];
    const props = { items, onOpenSpec: vi.fn(), onSend: vi.fn(), onStop: vi.fn() };
    const { rerender } = render(<Panel {...props} running />);
    expect(screen.queryByRole("button", { name: "Open drawing" })).not.toBeInTheDocument();
    rerender(<Panel {...props} running={false} />);
    expect(screen.getAllByRole("button", { name: "Open drawing" })).toHaveLength(1);
  });

  it("scrolls to the end again when the answer's buttons appear", () => {
    const items: ChatItem[] = [
      { role: "user", text: "Hi" },
      { role: "assistant", text: "Hello." },
    ];
    const props = { items, onSend: vi.fn(), onStop: vi.fn() };
    const { container, rerender } = render(<Panel {...props} running />);
    const list = container.querySelector(".chat-messages")!;
    Object.defineProperty(list, "scrollHeight", { value: 900 });
    rerender(<Panel {...props} running={false} />);
    expect(list.scrollTop).toBe(900);
  });

  it("keeps following the answer unless the person scrolls up", () => {
    const answer = (text: string): ChatItem[] => [{ role: "assistant", text }];
    const props = { running: true, onSend: vi.fn(), onStop: vi.fn() };
    const { container, rerender } = render(<Panel {...props} items={answer("a")} />);
    const list = container.querySelector(".chat-messages")!;
    const grow = (height: number) =>
      Object.defineProperty(list, "scrollHeight", { value: height, configurable: true });
    grow(900);
    rerender(<Panel {...props} items={answer("ab")} />);
    grow(2000); // more words came before the browser reported our own scrolling
    fireEvent.scroll(list);
    rerender(<Panel {...props} items={answer("abc")} />);
    expect(list.scrollTop).toBe(2000);

    fireEvent.scroll(list);
    list.scrollTop = 500;
    fireEvent.scroll(list);
    rerender(<Panel {...props} items={answer("abcd")} />);
    expect(list.scrollTop).toBe(500);
  });

  it("shows no drawing card while it is being drawn or when drawing failed", () => {
    setup({
      onOpenSpec: vi.fn(),
      items: [
        { role: "tool", name: "mcp__specs__spec_build", status: "error" },
        { role: "tool", name: "mcp__specs__spec_build", status: "running" },
      ],
    });
    expect(screen.queryByRole("button", { name: "Open drawing" })).not.toBeInTheDocument();
  });
});

describe("ChatPanel bottom bar", () => {
  it("completes a /version token from the versions on this computer", async () => {
    const props = setup({ versions: ["19.0", "saas-19.3"] });
    await userEvent.type(input(), "Compare /version-saas-19");
    const options = screen.getAllByRole("option").map((o) => o.textContent);
    expect(options).toEqual([
      expect.stringContaining("/version-saas-19.0"),
      expect.stringContaining("/version-saas-19.3"),
    ]);
    await userEvent.keyboard("{ArrowDown}{Enter}");
    expect(input()).toHaveValue("Compare /version-saas-19.3 ");
    await userEvent.keyboard("{Enter}");
    expect(props.onSend).toHaveBeenCalledWith({ text: "Compare /version-saas-19.3", attachments: [] });
  });

  it("can still compact a session that was opened again, before its next answer", () => {
    setup({ onCompact: vi.fn(), items: [{ role: "user", text: "Hi" }] });
    expect(screen.getByRole("button", { name: "Shorten the conversation" })).toBeEnabled();
  });

  it("says where the conversation was shortened", () => {
    setup({ items: [{ role: "user", text: "/compact" }, { role: "summarized" }] });
    expect(screen.getByText(/Conversation shortened/)).toBeInTheDocument();
  });

  it("marks skills, commands and versions in a sent message, not paths or unknown words", () => {
    const { container } = render(
      <Panel
        items={[{ role: "user", text: "/how-to compare /version-saas-18.4. See /home/me and and/or /nope" }]}
        skills={[{ id: "how-to", name: "How to", description: "" }]}
        running={false}
        onSend={vi.fn()}
        onStop={vi.fn()}
      />,
    );
    const marked = [...container.querySelectorAll(".msg-user mark")].map((m) => m.textContent);
    expect(marked).toEqual(["/how-to", "/version-saas-18.4"]);
  });

  it("compacts the conversation from the context circle", async () => {
    const props = setup({ onCompact: vi.fn(), context: { tokens: 150_000, window: 1_000_000 } });
    await userEvent.click(screen.getByRole("button", { name: /Conversation 15% full/ }));
    expect(props.onCompact).toHaveBeenCalled();
  });

  it("says how far an answer was checked, and offers to check it deeper", async () => {
    const check = { depth: "balanced", reason: "How to set something up" } as const;
    const items: ChatItem[] = [
      { role: "user", text: "How do I ask for a deposit?" },
      { role: "tool", name: "mcp__specs__odoo_look_up", status: "ok", check },
      { role: "assistant", text: "Turn on Online Payment." },
    ];
    const onCheckDeeper = vi.fn();
    setup({ items, onCheckDeeper });
    expect(screen.getByText("How to set something up")).toHaveTextContent("Balanced");
    await userEvent.click(screen.getByRole("button", { name: "Check deeper" }));
    expect(onCheckDeeper).toHaveBeenCalled();
  });

  it("does not offer it for an answer already checked deeper", () => {
    const check = { depth: "deeper", reason: "Changes stock value" } as const;
    const items: ChatItem[] = [
      { role: "user", text: "Backdate?" },
      { role: "tool", name: "mcp__specs__odoo_look_up", status: "ok", check },
      { role: "assistant", text: "Yes." },
    ];
    setup({ items, onCheckDeeper: vi.fn() });
    expect(screen.getByText("Changes stock value")).toHaveTextContent("Deeper");
    expect(screen.queryByRole("button", { name: "Check deeper" })).not.toBeInTheDocument();
  });
});
