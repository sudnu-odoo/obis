import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import {
  getCanvasTheme,
  setCanvasTheme,
  useAppTheme,
  useCanvasTheme,
  useResolvedCanvasTheme,
} from "./canvasTheme";

beforeEach(() => localStorage.clear());

describe("canvas theme", () => {
  it("follows the system until chosen otherwise", () => {
    expect(getCanvasTheme()).toBe("system");
    localStorage.setItem("canvasTheme", "nonsense");
    expect(getCanvasTheme()).toBe("system");
  });

  it("remembers the choice and updates open canvases at once", () => {
    const { result } = renderHook(() => useCanvasTheme());
    act(() => setCanvasTheme("dark"));
    expect(result.current).toBe("dark");
    expect(getCanvasTheme()).toBe("dark");
  });

  it("resolves System to the system's theme", () => {
    setCanvasTheme("system");
    const { result } = renderHook(() => useResolvedCanvasTheme());
    // jsdom has no matchMedia: it counts as a light system.
    expect(result.current).toBe("light");
  });

  it("shows drawings on a light canvas in Plum and Sand", () => {
    const { result } = renderHook(() => {
      useAppTheme();
      return useResolvedCanvasTheme();
    });
    for (const theme of ["plum", "sand"] as const) {
      act(() => setCanvasTheme(theme));
      expect(document.documentElement.dataset.theme).toBe(theme);
      expect(result.current).toBe("light");
    }
  });

  it("shows drawings on a dark canvas in both dark themes", () => {
    const { result } = renderHook(() => useResolvedCanvasTheme());
    for (const theme of ["dark", "plum-dark"] as const) {
      act(() => setCanvasTheme(theme));
      expect(result.current).toBe("dark");
    }
  });

  it("applies to the whole app, not only the diagram", () => {
    renderHook(() => useAppTheme());
    expect(document.documentElement.dataset.theme).toBe("light");
    act(() => setCanvasTheme("dark"));
    expect(document.documentElement.dataset.theme).toBe("dark");
    act(() => setCanvasTheme("system"));
    expect(document.documentElement.dataset.theme).toBe("light");
  });
});
