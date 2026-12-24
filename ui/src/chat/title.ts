export const DEFAULT_TITLE = "New session";
/** What earlier versions called a session before its first message. */
const OLD_DEFAULT_TITLE = "New spec";

/** Nobody named this session yet: its first message will. */
export function isUnnamed(title: string): boolean {
  return title === DEFAULT_TITLE || title === OLD_DEFAULT_TITLE;
}

const MAX = 60;
/** The skill a message starts with says how to answer, not what it is about. */
const SKILL = /^\/(?!version-(?:sh-|saas-|\d))[a-z][\w-]*\s+/;

/** A version named with "/": only its number reads well in a title. */
const VERSION = /(?<!\S)\/version-(?:sh-|saas-)?(\d+\.\d+)/g;

/** Session title derived from the first message, or null when there is no text. */
export function titleFromMessage(text: string): string | null {
  const firstLine = text
    .trim()
    .replace(SKILL, "")
    .split("\n")[0]
    .replace(VERSION, "$1")
    .replace(/\s+/g, " ")
    .trim();
  if (!firstLine) return null;
  if (firstLine.length <= MAX) return firstLine;
  const cut = firstLine.slice(0, MAX - 1);
  const atWord = cut.lastIndexOf(" ");
  return (atWord > MAX / 2 ? cut.slice(0, atWord) : cut).trimEnd() + "…";
}
