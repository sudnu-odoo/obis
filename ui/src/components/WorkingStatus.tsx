import { useEffect, useState } from "react";
import { lastQuestion, type ChatItem } from "../chat/chatState";
import { toolLabel, type Step } from "../chat/steps";
import { durationText } from "../lib/duration";

export const COMPACT = "/compact";

/** What the assistant does right now. */
function currentStep(items: ChatItem[]): Step {
  if (lastQuestion(items)?.trim() === COMPACT) return { label: "Shortening the conversation" };
  const last = items.at(-1);
  if (last?.role === "assistant") return { label: "Writing the answer" };
  const running = items.filter((i) => i.role === "tool" && i.status === "running").at(-1);
  if (running?.role !== "tool") return { label: "Thinking" };
  return { label: running.label ?? toolLabel(running.name), detail: running.detail };
}

/** Under the chat while the assistant works: what it is doing, and for how long already. */
export default function WorkingStatus({ items, startedAt }: { items: ChatItem[]; startedAt?: number }) {
  const { label, detail } = currentStep(items);
  return (
    <div className="working">
      <span className="working-dots" aria-hidden="true">
        <i />
        <i />
        <i />
      </span>
      <span role="status" className="working-label">
        {label}…
      </span>
      {detail && <span className="working-detail">{detail}</span>}
      {startedAt !== undefined && <Elapsed since={startedAt} />}
    </div>
  );
}

/** Apart from the status, so a screen reader is not told the time every second. */
function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return (
    <span className="working-time" role="timer" aria-label="Time so far">
      {durationText(now - since)}
    </span>
  );
}
