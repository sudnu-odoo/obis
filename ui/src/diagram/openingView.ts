/** The visible canvas, in screen pixels. */
export interface Canvas {
  width: number;
  height: number;
}

export interface OpeningView {
  scrollX: number;
  scrollY: number;
  zoom: number;
}

const MARGIN = { top: 80, right: 72, bottom: 72, left: 24 };
/** Smaller than this, the text of a drawing cannot be read. */
const READABLE_ZOOM = 0.3;
const MIN_ZOOM = 0.1;

/**
 * Where a drawing opens: whole when that stays readable. A long one (a spec with many
 * screens) opens at its start instead, as wide as the canvas, to scroll down through.
 */
export function openingView(
  [left, top, right, bottom]: readonly [number, number, number, number],
  canvas: Canvas,
): OpeningView {
  const room = {
    width: Math.max(1, canvas.width - MARGIN.left - MARGIN.right),
    height: Math.max(1, canvas.height - MARGIN.top - MARGIN.bottom),
  };
  const fitWidth = room.width / Math.max(1, right - left);
  const fitWhole = Math.min(fitWidth, room.height / Math.max(1, bottom - top));
  const whole = fitWhole >= READABLE_ZOOM || fitWhole === fitWidth;
  const zoom = Math.min(1, Math.max(MIN_ZOOM, whole ? fitWhole : fitWidth));
  const spareWidth = Math.max(0, room.width - (right - left) * zoom);
  const spareHeight = whole ? Math.max(0, room.height - (bottom - top) * zoom) : 0;
  return {
    scrollX: (MARGIN.left + spareWidth / 2) / zoom - left,
    scrollY: (MARGIN.top + spareHeight / 2) / zoom - top,
    zoom,
  };
}
