import { useState } from "react";
import { isFinishedDrawing, type ChatItem } from "../chat/chatState";
import { isSourceLookup, toolLabel } from "../chat/steps";

type Tool = Extract<ChatItem, { role: "tool" }>;

/** While the assistant works, this many of its latest finished steps stay in view. */
const LIVE_STEPS = 3;

const ICON = { running: "", ok: "✓", error: "✗" } as const;

function StepIcon({ status }: { status: Tool["status"] }) {
  return status === "running" ? (
    <span className="spinner spinner-small" aria-hidden="true" />
  ) : (
    <span className="tool-icon" aria-hidden="true">
      {ICON[status]}
    </span>
  );
}

function StepList({ steps }: { steps: Tool[] }) {
  return (
    <ul className="tool-list" aria-label="Steps">
      {steps.map((s, i) => (
        <li key={s.id ?? i} className="msg-tool" data-status={s.status}>
          <StepIcon status={s.status} />
          <span>{labelOf(s)}</span>
          {s.detail && <span className="tool-detail">{s.detail}</span>}
        </li>
      ))}
    </ul>
  );
}

function labelOf(step: Tool): string {
  return step.label ?? toolLabel(step.name);
}

/** Several finished steps that only looked things up say so, instead of naming the last one. */
function checkedSource(steps: Tool[]): boolean {
  return steps.length > 1 && steps.some((s) => isSourceLookup(s.name)) && !steps.some(isFinishedDrawing);
}

function countText(steps: number): string {
  return `${steps} ${steps === 1 ? "step" : "steps"}`;
}

/**
 * A run of the assistant's steps as one line: the latest step, with a count and how many
 * failed; a click lists them all.
 */
export default function ToolSteps({ steps }: { steps: Tool[] }) {
  const [open, setOpen] = useState(false);
  const last = steps[steps.length - 1];
  const failed = steps.filter((s) => s.status === "error").length;
  const label = last.status !== "running" && checkedSource(steps) ? "Checked the Odoo source" : labelOf(last);
  return (
    <div className="tool-steps">
      <button
        type="button"
        className="msg-tool tool-line"
        data-status={last.status}
        aria-expanded={open}
        aria-label={`${label}, ${countText(steps.length)}${failed ? `, ${failed} failed` : ""}`}
        onClick={() => setOpen((o) => !o)}
      >
        <StepIcon status={last.status} />
        <span>{label}</span>
        {steps.length > 1 && <span className="tool-count">· {countText(steps.length)}</span>}
        {failed > 0 && steps.length > 1 && <span className="tool-failed">· {failed} failed</span>}
      </button>
      {open && <StepList steps={steps} />}
    </div>
  );
}

/** The steps while they happen: the latest finished ones in full, the earlier ones on a click. */
export function LiveSteps({ steps }: { steps: Tool[] }) {
  const [all, setAll] = useState(false);
  const finished = steps.filter((s) => s.status !== "running");
  const earlier = finished.length - LIVE_STEPS;
  if (finished.length === 0) return null;
  return (
    <div className="tool-steps tool-steps-live">
      {earlier > 0 && (
        <button
          type="button"
          className="msg-tool tool-line"
          aria-expanded={all}
          onClick={() => setAll((a) => !a)}
        >
          {all ? "Show only the latest steps" : `${earlier} earlier ${earlier === 1 ? "step" : "steps"}`}
        </button>
      )}
      <StepList steps={all ? finished : finished.slice(-LIVE_STEPS)} />
    </div>
  );
}
