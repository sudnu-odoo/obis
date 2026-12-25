/**
 * Google Sheets exports a formula Excel does not know as
 * `=IFERROR(__xludf.DUMMYFUNCTION("the formula"), last result)`, the formula cut in
 * pieces joined by `&`. This reads it back, and writes LET out, for an engine that
 * knows neither.
 */

const WRAPPER = /^=\s*IFERROR\(__xludf\.DUMMYFUNCTION\(/i;
/** Functions that take a formula as argument; without them, the last result is kept. */
const NOT_SUPPORTED = /\b(LAMBDA|MAP|SCAN|REDUCE|BYROW|BYCOL|MAKEARRAY)\(/i;
/** LET copies a value's formula to every use: past this the copies are not worth it. */
const LONGEST = 60_000;

export interface Unwrapped {
  /** The formula as written in Google Sheets, or null when it was not wrapped. */
  formula: string | null;
  /** The result Google Sheets last calculated, as written in the file. */
  lastResult: string;
}

/** The end of the quoted text starting at `start` (its closing quote). */
function closingQuote(text: string, start: number): number {
  const quote = text[start];
  for (let i = start + 1; i < text.length; i++) {
    if (text[i] !== quote) continue;
    if (text[i + 1] === quote) i++;
    else return i;
  }
  return text.length;
}

/** Split at the commas (or semicolons) that belong to no inner bracket or quote. */
function splitArguments(text: string): string[] {
  const parts: string[] = [];
  let depth = 0;
  let from = 0;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === '"' || c === "'") i = closingQuote(text, i);
    else if ("({[".includes(c)) depth++;
    else if (")}]".includes(c)) depth--;
    else if (c === "," && depth === 0) {
      parts.push(text.slice(from, i));
      from = i + 1;
    }
  }
  parts.push(text.slice(from));
  return parts;
}

/** The index of the bracket closing the one at `open`. */
function closingBracket(text: string, open: number): number {
  let depth = 0;
  for (let i = open; i < text.length; i++) {
    const c = text[i];
    if (c === '"' || c === "'") i = closingQuote(text, i);
    else if (c === "(") depth++;
    else if (c === ")" && --depth === 0) return i;
  }
  return -1;
}

export function unwrap(content: string): Unwrapped {
  if (!WRAPPER.test(content)) return { formula: null, lastResult: "" };
  const inside = content.slice(content.indexOf("(") + 1, content.lastIndexOf(")"));
  const [wrapped, ...rest] = splitArguments(inside);
  const quoted = wrapped.slice(wrapped.indexOf("(") + 1, wrapped.lastIndexOf(")"));
  let formula = "";
  for (let i = 0; i < quoted.length; i++) {
    if (quoted[i] !== '"') continue;
    const end = closingQuote(quoted, i);
    formula += quoted.slice(i + 1, end).replaceAll('""', '"');
    i = end;
  }
  return { formula: `=${formula}`, lastResult: rest.join(",").trim() };
}

/** Replace a name wherever it stands on its own, outside quotes and sheet names. */
function replaceName(text: string, name: string, value: string): string {
  let out = "";
  for (let i = 0; i < text.length; ) {
    if (text[i] === '"' || text[i] === "'") {
      const end = closingQuote(text, i) + 1;
      out += text.slice(i, end);
      i = end;
      continue;
    }
    const word = /^[A-Za-z_$][\w.$]*/.exec(text.slice(i, i + 80))?.[0];
    if (!word) {
      out += text[i++];
      continue;
    }
    const next = text[i + word.length];
    const isName = word.toLowerCase() === name.toLowerCase() && next !== "(" && next !== "!";
    out += isName ? value : word;
    i += word.length;
  }
  return out;
}

/** Write every LET(name, value, …, result) as its result, values in place of names. */
function withoutLet(formula: string): string | null {
  let text = formula;
  for (let at = lastLet(text); at !== null; at = lastLet(text)) {
    const open = at + 3;
    const close = closingBracket(text, open);
    if (close < 0) return null;
    const parts = splitArguments(text.slice(open + 1, close)).map((p) => p.trim());
    let result = parts[parts.length - 1];
    // From the last name to the first: a value may use the names before it.
    for (let i = parts.length - 3; i >= 0; i -= 2) {
      result = replaceName(result, parts[i], `(${parts[i + 1]})`);
      if (result.length > LONGEST) return null;
    }
    text = `${text.slice(0, at)}(${result})${text.slice(close + 1)}`;
    if (text.length > LONGEST) return null;
  }
  return text;
}

/** The last LET, which holds no other one. */
function lastLet(text: string): number | null {
  let found: number | null = null;
  for (let i = 0; i < text.length; i++) {
    if (text[i] === '"' || text[i] === "'") i = closingQuote(text, i);
    else if (/^LET\(/i.test(text.slice(i, i + 4)) && !/[\w.]/.test(text[i - 1] ?? "")) found = i;
  }
  return found;
}

/** A cell filled by the result of a formula elsewhere, such as a FILTER. */
const SPILLED = /DUMMYFUNCTION\("""COMPUTED_VALUE"""\)/;

/** A range turned to text cell by cell; the engine's `&` would join its cells. */
const RANGE_AS_TEXT = /(\$?[A-Z]+\$?\d+:\$?[A-Z]+\$?\d+)&""(?!")/g;

/** The engine has no way to write a quote inside a quoted text. */
function withoutInnerQuotes(formula: string): string {
  let out = "";
  for (let i = 0; i < formula.length; i++) {
    if (formula[i] === "'") {
      const end = closingQuote(formula, i);
      out += formula.slice(i, end + 1);
      i = end;
    } else if (formula[i] === '"') {
      const end = closingQuote(formula, i);
      const text = formula.slice(i + 1, end);
      out += text.includes('""') ? `("${text.replaceAll('""', '"&CHAR(34)&"')}")` : `"${text}"`;
      i = end;
    } else out += formula[i];
  }
  return out;
}

/** The formula as the engine can calculate it, or null when it cannot. */
function engineFormula(formula: string): string | null {
  if (NOT_SUPPORTED.test(formula)) return null;
  const plain = withoutLet(formula.replace(/\b_xlfn\.(_xlws\.)?/g, ""));
  if (plain === null) return null;
  return withoutInnerQuotes(
    plain
      .replace(/\bARRAY_CONSTRAIN\(/gi, "ARRAY.CONSTRAIN(")
      // The engine always calculates on whole ranges.
      .replace(/\bARRAYFORMULA\(/gi, "(")
      .replace(RANGE_AS_TEXT, "$1"),
  );
}

function keptResult(lastResult: string): string {
  return lastResult ? withoutInnerQuotes(`=${lastResult}`) : "";
}

export interface PlacedCell {
  col: number;
  row: number;
  content: string;
}

/**
 * What the engine should hold for the cells of one sheet, in the same order. A spilled
 * cell is left empty when the engine calculates its formula again, which refills it.
 */
export function forEngine(cells: PlacedCell[]): string[] {
  const sources: { col: number; row: number; calculated: boolean }[] = [];
  const contents = cells.map(({ col, row, content }) => {
    if (!content.startsWith("=") || SPILLED.test(content)) return content;
    const { formula, lastResult } = unwrap(content);
    const calculated = engineFormula(formula ?? content);
    if (formula !== null) sources.push({ col, row, calculated: calculated !== null });
    return calculated ?? keptResult(lastResult);
  });
  const isRefilled = ({ col, row }: PlacedCell) =>
    sources
      .filter((source) => source.col <= col && source.row <= row)
      .reduce<
        (typeof sources)[number] | null
      >((nearest, source) => (!nearest || source.row > nearest.row || (source.row === nearest.row && source.col > nearest.col) ? source : nearest), null)
      ?.calculated ?? false;
  return cells.map((cell, i) => {
    if (!SPILLED.test(cell.content)) return contents[i];
    return isRefilled(cell) ? "" : keptResult(unwrap(cell.content).lastResult);
  });
}
