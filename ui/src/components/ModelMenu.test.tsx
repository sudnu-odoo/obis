import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import ModelMenu from "./ModelMenu";

it("offers only the selected Codex model's supported efforts", async () => {
  const change = vi.fn();
  render(
    <ModelMenu
      models={[
        {
          id: "gpt-6.2-sol",
          label: "GPT-6.2 Sol",
          provider: "Codex",
          locked: false,
          supportedEfforts: ["low", "high"],
        },
      ]}
      selected="gpt-6.2-sol"
      onEffortChange={change}
    />,
  );
  await userEvent.click(screen.getByRole("button", { name: /Model:/ }));
  const efforts = within(screen.getByRole("group", { name: "Effort" }));
  expect(efforts.queryByText("Max")).not.toBeInTheDocument();
  await userEvent.click(efforts.getByText("Low"));
  expect(change).toHaveBeenCalledWith("low");
});

it("hides effort for a model that reports no reasoning settings", async () => {
  render(
    <ModelMenu
      models={[
        { id: "gpt-example", label: "Example", provider: "Codex", locked: false, supportedEfforts: [] },
      ]}
      selected="gpt-example"
      onEffortChange={vi.fn()}
    />,
  );
  await userEvent.click(screen.getByRole("button", { name: /Model:/ }));
  expect(screen.queryByRole("group", { name: "Effort" })).not.toBeInTheDocument();
});
