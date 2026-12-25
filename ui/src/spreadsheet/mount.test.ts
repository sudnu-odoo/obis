import { readFileSync } from "node:fs";
import { afterAll, beforeAll, expect, it, vi } from "vitest";
import { openWorkbook } from "./engine";
import { mountWorkbook } from "./mount";

const TEMPLATE = "../src/obis/spreadsheet/rfp_gap_template.xlsx";

/** A drawing surface that accepts everything: jsdom has none. */
function blankContext(canvas: HTMLCanvasElement): unknown {
  const measured = { width: 10, fontBoundingBoxAscent: 8, fontBoundingBoxDescent: 2 };
  // Chart.js takes anything with a length for a list of canvases.
  const known = { canvas, length: 0, measureText: () => measured };
  return new Proxy(known as Record<string | symbol, unknown>, {
    get: (target, name) => (name in target ? target[name] : () => blankContext(canvas)),
  });
}

beforeAll(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(function (this: HTMLCanvasElement) {
    return blankContext(this) as never;
  });
});
afterAll(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("shows every sheet of the template, also those with charts", async () => {
  const workbook = await openWorkbook(new Uint8Array(readFileSync(TEMPLATE)).buffer);
  const { model } = workbook;
  const element = document.body.appendChild(document.createElement("div"));
  const onStopped = vi.fn();
  const unmount = await mountWorkbook(workbook, element, vi.fn(), onStopped);
  const withCharts: string[] = [];

  for (const sheetIdTo of model.getters.getSheetIds()) {
    model.dispatch("ACTIVATE_SHEET", { sheetIdFrom: model.getters.getActiveSheetId(), sheetIdTo });
    // Tall enough for the charts at the end of a sheet.
    model.dispatch("RESIZE_SHEETVIEW", {
      width: 4000,
      height: 8000,
      gridOffsetX: 0,
      gridOffsetY: 0,
    } as never);
    await vi.waitFor(() =>
      expect(element.querySelectorAll(".o-figure canvas")).toHaveLength(
        model.getters.getFigures(sheetIdTo).length,
      ),
    );
    if (element.querySelector(".o-figure")) withCharts.push(model.getters.getActiveSheetName());
  }

  expect(withCharts).toEqual(["RFP Budget", "GAP Budget"]);
  expect(onStopped).not.toHaveBeenCalled();
  unmount();
  expect(element.children).toHaveLength(0);
}, 60_000);
