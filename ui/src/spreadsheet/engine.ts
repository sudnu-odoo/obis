import {
  addFunction,
  CorePlugin,
  helpers,
  load,
  Model,
  registries,
  type CommandResult,
  type Zone,
} from "@odoo/o-spreadsheet";
import JSZip from "jszip";
import type { CellEdit } from "../lib/bindings/CellEdit";
import { forEngine } from "./googleFormulas";

/**
 * An .xlsx file opened in Odoo's own spreadsheet engine. The file on disk stays the
 * truth: the engine only shows and calculates it, and says which cells were changed.
 */
export interface OpenWorkbook {
  model: Model;
  /** The cells typed in since the last call. */
  takeEdits: () => CellEdit[];
  /** The formulas whose result is not the one last taken. */
  takeResults: () => CellEdit[];
}

interface Place {
  sheetId: string;
  col: number;
  row: number;
}

interface Guard {
  edited: (place: Place) => void;
  refused: (reason: string) => void;
}

// The library's enum has no values at run time in this build, only these words.
const ACCEPTED = "Success" as CommandResult;
const REFUSED = "Readonly" as CommandResult;

const IS_CALCULATED = "This cell is calculated. Change the cells it is based on instead.";
const NO_FORMULAS = "Type a value here. Formulas can be added in Google Sheets or Excel.";

/** What a person may do here: fill cells, resize and fold. The sheet's build stays. */
const ALLOWED = new Set([
  "UPDATE_CELL",
  "CLEAR_CELL",
  "CLEAR_CELLS",
  "DELETE_CONTENT",
  "RESIZE_COLUMNS_ROWS",
  "FOLD_HEADER_GROUP",
  "UNFOLD_HEADER_GROUP",
  "FOLD_ALL_HEADER_GROUPS",
  "UNFOLD_ALL_HEADER_GROUPS",
  "FOLD_HEADER_GROUPS_IN_ZONE",
  "UNFOLD_HEADER_GROUPS_IN_ZONE",
]);

export function placesIn({ left, right, top, bottom }: Zone): { col: number; row: number }[] {
  const places = [];
  for (let row = top; row <= bottom; row++) {
    for (let col = left; col <= right; col++) places.push({ col, row });
  }
  return places;
}

type CoreCommand = Parameters<CorePlugin["handle"]>[0];
type PluginConfig = ConstructorParameters<typeof CorePlugin>[0];

/** Keeps formulas and layout as the template has them, and notes what was typed. */
class InputsOnly extends CorePlugin {
  static getters = [] as const;
  private guard?: Guard;

  constructor(config: PluginConfig) {
    super(config);
    this.guard = config.custom.guard;
  }

  allowDispatch(cmd: CoreCommand) {
    if (!this.guard || !("type" in cmd)) return ACCEPTED;
    if (!ALLOWED.has(cmd.type)) return REFUSED;
    const reason = this.reasonAgainst(cmd);
    if (!reason) return ACCEPTED;
    this.guard.refused(reason);
    return REFUSED;
  }

  handle(cmd: CoreCommand) {
    if (!this.guard) return;
    for (const place of this.contentChanges(cmd)) this.guard.edited(place);
  }

  private reasonAgainst(cmd: CoreCommand): string | null {
    if (cmd.type === "UPDATE_CELL" && cmd.content?.startsWith("=")) return NO_FORMULAS;
    const calculated = this.contentChanges(cmd).some((place) => this.getters.getCell(place)?.isFormula);
    return calculated ? IS_CALCULATED : null;
  }

  /** The cells a command gives another content. */
  private contentChanges(cmd: CoreCommand): Place[] {
    switch (cmd.type) {
      case "UPDATE_CELL":
        return cmd.content === undefined ? [] : [cmd];
      case "CLEAR_CELL":
        return [cmd];
      case "CLEAR_CELLS":
      case "DELETE_CONTENT":
        return cmd.target.flatMap((zone) =>
          placesIn(zone).map((place) => ({ sheetId: cmd.sheetId, ...place })),
        );
      default:
        return [];
    }
  }
}

/** One value of a function's argument: the engine calls it cell by cell for a range. */
function plain(argument: unknown): unknown {
  return (argument as { value?: unknown } | undefined)?.value;
}

let isPrepared = false;

/** Functions Google Sheets has and the engine lacks, and the guard above; once. */
function prepareEngine() {
  if (isPrepared) return;
  isPrepared = true;
  const { arg } = helpers;
  addFunction("N", {
    description: "A value as a number; text counts as 0.",
    args: [arg("value (any)", "The value to turn into a number.")],
    compute: (value) => {
      const given = plain(value);
      return typeof given === "number" ? given : Number(given === true);
    },
  });
  addFunction("REGEXMATCH", {
    description: "Whether a text matches a regular expression.",
    args: [
      arg("text (string)", "The text to look in."),
      arg("regular_expression (string)", "What to look for."),
    ],
    compute: (text, expression) => {
      const [, flags = "", pattern] = /^(?:\(\?(i)\))?(.*)$/s.exec(String(plain(expression) ?? "")) ?? [];
      return new RegExp(pattern, flags).test(String(plain(text) ?? ""));
    },
  });
  registries.corePluginRegistry.add("obis_inputs_only", InputsOnly);
}

async function filesOf(contents: ArrayBuffer): Promise<Record<string, unknown>> {
  const zip = await JSZip.loadAsync(contents);
  const entries = Object.values(zip.files).filter((file) => !file.dir);
  const read = entries.map(async (file) => {
    const isText = /\.(xml|rels|vml)$/.test(file.name);
    return [file.name, isText ? await file.async("text") : { imageSrc: "" }] as const;
  });
  return Object.fromEntries(await Promise.all(read));
}

const DEFAULT_ROW_HEIGHT = 20;

/** A row without a height of its own fits its text, as Google Sheets shows it. */
function fitRowsToText(rows: Record<number, { size?: number }>) {
  for (const row of Object.values(rows)) {
    if (row.size && Math.round(row.size) === DEFAULT_ROW_HEIGHT) delete row.size;
  }
}

/** The engine's data for a file, with the cells that hold formulas. */
function readData(files: Record<string, unknown>) {
  const data = load(files);
  const formulas: { sheet: string; col: number; row: number }[] = [];
  for (const sheet of data.sheets) {
    fitRowsToText(sheet.rows);
    const cells = Object.entries(sheet.cells as Record<string, string | undefined>).flatMap(
      ([place, content]) => (content ? [{ place, content, ...helpers.toCartesian(place) }] : []),
    );
    forEngine(cells).forEach((content, i) => {
      const { place, col, row, content: original } = cells[i];
      if (original.startsWith("=")) formulas.push({ sheet: sheet.name, col, row });
      sheet.cells[place] = content;
    });
  }
  return { data, formulas };
}

/** Errors as spreadsheet files write them. */
const ERRORS: Record<string, string> = {
  "#REF": "#REF!",
  "#BAD_EXPR": "#VALUE!",
  "#CYCLE": "#VALUE!",
  "#ERROR": "#VALUE!",
  "#SPILL!": "#VALUE!",
};

/** `onRefused` tells why a change was not made; without it, the workbook is not editable. */
export async function openWorkbook(
  contents: ArrayBuffer,
  onRefused?: (reason: string) => void,
): Promise<OpenWorkbook> {
  prepareEngine();
  const { data, formulas } = readData(await filesOf(contents));
  const touched = new Map<string, Place>();
  const guard: Guard = {
    edited: (place) =>
      touched.set(`${place.sheetId}/${place.col}/${place.row}`, {
        sheetId: place.sheetId,
        col: place.col,
        row: place.row,
      }),
    refused: (reason) => onRefused?.(reason),
  };
  const model = new Model(data, { mode: onRefused ? "normal" : "readonly", custom: { guard } });
  const { getters } = model;

  const cellAt = ({ sheetId, col, row }: Place): CellEdit => {
    const { value } = getters.getEvaluatedCell({ sheetId, col, row });
    const isError = typeof value === "string" && value.startsWith("#");
    return {
      sheet: getters.getSheetName(sheetId),
      cell: helpers.toXC(col, row),
      value: isError ? (ERRORS[value] ?? value) : (value ?? null),
    };
  };
  /** Of these places, those whose value is another one than last time. */
  const changes = (known: Map<string, CellEdit["value"]>, places: Place[]) =>
    places.map(cellAt).filter((now) => {
      const key = `${now.sheet}!${now.cell}`;
      const isNew = !known.has(key) || known.get(key) !== now.value;
      known.set(key, now.value);
      return isNew;
    });

  /** The formulas, and the cells the lists they return fill now. */
  const calculated = (): Place[] => {
    const places = new Map<string, Place>();
    for (const { sheet, col, row } of formulas) {
      const sheetId = getters.getSheetIdByName(sheet);
      if (!sheetId) continue;
      const zone = getters.getSpreadZone({ sheetId, col, row }) ?? {
        left: col,
        right: col,
        top: row,
        bottom: row,
      };
      for (const cell of placesIn(zone)) {
        places.set(`${sheetId}/${cell.col}/${cell.row}`, { sheetId, ...cell });
      }
    }
    return [...places.values()];
  };

  const savedEdits = new Map<string, CellEdit["value"]>();
  const savedResults = new Map<string, CellEdit["value"]>();
  return {
    model,
    takeEdits: () => changes(savedEdits, [...touched.values()]),
    takeResults: () => changes(savedResults, calculated()),
  };
}
