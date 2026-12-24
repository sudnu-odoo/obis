import { act, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import UndoToast from "./UndoToast";

afterEach(() => vi.useRealTimers());

it("says what was deleted, and goes away by itself", () => {
  vi.useFakeTimers();
  const onClose = vi.fn();
  render(<UndoToast title="Delivery" onUndo={vi.fn()} onClose={onClose} />);
  expect(screen.getByRole("status")).toHaveTextContent("Deleted “Delivery”");
  act(() => void vi.advanceTimersByTime(9_000));
  expect(onClose).not.toHaveBeenCalled();
  act(() => void vi.advanceTimersByTime(1_500));
  expect(onClose).toHaveBeenCalled();
});
