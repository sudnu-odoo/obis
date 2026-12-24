import type { ContextUse } from "../lib/bindings/ContextUse";

/** What fits in a conversation when the assistant has not said it yet. */
const DEFAULT_WINDOW = 200_000;

export interface ContextCircleProps {
  /** Not known for a session answered before the app kept it. */
  context?: ContextUse;
  disabled?: boolean;
  onCompact: () => void;
}

/**
 * How full the conversation is, as a small ring. Clicking it shortens the
 * conversation to a summary, so long sessions keep working.
 */
export default function ContextCircle({ context, disabled, onCompact }: ContextCircleProps) {
  const used = context ? Math.min(1, context.tokens / (context.window ?? DEFAULT_WINDOW)) : 0;
  const percent = Math.round(used * 100);
  const full = context ? `Conversation ${percent}% full. ` : "";
  const r = 6;
  const length = 2 * Math.PI * r;
  return (
    <button
      type="button"
      className="icon-btn context-circle"
      data-level={percent >= 80 ? "hot" : percent >= 60 ? "warm" : undefined}
      aria-label={`${full}Shorten the conversation`}
      title={`${full}Click to shorten it to a summary: the assistant answers faster, and you can still read everything.`}
      disabled={disabled}
      onClick={onCompact}
    >
      <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
        <circle cx="8" cy="8" r={r} fill="none" stroke="currentColor" strokeOpacity="0.25" strokeWidth="2" />
        <circle
          cx="8"
          cy="8"
          r={r}
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeDasharray={`${used * length} ${length}`}
          transform="rotate(-90 8 8)"
        />
      </svg>
    </button>
  );
}
