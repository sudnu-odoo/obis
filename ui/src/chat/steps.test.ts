import { describe, expect, it } from "vitest";
import { checkOf, describeStep, toolLabel } from "./steps";

const SOURCE = "/home/someone/.local/share/obis/runtime/downloads/20.0";

describe("describeStep", () => {
  it("says of which app and version the source is read, not which file", () => {
    expect(describeStep("Read", { file_path: `${SOURCE}/odoo/addons/sale/models/sale_order.py` })).toEqual({
      label: "Reading the Odoo source",
      detail: "Sales · Odoo 20.0",
    });
    expect(describeStep("Read", { file_path: `${SOURCE}/enterprise/helpdesk/models/ticket.py` }).detail).toBe(
      "Helpdesk · Odoo 20.0",
    );
  });

  it("does not pass its own instructions or a project's file off as Odoo source", () => {
    expect(describeStep("Read", { file_path: "/ws/s1/guides/dev-spec.md" })).toEqual({
      label: "Reading its instructions",
      detail: "dev spec",
    });
    expect(describeStep("Read", { file_path: "/ws/s1/attachments/quote.pdf" }).label).toBe("Reading a file");
  });

  it("never shows the code searched for", () => {
    expect(
      describeStep("Grep", { pattern: "def (action_confirm|_validate_order)\\b", path: `${SOURCE}/odoo` })
        .detail,
    ).toBe("Odoo 20.0");
  });

  it("says how far a look-up checks, and why", () => {
    const input = { depth: "deeper", reason: "Changes stock value" };
    expect(describeStep("mcp__specs__odoo_look_up", input)).toEqual({
      label: "Looking it up in Odoo",
      detail: "Deeper: Changes stock value",
    });
    expect(checkOf("mcp__specs__odoo_look_up", input)).toEqual(input);
    expect(checkOf("Read", input)).toBeUndefined();
    expect(checkOf("mcp__specs__odoo_look_up", { depth: "other" })).toBeUndefined();
  });

  it("names the apps of models and modules, and the versions", () => {
    expect(describeStep("mcp__specs__odoo_model", { model: "sale.order", version: "20.0" }).detail).toBe(
      "Sales · Odoo 20.0",
    );
    expect(
      describeStep("mcp__specs__odoo_compare", {
        from_version: "16.0",
        to_version: "20.0",
        modules: ["sale"],
      }).detail,
    ).toBe("16.0 → 20.0 · Sales");
  });

  it("shortens long details and copes with steps it does not know", () => {
    expect(describeStep("mcp__specs__spec_build", { title: "x".repeat(200) }).detail).toHaveLength(60);
    expect(describeStep("mcp__other__do_thing", null)).toEqual({ label: "Do thing" });
  });
});

it("names the assistant's steps in plain words", () => {
  expect(toolLabel("mcp__specs__diagram_add_text")).toBe("Adding text");
  expect(toolLabel("mcp__specs__odoo_screenshots")).toBe("Taking screenshots of Odoo");
  expect(toolLabel("Read")).toBe("Reading the Odoo source");
});
