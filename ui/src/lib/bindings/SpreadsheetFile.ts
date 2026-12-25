/**
 * A spreadsheet for the side panel.
 */
export type SpreadsheetFile = {
/**
 * Changes whenever the file does.
 */
version: string,
/**
 * The .xlsx file, in base64.
 */
contents: string, };
