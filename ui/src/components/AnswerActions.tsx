import { useEffect, useState } from "react";
import { durationText } from "../lib/duration";
import { copyAnswer } from "../lib/copyAnswer";
import { Icon } from "./Icon";

const SHOWN_MS = 2000;

/** Under a complete answer: copy it, save it, or ask again. */
export default function AnswerActions({
  text,
  html,
  onAskAgain,
  onSave,
  tookMs,
}: {
  text: string;
  /** The answer as shown, read when it is needed. */
  html: () => string;
  onAskAgain?: () => void;
  onSave?: (html: string) => Promise<unknown>;
  tookMs?: number;
}) {
  const [note, setNote] = useState<{ text: string; failed?: boolean } | null>(null);
  useEffect(() => {
    if (!note || note.failed) return;
    const t = setTimeout(() => setNote(null), SHOWN_MS);
    return () => clearTimeout(t);
  }, [note]);
  const copied = note?.text === "Copied";
  return (
    <div className="answer-actions">
      <button
        type="button"
        className="answer-action"
        onClick={() =>
          void copyAnswer(html(), text).then(
            () => setNote({ text: "Copied" }),
            () => setNote({ text: "Could not copy. Select the text and press Ctrl+C.", failed: true }),
          )
        }
      >
        <Icon name={copied ? "check" : "copy"} size={14} /> Copy
      </button>
      {onSave && (
        <button
          type="button"
          className="answer-action"
          onClick={() =>
            void onSave(html()).then(
              () => setNote(null),
              (e) => setNote({ text: `Could not save. ${e}`, failed: true }),
            )
          }
        >
          <Icon name="download" size={14} /> Save
        </button>
      )}
      {onAskAgain && (
        <button type="button" className="answer-action" onClick={onAskAgain}>
          <Icon name="reset" size={14} /> Ask again
        </button>
      )}
      {tookMs !== undefined && <span className="answer-took">Took {durationText(tookMs)}</span>}
      <span role="status" className="answer-note" data-failed={note?.failed || undefined}>
        {note?.text}
      </span>
    </div>
  );
}
