import { expect, it } from "vitest";
import type { Attachment } from "../lib/bindings/Attachment";
import { changeDraft, draftOf, EMPTY_DRAFT, giveBack } from "./drafts";

const file = (storedFile: string): Attachment => ({
  name: storedFile,
  storedFile,
  layoutImage: null,
  pages: 1,
  removed: 0,
  scanned: false,
});

it("keeps one draft per session", () => {
  const drafts = changeDraft({}, "acme", () => ({ text: "For Acme", attachments: [file("a")] }));
  expect(draftOf(drafts, "acme").text).toBe("For Acme");
  expect(draftOf(drafts, "globex")).toEqual(EMPTY_DRAFT);
});

it("gives an unsent message back before what was typed since", () => {
  const unsent = { text: "First", attachments: [file("a")] };
  const drafts = { acme: { text: "Second", attachments: [file("a"), file("b")] } };
  expect(giveBack(drafts, "acme", unsent).acme).toEqual({
    text: "First\nSecond",
    attachments: [file("a"), file("b")],
  });
  expect(giveBack({}, "acme", unsent).acme).toEqual(unsent);
});
