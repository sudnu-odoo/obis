/**
 * Can the signed-in GitHub account read Odoo's repositories?
 */
export type GithubStatus = { 
/**
 * Always true: signing in needs nothing installed.
 */
installed: boolean, 
/**
 * The account reads Odoo Community (any GitHub account can).
 */
connected: boolean, 
/**
 * It also reads Odoo Enterprise (the account has access).
 */
enterprise: boolean, 
/**
 * GitHub did not answer (offline, or blocked by the network).
 */
unreachable: boolean, };
