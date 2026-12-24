import type { Attachment } from "../lib/bindings/Attachment";

/** What is typed and attached but not sent yet. */
export interface Draft {
  text: string;
  attachments: Attachment[];
}

export const EMPTY_DRAFT: Draft = { text: "", attachments: [] };

/** One draft per session, so what was meant for one project is never sent to another. */
export type Drafts = Record<string, Draft>;

export function draftOf(drafts: Drafts, key: string): Draft {
  return drafts[key] ?? EMPTY_DRAFT;
}

export function changeDraft(drafts: Drafts, key: string, change: (draft: Draft) => Draft): Drafts {
  return { ...drafts, [key]: change(draftOf(drafts, key)) };
}

/** Put an unsent message back, before anything typed since. */
export function giveBack(drafts: Drafts, key: string, unsent: Draft): Drafts {
  return changeDraft(drafts, key, (now) => ({
    text: [unsent.text, now.text].filter(Boolean).join("\n"),
    attachments: [
      ...unsent.attachments,
      ...now.attachments.filter((a) => !unsent.attachments.some((u) => u.storedFile === a.storedFile)),
    ],
  }));
}
