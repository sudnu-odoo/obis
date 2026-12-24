import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import RowMenu from "./RowMenu";

describe("RowMenu", () => {
  it("opens its actions from ⋯, runs one and closes", async () => {
    const pin = vi.fn();
    render(
      <RowMenu
        label="Invoice"
        items={[
          { text: "Pin", icon: "pin", run: pin },
          { text: "Delete", danger: true, run: vi.fn() },
        ]}
      />,
    );
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "More actions for Invoice" }));
    expect(screen.getByRole("menuitem", { name: "Delete" })).toHaveClass("menu-item-danger");
    await userEvent.click(screen.getByRole("menuitem", { name: "Pin" }));
    expect(pin).toHaveBeenCalled();
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("can be a button with words, for a choice people look for", async () => {
    const run = vi.fn();
    render(
      <RowMenu
        label="the drawing"
        button={{ text: "Download", icon: "download" }}
        items={[{ text: "Excalidraw file", run }]}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Download the drawing" }));
    await userEvent.click(screen.getByRole("menuitem", { name: "Excalidraw file" }));
    expect(run).toHaveBeenCalled();
  });
});
