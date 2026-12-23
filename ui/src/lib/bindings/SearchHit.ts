import type { SessionMeta } from "./SessionMeta";

/**
 * A session that matches a search, with where the words were said.
 */
export type SearchHit = { project: string, session: SessionMeta, 
/**
 * Up to two passages of the conversation holding the words.
 */
snippets: Array<string>, };
