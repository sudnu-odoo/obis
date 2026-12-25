import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { mountWorkbook } from "./mount";
import SpreadsheetView from "./SpreadsheetView";

vi.mock("./engine", () => ({
  openWorkbook: async () => ({
    model: { on: () => {}, off: () => {}, getters: { getActiveSheetId: () => "start" } },
    takeEdits: () => [],
    takeResults: () => [],
  }),
}));
vi.mock("./mount", () => ({ mountWorkbook: vi.fn(async () => () => {}) }));

it("says when the engine broke down, and opens the spreadsheet again", async () => {
  const source = {
    open: async () => ({ contents: "", version: "1" }),
    version: async () => "1",
    edit: async () => "2",
  };
  const file = { project: "Bakker", sessionId: "s1", name: "RFP & GAP.xlsx", output: true };
  render(<SpreadsheetView file={file} source={source} onUnreadable={vi.fn()} />);
  const copy = screen.getByRole("button", { name: "Copy sheet" });
  await vi.waitFor(() => expect(copy).toBeEnabled());

  const [, , , onStopped] = vi.mocked(mountWorkbook).mock.calls[0];
  act(() => onStopped());
  expect(screen.getByRole("alert")).toHaveTextContent("could not be shown");
  expect(copy).toBeDisabled();

  await userEvent.click(screen.getByRole("button", { name: "Open it again" }));
  await vi.waitFor(() => expect(copy).toBeEnabled());
  expect(screen.queryByRole("alert")).toBeNull();
});
