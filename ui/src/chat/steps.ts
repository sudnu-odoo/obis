import type { AnswerCheck } from "../lib/bindings/AnswerCheck";
import type { JsonValue } from "../lib/bindings/serde_json/JsonValue";
import { appOf } from "../lib/odooApps";

/** What the assistant is doing, in plain words. */
const LABELS: Record<string, string> = {
  Read: "Reading the Odoo source",
  Grep: "Searching the Odoo source",
  Glob: "Looking for files",
  Edit: "Updating its notes",
  Write: "Updating its notes",
  odoo_look_up: "Looking it up in Odoo",
  odoo_screenshots: "Taking screenshots of Odoo",
  odoo_model: "Looking up fields and buttons in Odoo",
  odoo_views: "Looking up screens in Odoo",
  odoo_where_used: "Checking where Odoo uses it",
  odoo_compare: "Comparing Odoo versions",
  spec_build: "Drawing the spec",
  spec_change: "Changing the spec",
  rfp_gap_read: "Reading the RFP & GAP sheet",
  rfp_gap_write: "Filling in the RFP & GAP sheet",
  diagram_summary: "Checking the layout",
  diagram_add_text: "Adding text",
  diagram_add_image: "Placing a screenshot",
  diagram_add_arrow: "Drawing an arrow",
  diagram_add_pointer: "Pointing at a field",
  diagram_add_highlight: "Outlining a part of the screen",
  diagram_add_box: "Adding a box",
  diagram_add_frame: "Adding a frame",
  diagram_set_text: "Editing text",
  diagram_move: "Moving something",
  diagram_delete: "Removing something",
};

const MAX_DETAIL = 60;
const CODE_FILE = /\.(?:py|xml|js|scss|css|po)$/;

export interface Step {
  label: string;
  /** What it is about, never a name from the code: the app and the Odoo version, a title. */
  detail?: string;
}

function shortName(tool: string): string {
  return tool.replace(/^mcp__[^_]+(?:_[^_]+)*?__/, "");
}

/** Whether a step reads how Odoo itself works. */
export function isSourceLookup(name: string): boolean {
  return [
    "Read",
    "Grep",
    "odoo_look_up",
    "odoo_model",
    "odoo_views",
    "odoo_where_used",
    "odoo_compare",
  ].includes(shortName(name));
}

/** How far a look-up checks the answer, in the assistant's own words. */
export function checkOf(name: string, input: JsonValue): AnswerCheck | undefined {
  if (shortName(name) !== "odoo_look_up" || !input || typeof input !== "object" || Array.isArray(input))
    return undefined;
  const { depth, reason } = input;
  if ((depth !== "balanced" && depth !== "deeper") || typeof reason !== "string") return undefined;
  return { depth, reason };
}

export const DEPTH_TITLES = { balanced: "Balanced", deeper: "Deeper" } as const;

export function toolLabel(name: string): string {
  const short = shortName(name);
  if (LABELS[short]) return LABELS[short];
  const words = short.replace(/_/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** The name `rfp_gap_write` gives the sheet (FILE_NAME in obis/spreadsheet/rfp_gap.py). */
const RFP_GAP_FILE = "RFP & GAP.xlsx";

/** The file in the session's outputs that a step makes or changes, if any. */
export function fileMade(name: string, input: JsonValue): string | undefined {
  const tool = shortName(name);
  if (tool === "rfp_gap_write") return RFP_GAP_FILE;
  if (tool !== "Write" && tool !== "Edit") return undefined;
  const path = input && typeof input === "object" && !Array.isArray(input) ? input.file_path : null;
  return typeof path === "string" ? /(?:^|\/)outputs\/([^/]+)$/.exec(path)?.[1] : undefined;
}

/** One step of the assistant, for someone following along. */
export function describeStep(name: string, input: JsonValue): Step {
  const args = input && typeof input === "object" && !Array.isArray(input) ? input : {};
  const text = (key: string) => (typeof args[key] === "string" ? args[key] : "");
  const list = (key: string) => {
    const value = args[key];
    return Array.isArray(value) ? value.filter((v) => typeof v === "string") : [];
  };
  const label = toolLabel(name);
  switch (shortName(name)) {
    case "Read":
      return readStep(text("file_path"));
    case "Grep":
      return step(label, [sourcePlace(text("path"))]);
    case "odoo_look_up": {
      const check = checkOf(name, input);
      return step(label, [check ? `${DEPTH_TITLES[check.depth]}: ${check.reason}` : ""]);
    }
    case "odoo_model":
    case "odoo_where_used":
      return step(label, [apps([text("model")]), odoo(text("version"))]);
    case "odoo_views":
      return step(label, [apps(list("models")), odoo(text("version"))]);
    case "odoo_compare":
      return step(label, [
        `${text("from_version")} → ${text("to_version")}`,
        apps([...list("modules"), ...list("models")]),
      ]);
    case "spec_build":
      return step(label, [text("title")]);
    case "diagram_add_box":
    case "diagram_add_text":
    case "diagram_set_text":
      return step(label, [text("text")]);
    default:
      return { label };
  }
}

function step(label: string, parts: string[]): Step {
  const detail = parts.filter(Boolean).join(" · ").replace(/\s+/g, " ");
  if (!detail) return { label };
  return { label, detail: detail.length > MAX_DETAIL ? `${detail.slice(0, MAX_DETAIL - 1)}…` : detail };
}

function readStep(path: string): Step {
  const file = path.split("/").at(-1) ?? "";
  if (/\/(?:guides|skills)\//.test(path)) {
    return step("Reading its instructions", [file.replace(/\.md$/, "").replace(/-/g, " ")]);
  }
  const place = sourcePlace(path);
  if (place) return step(LABELS.Read, [place]);
  return step("Reading a file", [CODE_FILE.test(file) ? "" : file]);
}

/** The app and the Odoo version a source path belongs to: "Sales · Odoo 20.0". */
function sourcePlace(path: string): string {
  const source = /\/((?:saas-)?\d+\.\d)\/(?:odoo|enterprise)(?:\/|$)(.*)/.exec(path);
  if (!source) return "";
  const app = /^(?:odoo\/addons\/|addons\/)?([a-z0-9_]+)(?:\/|$)/.exec(source[2])?.[1];
  return [app && appOf(app), odoo(source[1])].filter(Boolean).join(" · ");
}

function odoo(version: string): string {
  return version && `Odoo ${version}`;
}

/** The apps models and modules belong to, once each: "Sales, Inventory". */
function apps(technicalNames: string[]): string {
  return [...new Set(technicalNames.map(appOf))].filter(Boolean).join(", ");
}
