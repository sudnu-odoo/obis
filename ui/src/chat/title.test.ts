import { describe, expect, it } from "vitest";
import { titleFromMessage } from "./title";

describe("titleFromMessage", () => {
  it("uses the first line, with whitespace collapsed", () => {
    expect(titleFromMessage("  Add a   delivery window\non sale orders")).toBe("Add a delivery window");
  });

  it("cuts long text at a word with an ellipsis", () => {
    const title = titleFromMessage("word ".repeat(30))!;
    expect(title.length).toBeLessThanOrEqual(60);
    expect(title.endsWith("…")).toBe(true);
    expect(title).not.toContain(" …");
  });

  it("returns null for blank text", () => {
    expect(titleFromMessage(" \n ")).toBeNull();
  });
});

it("leaves out the skill a message starts with, and shows a version by its number", () => {
  expect(titleFromMessage("/process-map Draw how returns work")).toBe("Draw how returns work");
  expect(titleFromMessage("/version-comparison What changed in 20.0?")).toBe("What changed in 20.0?");
  expect(titleFromMessage("/version-saas-19.3 taxes")).toBe("19.3 taxes");
  expect(titleFromMessage("/odoo-howto For /version-sh-20.0: deposits")).toBe("For 20.0: deposits");
  expect(titleFromMessage("/version-19.0 taxes")).toBe("19.0 taxes");
});
