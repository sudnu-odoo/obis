import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import Pager from "../components/Pager";
import { useFittedPages } from "./useFittedPages";

const ROW = 40;
let height = 0;
let resized = () => {};

function List({ count }: { count: number }) {
  const pages = useFittedPages(Array.from({ length: count }, (_, i) => i + 1));
  return (
    <>
      <Pager label="Pages" pages={pages} />
      <div ref={pages.area}>
        <table>
          <thead>
            <tr />
          </thead>
          <tbody>
            {pages.shown.map((n) => (
              <tr key={n}>
                <td>{n}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

const range = () => screen.getByRole("navigation", { name: "Pages" }).textContent;
const resizeTo = (to: number) => {
  height = to;
  act(() => resized());
};

describe("useFittedPages", () => {
  beforeEach(() => {
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockImplementation(() => height);
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ height: ROW } as DOMRect);
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(callback: () => void) {
          resized = callback;
        }
        observe() {}
        disconnect() {}
      },
    );
  });
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("shows as many rows as fit under the header", () => {
    height = 5 * ROW + 10;
    render(<List count={11} />);
    expect(range()).toBe("1–4 / 11");
  });

  it("keeps the reader's place when the window changes size", async () => {
    height = 5 * ROW;
    render(<List count={30} />);
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(range()).toBe("9–12 / 30");
    resizeTo(11 * ROW);
    expect(range()).toBe("1–10 / 30");
    resizeTo(4 * ROW);
    expect(range()).toBe("7–9 / 30");
  });

  it("goes back to the last page when the list gets shorter", async () => {
    height = 5 * ROW;
    const { rerender } = render(<List count={9} />);
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    await userEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(range()).toBe("9–9 / 9");
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
    rerender(<List count={6} />);
    expect(range()).toBe("5–6 / 6");
  });

  it("always shows at least one row", () => {
    height = 10;
    render(<List count={3} />);
    expect(range()).toBe("1–1 / 3");
  });
});
