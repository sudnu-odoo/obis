import { saveFile } from "./saveFile";

const STYLE =
  "body{font:16px/1.6 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem;color:#202020}" +
  "table{border-collapse:collapse}th,td{border:1px solid #ccc;padding:.4rem .6rem;text-align:left;vertical-align:top}";

/** Keep an answer as a page any browser or word processor opens; false when cancelled. */
export function saveAnswer(title: string, html: string): Promise<boolean> {
  const name = title.replace(/[\\/:*?"<>|]+/g, " ").trim() || "Answer";
  const heading = document.createElement("title");
  heading.textContent = name;
  const page = `<!doctype html><html><head><meta charset="utf-8">${heading.outerHTML}<style>${STYLE}</style></head><body>${html}</body></html>`;
  return saveFile(new Blob([page], { type: "text/html" }), `${name}.html`, "Save the answer", "html");
}
