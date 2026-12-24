import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { ChatItem } from "../chat/chatState";
import ToolSteps, { LiveSteps } from "./ToolSteps";

type Tool = Extract<ChatItem, { role: "tool" }>;
const tool = (name: string, status: Tool["status"] = "ok"): Tool => ({ role: "tool", name, status });

describe("ToolSteps", () => {
  it("shows one line: the latest step and how many there were", () => {
    render(
      <ToolSteps
        steps={[
          tool("mcp__specs__odoo_screenshots"),
          tool("mcp__specs__diagram_add_text"),
          tool("mcp__specs__diagram_add_image"),
        ]}
      />,
    );
    const line = screen.getByRole("button", { name: /steps/ });
    expect(line).toHaveTextContent("Placing a screenshot");
    expect(line).toHaveTextContent("3 steps");
    expect(screen.queryByText("Adding text")).not.toBeInTheDocument();
  });

  it("shows the step that is running, with a spinner", () => {
    render(<ToolSteps steps={[tool("Read"), tool("Grep", "running")]} />);
    const current = screen.getByText("Searching the Odoo source");
    expect(current.closest("[data-status]")).toHaveAttribute("data-status", "running");
  });

  it("opens the full list on click", async () => {
    render(
      <ToolSteps
        steps={[tool("Read"), tool("mcp__specs__diagram_add_text"), tool("mcp__specs__diagram_summary")]}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: /steps/ }));
    const list = screen.getByRole("list", { name: "Steps" });
    expect(list).toHaveTextContent(/Reading the Odoo source.*Adding text.*Checking the layout/);
  });

  it("counts failed steps on the one line, and lists them in red when opened", async () => {
    render(
      <ToolSteps
        steps={[
          tool("mcp__specs__diagram_move", "error"),
          tool("mcp__specs__diagram_move", "error"),
          tool("mcp__specs__diagram_add_text"),
        ]}
      />,
    );
    const line = screen.getByRole("button", { name: /3 steps, 2 failed/ });
    expect(line).toHaveTextContent("Adding text");
    expect(line).toHaveTextContent("2 failed");
    expect(screen.queryByText("Moving something")).not.toBeInTheDocument();
    await userEvent.click(line);
    const failed = within(screen.getByRole("list", { name: "Steps" })).getAllByText("Moving something");
    expect(failed[0].closest("[data-status]")).toHaveAttribute("data-status", "error");
  });

  it("says that the Odoo source was checked, once the lookups are done", () => {
    render(<ToolSteps steps={[tool("Read"), tool("mcp__specs__odoo_model"), tool("Glob")]} />);
    expect(screen.getByRole("button", { name: "Checked the Odoo source, 3 steps" })).toBeInTheDocument();
  });

  it("keeps the latest finished steps in view while working, the earlier ones on a click", async () => {
    const read = (file: string): Tool => ({ ...tool("Read"), detail: file });
    render(
      <LiveSteps steps={[read("a.py"), read("b.py"), read("c.py"), read("d.py"), tool("Grep", "running")]} />,
    );
    expect(screen.queryByText("a.py")).not.toBeInTheDocument();
    expect(screen.getByText("d.py")).toBeInTheDocument();
    expect(screen.queryByText("Searching the Odoo source")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "1 earlier step" }));
    expect(screen.getByText("a.py")).toBeInTheDocument();
  });
});
