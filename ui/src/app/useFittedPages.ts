import { useCallback, useLayoutEffect, useState } from "react";

/** Until the list is measured, and where nothing can be measured (tests). */
const UNMEASURED = 20;

/** One page of a list, and the way to the others. */
export interface Pages<T> {
  shown: T[];
  /** Position of the first shown item in the whole list. */
  start: number;
  total: number;
  previous: (() => void) | null;
  next: (() => void) | null;
  toFirst: () => void;
  /** The area the list's table may fill; as many rows as it has room for make a page. */
  area: (element: HTMLElement | null) => void;
}

function rowsThatFit(area: HTMLElement): number | null {
  const rows = [...area.querySelectorAll<HTMLElement>("tbody tr")];
  const tallest = Math.max(0, ...rows.map((row) => row.getBoundingClientRect().height));
  if (!tallest || !area.clientHeight) return null;
  const head = area.querySelector("thead")?.getBoundingClientRect().height ?? 0;
  return Math.max(1, Math.floor((area.clientHeight - head) / tallest));
}

/** Pages of a list that fit the window, so the list never scrolls. */
export function useFittedPages<T>(items: T[]): Pages<T> {
  const [area, setArea] = useState<HTMLElement | null>(null);
  const [size, setSize] = useState(UNMEASURED);
  // An item, not a page number: resizing the window keeps the reader at the same place.
  const [anchor, setAnchor] = useState(0);

  const measure = useCallback(() => {
    const fit = area && rowsThatFit(area);
    if (fit) setSize(fit);
  }, [area]);
  // The rows are only there to measure once the list is loaded.
  useLayoutEffect(measure, [measure, items.length]);
  useLayoutEffect(() => {
    if (!area || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(area);
    return () => observer.disconnect();
  }, [area, measure]);

  const reachable = Math.min(anchor, Math.max(0, items.length - 1));
  const start = Math.floor(reachable / size) * size;
  return {
    shown: items.slice(start, start + size),
    start,
    total: items.length,
    previous: start > 0 ? () => setAnchor(start - size) : null,
    next: start + size < items.length ? () => setAnchor(start + size) : null,
    toFirst: () => setAnchor(0),
    area: setArea,
  };
}
