import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import ModeMenu from "./ModeMenu";

it("shows how far Obis checks, and changes it", async () => {
  const onChange = vi.fn();
  render(<ModeMenu mode="auto" onChange={onChange} />);
  await userEvent.click(screen.getByRole("button", { name: "Checking: Auto" }));
  expect(screen.getAllByRole("menuitemradio").map((o) => o.getAttribute("aria-label"))).toEqual([
    "Auto",
    "Balanced",
    "Deeper",
  ]);
  await userEvent.click(screen.getByRole("menuitemradio", { name: "Deeper" }));
  expect(onChange).toHaveBeenCalledWith("deeper");
  expect(screen.queryByRole("menu")).not.toBeInTheDocument();
});
