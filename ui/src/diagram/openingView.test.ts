import { describe, expect, it } from "vitest";
import { openingView, type OpeningView } from "./openingView";

const canvas = { width: 696, height: 852 };
const onScreen = (view: OpeningView, x: number, y: number) => [
  (x + view.scrollX) * view.zoom,
  (y + view.scrollY) * view.zoom,
];

describe("openingView", () => {
  it("shows a small drawing whole, at its real size, in the middle", () => {
    const view = openingView([100, 100, 300, 200], canvas);
    expect(view.zoom).toBe(1);
    const [x, y] = onScreen(view, 200, 150);
    expect(x).toBeCloseTo(324);
    expect(y).toBeCloseTo(430);
  });

  it("shows a wide drawing whole, clear of the tools", () => {
    const view = openingView([0, 0, 3000, 900], canvas);
    expect(onScreen(view, 0, 0)[0]).toBeCloseTo(24);
    expect(onScreen(view, 3000, 0)[0]).toBeCloseTo(624);
  });

  it("opens a long drawing at its start, as wide as the canvas", () => {
    const view = openingView([-50, -20, 1950, 20000], canvas);
    expect(view.zoom).toBeCloseTo(0.3);
    const [x, y] = onScreen(view, -50, -20);
    expect(x).toBeCloseTo(24);
    expect(y).toBeCloseTo(80);
  });
});
