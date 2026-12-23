/**
 * What the AI may do on a session's database. The AI's Odoo tools read it from
 * `session.json` on every call and refuse what it does not allow, whatever the
 * AI says it was told.
 */
export type Access = "askFirst" | "auto" | "readOnly";
