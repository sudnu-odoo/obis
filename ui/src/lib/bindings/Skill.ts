import type { SkillInfo } from "./SkillInfo";

/**
 * A skill with its instructions.
 */
export type Skill = { info: SkillInfo, 
/**
 * The instructions, in Markdown.
 */
body: string, };
