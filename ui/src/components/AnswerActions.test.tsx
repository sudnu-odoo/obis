import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { copyAnswer } from "../lib/copyAnswer";
import AnswerActions from "./AnswerActions";

vi.mock("../lib/copyAnswer", () => ({ copyAnswer: vi.fn(async () => {}) }));
beforeEach(() => vi.clearAllMocks());

const show = (props: Partial<Parameters<typeof AnswerActions>[0]> = {}) =>
  render(<AnswerActions text="**Yes**" html={() => "<b>Yes</b>"} {...props} />);

it("copies the answer with its formatting, and says so", async () => {
  show();
  await userEvent.click(screen.getByRole("button", { name: "Copy" }));
  expect(copyAnswer).toHaveBeenCalledWith("<b>Yes</b>", "**Yes**");
  expect(screen.getByRole("status")).toHaveTextContent("Copied");
});

it("says what to do when copying is not possible", async () => {
  vi.mocked(copyAnswer).mockRejectedValueOnce(new Error("denied"));
  show();
  await userEvent.click(screen.getByRole("button", { name: "Copy" }));
  expect(screen.getByRole("status")).toHaveTextContent("Select the text and press Ctrl+C");
});

it("saves the answer, and says why when it cannot", async () => {
  const onSave = vi.fn().mockRejectedValue("The disk is full.");
  show({ onSave });
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(onSave).toHaveBeenCalledWith("<b>Yes</b>");
  expect(screen.getByRole("status")).toHaveTextContent("Could not save. The disk is full.");
});
