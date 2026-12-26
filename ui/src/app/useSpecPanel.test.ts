import { act, fireEvent, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { useSpecPanel } from "./useSpecPanel";

const press = (init: KeyboardEventInit) => act(() => void fireEvent.keyDown(window, init));

describe("useSpecPanel", () => {
  it("is hidden at first and toggles with Ctrl+B", () => {
    const { result } = renderHook(() => useSpecPanel("s1"));
    expect(result.current.open).toBe(false);
    press({ key: "b", ctrlKey: true });
    expect(result.current.open).toBe(true);
    act(() => result.current.toggle());
    expect(result.current.open).toBe(false);
  });

  it("opens for one session only, and is as it was left on coming back", () => {
    const { result, rerender } = renderHook(({ id }) => useSpecPanel(id), { initialProps: { id: "s1" } });
    const drawing = { kind: "drawing", sessionId: "s1", title: "Delivery" } as const;
    act(() => result.current.show(drawing));
    rerender({ id: "s2" });
    expect(result.current.open).toBe(false);
    rerender({ id: "s1" });
    expect(result.current).toMatchObject({ open: true, item: drawing });
  });

  it("leaves plain b, and the start screen, alone", () => {
    const { result, rerender } = renderHook(({ id }) => useSpecPanel(id), {
      initialProps: { id: "s1" as string | null },
    });
    press({ key: "b" });
    press({ key: "k", ctrlKey: true });
    expect(result.current.open).toBe(false);
    rerender({ id: null });
    press({ key: "b", ctrlKey: true });
    expect(result.current.open).toBe(false);
  });
});
