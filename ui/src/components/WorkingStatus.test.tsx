import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ChatItem } from "../chat/chatState";
import WorkingStatus from "./WorkingStatus";

const asked: ChatItem = { role: "user", text: "Which button confirms it?" };

describe("WorkingStatus", () => {
  beforeEach(() => void vi.useFakeTimers({ now: 10_000 }));
  afterEach(() => void vi.useRealTimers());

  it("says what is read right now, and counts the time", () => {
    const reading: ChatItem = {
      role: "tool",
      name: "Read",
      status: "running",
      label: "Reading the Odoo source",
      detail: "Sales · Odoo 20.0",
    };
    render(<WorkingStatus items={[asked, reading]} startedAt={5_000} />);
    expect(screen.getByRole("status")).toHaveTextContent("Reading the Odoo source…");
    expect(screen.getByText("Sales · Odoo 20.0")).toBeInTheDocument();
    expect(screen.getByRole("timer")).toHaveTextContent("5s");
    act(() => void vi.advanceTimersByTime(60_000));
    expect(screen.getByRole("timer")).toHaveTextContent("1m 05s");
  });

  it("tells thinking, writing and shortening apart", () => {
    const { rerender } = render(<WorkingStatus items={[asked]} />);
    expect(screen.getByRole("status")).toHaveTextContent("Thinking…");
    rerender(<WorkingStatus items={[asked, { role: "assistant", text: "Use" }]} />);
    expect(screen.getByRole("status")).toHaveTextContent("Writing the answer…");
    rerender(<WorkingStatus items={[asked, { role: "user", text: "/compact" }]} />);
    expect(screen.getByRole("status")).toHaveTextContent("Shortening the conversation…");
    expect(screen.queryByRole("timer")).not.toBeInTheDocument();
  });
});
