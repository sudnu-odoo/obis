/**
 * A cell and what it should hold.
 */
export type CellEdit = {
sheet: string,
/**
 * Its place as shown on the sheet, e.g. "D7".
 */
cell: string, value: string | number | boolean | null, };
