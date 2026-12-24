import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import Starters from "./Starters";

it("compares from the oldest to the newest version on this computer", async () => {
  const onBegin = vi.fn();
  render(<Starters versions={["20.0", "19.0", "16.0"]} onBegin={onBegin} />);
  await userEvent.click(screen.getByRole("button", { name: /Compare versions/ }));
  expect(onBegin).toHaveBeenCalledWith("/version-comparison What changed between 16.0 and 20.0 in ");
});

it("names no versions when there is nothing to compare", async () => {
  const onBegin = vi.fn();
  render(<Starters versions={["19.0"]} onBegin={onBegin} />);
  await userEvent.click(screen.getByRole("button", { name: /Compare versions/ }));
  expect(onBegin).toHaveBeenCalledWith("/version-comparison What changed in ");
});
