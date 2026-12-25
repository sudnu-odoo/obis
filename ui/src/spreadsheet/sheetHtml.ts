import type { Border, Model, Style, Zone } from "@odoo/o-spreadsheet";

/**
 * Cells as a formatted table for the clipboard: pasted in Google Sheets, Excel or a
 * document it keeps the colours, borders, merged cells, sizes and number formats.
 */
export interface CopiedCells {
  html: string;
  text: string;
}

const FONT = "Arial, sans-serif";
/** Without this mark Excel starts another row at a line break. */
const LINE_BREAK = '<br style="mso-data-placement:same-cell">';
const NUMBER_IN_GOOGLE = 3;
const TEXT_IN_GOOGLE = 2;

/** Every used cell of the sheet shown. */
export function copySheet(model: Model): CopiedCells {
  const sheetId = model.getters.getActiveSheetId();
  return copyZone(model, model.getters.getSheetZone(sheetId));
}

/** The cells of a zone: hidden rows and columns, and empty ones at the end, are left out. */
export function copyZone(model: Model, zone: Zone): CopiedCells {
  const { getters } = model;
  const sheetId = getters.getActiveSheetId();
  const cols = range(zone.left, zone.right).filter((col) => !getters.isColHidden(sheetId, col));
  const rows = range(zone.top, zone.bottom).filter((row) => !getters.isRowHidden(sheetId, row));
  const textAt = (col: number, row: number) => getters.getEvaluatedCell({ sheetId, col, row }).formattedValue;
  const lastRow = rows.findLastIndex((row) => cols.some((col) => textAt(col, row)));
  const usedRows = rows.slice(0, lastRow + 1);
  const isColUsed = (col: number) =>
    usedRows.some((row) => textAt(col, row) || getters.isInMerge({ sheetId, col, row }));
  const usedCols = cols.slice(0, cols.findLastIndex(isColUsed) + 1);

  const widths = usedCols.map((col) => `<col width="${getters.getColSize(sheetId, col)}">`);
  const lines = usedRows.map((row) => {
    const cells = usedCols.map((col) => cellHtml(model, { sheetId, col, row }, usedCols, usedRows));
    return `<tr style="height:${getters.getRowSize(sheetId, row)}px">${cells.join("")}</tr>`;
  });
  const table =
    '<table xmlns="http://www.w3.org/1999/xhtml" cellspacing="0" cellpadding="0" border="0" ' +
    'style="table-layout:fixed;width:0px;border-collapse:collapse">';
  return {
    html: `${table}<colgroup>${widths.join("")}</colgroup><tbody>${lines.join("")}</tbody></table>`,
    text: usedRows.map((row) => usedCols.map((col) => quoted(textAt(col, row))).join("\t")).join("\n"),
  };
}

type Position = Parameters<Model["getters"]["getCellComputedStyle"]>[0];

function cellHtml(model: Model, position: Position, cols: number[], rows: number[]): string {
  const { getters } = model;
  const { sheetId, col, row } = position;
  const merge = getters.getMerge(position);
  let spans = "";
  if (merge) {
    const mergedCols = cols.filter((c) => c >= merge.left && c <= merge.right);
    const mergedRows = rows.filter((r) => r >= merge.top && r <= merge.bottom);
    if (col !== mergedCols[0] || row !== mergedRows[0]) return "";
    spans = ` colspan="${mergedCols.length}" rowspan="${mergedRows.length}"`;
  }
  const source = merge ? { sheetId, col: merge.left, row: merge.top } : position;
  const cell = getters.getEvaluatedCell(source);
  const style = getters.getCellComputedStyle(source);
  const css = [
    ...textCss(style, cell.defaultAlign),
    ...borderCss(getters.getCellComputedBorder(position)),
    ...(typeof cell.value === "number" && cell.format
      ? [`mso-number-format:${excelFormat(cell.format)}`]
      : []),
  ].join(";");
  const text = escapeHtml(cell.formattedValue).replaceAll("\n", LINE_BREAK);
  return `<td${spans}${valueAttributes(cell.value, cell.format)} style="${escapeHtml(css)}">${text}</td>`;
}

/** The value behind the text shown, as Google Sheets and LibreOffice read it. */
function valueAttributes(value: unknown, format?: string): string {
  if (typeof value === "number") {
    const google = escapeHtml(JSON.stringify({ 1: NUMBER_IN_GOOGLE, 3: value }));
    const shown = format ? escapeHtml(JSON.stringify({ 1: 2, 2: format, 3: 1 })) : "";
    const libre = format ? ` sdnum="1033;0;${escapeHtml(format)}"` : "";
    return ` data-sheets-value="${google}"${shown && ` data-sheets-numberformat="${shown}"`} sdval="${value}"${libre}`;
  }
  if (typeof value !== "string" || !value) return "";
  // Text that looks like a number or a date must stay text.
  return ` data-sheets-value="${escapeHtml(JSON.stringify({ 1: TEXT_IN_GOOGLE, 2: value }))}"`;
}

function textCss(style: Style, defaultAlign: string): string[] {
  const lines = [style.underline && "underline", style.strikethrough && "line-through"].filter(Boolean);
  return [
    `font-family:${FONT}`,
    `font-size:${style.fontSize ?? 10}pt`,
    `font-weight:${style.bold ? "bold" : "normal"}`,
    `font-style:${style.italic ? "italic" : "normal"}`,
    `text-decoration:${lines.join(" ") || "none"}`,
    `color:${style.textColor ?? "#000000"}`,
    ...(style.fillColor ? [`background-color:${style.fillColor}`] : []),
    `text-align:${style.align ?? defaultAlign}`,
    `vertical-align:${style.verticalAlign ?? "bottom"}`,
    // "overflow" lets a long title run over the empty cells next to it.
    style.wrapping === "wrap" ? "white-space:normal;word-wrap:break-word" : "white-space:nowrap",
    "padding:2px 3px",
  ];
}

const LINES: Record<string, string> = {
  thin: "1px solid",
  medium: "2px solid",
  thick: "3px solid",
  dashed: "1px dashed",
  dotted: "1px dotted",
};

function borderCss(border: Border | null): string[] {
  return (["top", "right", "bottom", "left"] as const).flatMap((side) => {
    const line = border?.[side];
    return line ? [`border-${side}:${LINES[line.style] ?? LINES.thin} ${line.color}`] : [];
  });
}

/** Excel reads a format from the style, every sign escaped. */
function excelFormat(format: string): string {
  return `"${format.replace(/[^A-Za-z0-9]/g, (sign) => `\\${sign}`)}"`;
}

/** A cell's text in tab-separated text: quoted when it holds a tab, line break or quote. */
function quoted(text: string): string {
  return /[\t\n"]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

function escapeHtml(text: string): string {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function range(from: number, to: number): number[] {
  return Array.from({ length: to - from + 1 }, (_, i) => from + i);
}
