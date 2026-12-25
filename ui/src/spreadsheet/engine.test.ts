import { readFileSync } from "node:fs";
import { beforeAll, describe, expect, it, vi } from "vitest";
import { openWorkbook, type OpenWorkbook } from "./engine";
import { copySheet } from "./sheetHtml";

const TEMPLATE = "../src/obis/spreadsheet/rfp_gap_template.xlsx";

/** The team's template, opened once: calculating all of it takes a moment. */
describe("the RFP & GAP template", () => {
  const onRefused = vi.fn();
  let workbook: OpenWorkbook;
  let sheetId: string;
  const type = (xc: string, content: string) => {
    const [, letter, number] = /([A-Z])(\d+)/.exec(xc)!;
    const position = { sheetId, col: letter.charCodeAt(0) - 65, row: Number(number) - 1 };
    return workbook.model.dispatch("UPDATE_CELL", { ...position, content });
  };

  beforeAll(async () => {
    const file = readFileSync(TEMPLATE);
    workbook = await openWorkbook(new Uint8Array(file).buffer, onRefused);
    sheetId = workbook.model.getters.getSheetIdByName("RFP")!;
    workbook.takeResults();
  }, 30_000);

  it("calculates what is typed, and tells both apart", () => {
    type("B5", "Sales");
    type("C5", "Approve <discounts>");
    type("H5", "1");
    type("I5", "3");
    expect(workbook.takeEdits()).toEqual([
      { sheet: "RFP", cell: "B5", value: "Sales" },
      { sheet: "RFP", cell: "C5", value: "Approve <discounts>" },
      { sheet: "RFP", cell: "H5", value: 1 },
      { sheet: "RFP", cell: "I5", value: 3 },
    ]);
    expect(workbook.takeEdits()).toEqual([]);
    const results = workbook.takeResults();
    expect(results).toContainEqual({ sheet: "RFP", cell: "A5", value: "SAL-01" });
    expect(results).toContainEqual({ sheet: "RFP", cell: "J5", value: 2 });
  });

  it("refuses to type over a formula or to add one, and says why", () => {
    type("A5", "mine");
    expect(onRefused).toHaveBeenLastCalledWith(expect.stringContaining("is calculated"));
    type("C6", "=1+1");
    expect(onRefused).toHaveBeenLastCalledWith(expect.stringContaining("Type a value here"));
    expect(workbook.takeEdits()).toEqual([]);
  });

  it("copies the sheet with its colours, as cells another program reads", () => {
    workbook.model.dispatch("ACTIVATE_SHEET", {
      sheetIdFrom: workbook.model.getters.getActiveSheetId(),
      sheetIdTo: sheetId,
    });
    const { html, text } = copySheet(workbook.model);
    const page = new DOMParser().parseFromString(html, "text/html");
    const header = page.querySelectorAll("tr")[3].querySelector("td")!;
    expect(header.style.backgroundColor).not.toBe("");
    expect(html).toContain("Approve &lt;discounts&gt;");
    expect(text.split("\n").some((line) => line.startsWith("SAL-01\tSales\t"))).toBe(true);
  });
});
