import {
  Fragment,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import { answerCheck, isFinishedDrawing, type ChatItem } from "../chat/chatState";
import { EMPTY_DRAFT, type Draft } from "../chat/drafts";
import type { Attachment } from "../lib/bindings/Attachment";
import type { AnswerCheck } from "../lib/bindings/AnswerCheck";
import type { ContextUse } from "../lib/bindings/ContextUse";
import type { Mode } from "../lib/bindings/Mode";
import type { Model } from "../lib/types";
import AnswerActions from "./AnswerActions";
import { Icon } from "./Icon";
import Markdown from "./Markdown";
import ModeMenu from "./ModeMenu";
import ModelMenu from "./ModelMenu";
import ToolSteps, { LiveSteps } from "./ToolSteps";
import WorkingStatus, { COMPACT } from "./WorkingStatus";
import ContextCircle from "./ContextCircle";
import { describeVersion, tokenAt, versionTokens } from "../lib/versionTokens";

export interface ChatPanelProps {
  items: ChatItem[];
  running: boolean;
  /** What is typed and attached so far; kept outside, one per session. */
  draft: Draft;
  onDraftChange: (change: (draft: Draft) => Draft) => void;
  onSend: (message: Draft) => void;
  /** Ask the last question again, after a failure or for another answer. */
  onAskAgain?: () => void;
  /** Keep an answer as a file. */
  onSaveAnswer?: (html: string) => Promise<unknown>;
  /** The session is still being read. */
  loading?: boolean;
  /** Why the session could not be read. */
  loadError?: string | null;
  onReload?: () => void;
  /** Shown while nothing was said yet; `begin` puts the start of a message in the box. */
  welcome?: (begin: (text: string) => void) => ReactNode;
  onStop: () => void;
  models?: Model[];
  selectedModel?: string;
  onModelChange?: (id: string) => void;
  /** Reasoning effort ("" = the CLI's default). */
  effort?: string;
  onEffortChange?: (effort: string) => void;
  onLogin?: (provider: string) => void;
  /** How far answers are checked. */
  mode?: Mode;
  onModeChange?: (mode: Mode) => void;
  /** Ask for the last answer again, checked further. */
  onCheckDeeper?: () => void;
  /** When the running answer was asked for, and how long the last one took. */
  startedAt?: number;
  tookMs?: number;
  context?: ContextUse;
  /** A choice beside the "+": the project of a new session, or the session's Odoo. */
  composerExtras?: ReactNode;
  /** Shorten the conversation to a summary. */
  onCompact?: () => void;
  /** Versions on this computer, offered as "/version-…" tokens in the message. */
  versions?: string[];
  /** Skills, offered as "/id" tokens: the AI follows the ones a message names. */
  skills?: { id: string; name: string; description: string }[];
  /** A question for the person above the composer (e.g. which Odoo version). */
  question?: ReactNode;
  /** Pick and prepare a file to attach; null when the person cancels. */
  onAttach?: () => Promise<Attachment | null>;
  notice?: string;
  onOpenSpec?: () => void;
}

/** Closer to the end than this, new words keep the chat scrolled down. */
const NEAR_END = 80;

export default function ChatPanel({
  items,
  running,
  draft,
  onDraftChange,
  onSend,
  onAskAgain,
  onSaveAnswer,
  loading = false,
  loadError,
  onReload,
  welcome,
  onStop,
  models = [],
  selectedModel = "",
  onModelChange,
  effort = "",
  onEffortChange,
  onLogin,
  mode = "auto",
  onModeChange,
  onCheckDeeper,
  startedAt,
  tookMs,
  context,
  composerExtras,
  onCompact,
  versions = [],
  skills = [],
  question,
  onAttach,
  onOpenSpec,
  notice,
}: ChatPanelProps) {
  const { text: typedText, attachments } = draft;
  const setText = (text: string) => onDraftChange((d) => ({ ...d, text }));
  const setAttached = (change: (list: Attachment[]) => Attachment[]) =>
    onDraftChange((d) => ({ ...d, attachments: change(d.attachments) }));
  const ready = !loading && !loadError;
  const [attaching, setAttaching] = useState(false);
  const [attachError, setAttachError] = useState<string | null>(null);
  const messages = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  // Someone reading further up is not pulled down by the words still arriving.
  const followEnd = useRef(true);
  const lastScrollTop = useRef(0);

  useEffect(() => {
    const list = messages.current;
    if (list && followEnd.current) list.scrollTop = list.scrollHeight;
  }, [items, running]); // when it stops running, the answer's buttons appear

  function send(e?: FormEvent) {
    e?.preventDefault();
    const text = typedText.trim();
    if (!text || running || !ready) return;
    followEnd.current = true;
    onDraftChange(() => EMPTY_DRAFT);
    onSend({ text, attachments });
  }

  /** Start the message for the person; what they typed already stays after it. */
  const begun = useRef("");
  function begin(start: string) {
    // Another way to begin replaces the one picked before, not what was typed after it.
    const previous = begun.current;
    begun.current = start;
    onDraftChange((d) => ({
      ...d,
      text: start + (previous && d.text.startsWith(previous) ? d.text.slice(previous.length) : d.text),
    }));
    requestAnimationFrame(() => {
      const box = input.current;
      box?.focus();
      box?.setSelectionRange(box.value.length, box.value.length);
    });
  }

  async function attach() {
    if (!onAttach) return;
    setAttaching(true);
    setAttachError(null);
    try {
      const file = await onAttach();
      if (file) setAttached((list) => [...list.filter((a) => a.storedFile !== file.storedFile), file]);
    } catch (e) {
      setAttachError(String(e));
    } finally {
      setAttaching(false);
    }
  }

  // "/ver" at the end of the message: offer the matching version tokens.
  const typed = tokenAt(typedText);
  const suggestions = typed ? slashOptions(typed, versions, skills) : [];
  const [pickedSuggestion, setPickedSuggestion] = useState(0);
  const suggestion = suggestions[Math.min(pickedSuggestion, suggestions.length - 1)]?.token;
  const highlight = useRef<HTMLDivElement>(null);
  const known = new Set([COMPACT, ...skills.map((s) => `/${s.id}`), ...versionTokens(versions)]);
  function complete(token: string) {
    setText(typedText.slice(0, typedText.length - (typed?.length ?? 0)) + token + " ");
    setPickedSuggestion(0);
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (suggestions.length && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
      e.preventDefault();
      const step = e.key === "ArrowDown" ? 1 : suggestions.length - 1;
      setPickedSuggestion((i) => (i + step) % suggestions.length);
      return;
    }
    if (suggestion && (e.key === "Tab" || (e.key === "Enter" && !e.shiftKey))) {
      e.preventDefault();
      complete(suggestion);
      return;
    }
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  }

  const groups = groupSteps(items);
  return (
    <section className="chat">
      <div
        className="chat-messages"
        ref={messages}
        onScroll={(e) => {
          const { scrollHeight, scrollTop, clientHeight } = e.currentTarget;
          // Only scrolling up lets go of the end: new words can also arrive between our own
          // scrolling and this event, which leaves the end far away with nobody reading.
          if (scrollHeight - scrollTop - clientHeight < NEAR_END) followEnd.current = true;
          else if (scrollTop < lastScrollTop.current) followEnd.current = false;
          lastScrollTop.current = scrollTop;
        }}
      >
        {loading && (
          <div role="status" className="chat-opening">
            <span className="spinner" aria-hidden="true" /> Opening…
          </div>
        )}
        {loadError && (
          <Problem
            message={`This session could not be opened. ${loadError}`}
            action={onReload && { label: "Try again", run: onReload }}
          />
        )}
        {ready && items.length === 0 && welcome?.(begin)}
        {groups.map((group, i) => {
          if (Array.isArray(group))
            return (
              <div key={i}>
                {running && i === groups.length - 1 ? (
                  <LiveSteps steps={group} />
                ) : (
                  <ToolSteps steps={group} />
                )}
                {onOpenSpec && drawingIsReady(groups, i, running) && <DrawingCard onOpen={onOpenSpec} />}
              </div>
            );
          const next = groups[i + 1];
          const isLast = !next && !running;
          if (group.role === "assistant") {
            const isDone = isLast || (!!next && !Array.isArray(next) && next.role === "user");
            return (
              <Answer
                key={i}
                text={group.text}
                actions={isDone}
                onAskAgain={isLast ? onAskAgain : undefined}
                onSave={onSaveAnswer}
                tookMs={isLast ? tookMs : undefined}
                check={isDone ? answerCheck(items, items.indexOf(group)) : undefined}
                onCheckDeeper={isLast ? onCheckDeeper : undefined}
              />
            );
          }
          if (group.role === "summarized")
            return (
              <p key={i} className="chat-summarized">
                Conversation shortened. The assistant goes on from a summary of what is above.
              </p>
            );
          if (group.role === "error")
            return (
              <Problem
                key={i}
                message={group.message}
                action={tryAgain(isLast && (group.unsent ? !!typedText.trim() && send : onAskAgain))}
              />
            );
          return (
            <div key={i} className="msg msg-user">
              {group.role === "user" && markTokens(group.text, known)}
            </div>
          );
        })}
        {running && <WorkingStatus items={items} startedAt={startedAt} />}
      </div>
      {notice && (
        <div role="status" className="chat-notice">
          <span className="spinner spinner-small" aria-hidden="true" /> {notice}
        </div>
      )}
      {question}
      <form className="composer" onSubmit={send}>
        {suggestions.length > 0 && (
          <div className="token-suggestions" role="listbox" aria-label="Commands and skills">
            {suggestions.map((o, n) => (
              <Fragment key={o.token}>
                {o.group !== suggestions[n - 1]?.group && (
                  <div className="token-group" aria-hidden="true">
                    {o.group}
                  </div>
                )}
                <div
                  role="option"
                  aria-selected={o.token === suggestion}
                  aria-label={o.token}
                  className="token-suggestion"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    complete(o.token);
                  }}
                >
                  <code>{o.token}</code>
                  <small>{o.detail}</small>
                </div>
              </Fragment>
            ))}
          </div>
        )}
        {attachments.length > 0 && (
          <div className="attachments" role="group" aria-label="Attached">
            {attachments.map((a) => (
              <span key={a.storedFile} className="attachment-chip">
                <span className="attachment-name">{a.name}</span>
                <small>{attachmentText(a)}</small>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={`Remove ${a.name}`}
                  onClick={() => setAttached((list) => list.filter((x) => x !== a))}
                >
                  ×
                </button>
              </span>
            ))}
          </div>
        )}
        {attachError && (
          <div role="alert" className="attachment-error">
            {attachError}
          </div>
        )}
        <div className="composer-input">
          {/* Behind the transparent textarea: the same text, with known tokens marked. */}
          <div className="composer-highlight" ref={highlight} aria-hidden="true">
            {markTokens(typedText, known)}
            {/* Keeps the height of a last empty line. */}
            {"\n"}
          </div>
          <textarea
            aria-label="Message"
            title="Enter to send · Shift+Enter for a new line"
            ref={input}
            placeholder={ready ? "Ask anything about Odoo…" : ""}
            rows={2}
            value={typedText}
            disabled={!ready}
            onChange={(e) => {
              setText(e.target.value);
              setPickedSuggestion(0);
            }}
            onKeyDown={onKeyDown}
            onScroll={(e) => {
              if (highlight.current) highlight.current.scrollTop = e.currentTarget.scrollTop;
            }}
          />
        </div>
        <div className="composer-bar">
          <div className="composer-chips">
            {onAttach && ready && (
              <button
                type="button"
                className="icon-btn attach-btn"
                aria-label="Attach a file"
                title="Attach a file"
                disabled={running || attaching}
                aria-busy={attaching || undefined}
                onClick={attach}
              >
                {attaching ? (
                  <span className="spinner spinner-small" aria-hidden="true" />
                ) : (
                  <svg viewBox="0 0 16 16" width="15" height="15" aria-hidden="true">
                    <path
                      d="M8 3v10M3 8h10"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.5"
                      strokeLinecap="round"
                    />
                  </svg>
                )}
              </button>
            )}
            {ready && composerExtras}
            {ready && onModeChange && <ModeMenu mode={mode} disabled={running} onChange={onModeChange} />}
          </div>
          <div className="composer-chips composer-chips-end">
            {models.length > 0 && (
              <ModelMenu
                models={models}
                selected={selectedModel}
                disabled={running || !ready}
                onChange={onModelChange}
                effort={effort}
                onEffortChange={onEffortChange}
                onLogin={onLogin}
              />
            )}
            {onCompact && ready && (
              <ContextCircle context={context} disabled={running} onCompact={onCompact} />
            )}
          </div>
          {running ? (
            <button
              type="button"
              className="send-btn send-btn-stop"
              aria-label="Stop"
              aria-busy="true"
              title="Stop"
              onClick={onStop}
            >
              <span className="stop-square" aria-hidden="true" />
            </button>
          ) : (
            <button
              type="submit"
              className="send-btn"
              aria-label="Send"
              title="Send"
              disabled={!ready || !typedText.trim()}
            >
              <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">
                <path
                  d="M12 19V5M5 12l7-7 7 7"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.4"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </button>
          )}
        </div>
      </form>
    </section>
  );
}

type ToolItem = Extract<ChatItem, { role: "tool" }>;

/** Consecutive tool steps become one group, shown as a single line. */
function groupSteps(items: ChatItem[]): (ChatItem | ToolItem[])[] {
  const out: (ChatItem | ToolItem[])[] = [];
  for (const item of items) {
    const last = out[out.length - 1];
    if (item.role === "tool" && Array.isArray(last)) last.push(item);
    else out.push(item.role === "tool" ? [item] : item);
  }
  return out;
}

/**
 * Whether the drawing made in this group of steps can be offered: only after the turn's
 * last drawing step, once the turn is over.
 */
function drawingIsReady(groups: (ChatItem | ToolItem[])[], index: number, running: boolean): boolean {
  const isDrawing = (group: ChatItem | ToolItem[]) => Array.isArray(group) && group.some(isFinishedDrawing);
  const later = groups.slice(index + 1);
  const nextTurn = later.findIndex((group) => !Array.isArray(group) && group.role === "user");
  if (nextTurn === -1 && running) return false;
  const restOfTurn = nextTurn === -1 ? later : later.slice(0, nextTurn);
  return isDrawing(groups[index]) && !restOfTurn.some(isDrawing);
}

/** One answer, and what can be done with it once it is complete. */
function Answer({
  text,
  actions,
  onAskAgain,
  onSave,
  tookMs,
  check,
  onCheckDeeper,
}: {
  text: string;
  actions: boolean;
  onAskAgain?: () => void;
  onSave?: (html: string) => Promise<unknown>;
  tookMs?: number;
  check?: AnswerCheck;
  onCheckDeeper?: () => void;
}) {
  const body = useRef<HTMLDivElement>(null);
  return (
    <div className="answer">
      <div ref={body} className="msg msg-assistant markdown">
        <Markdown text={text} />
      </div>
      {actions && (
        <AnswerActions
          text={text}
          html={() => body.current?.innerHTML ?? ""}
          onAskAgain={onAskAgain}
          onSave={onSave}
          tookMs={tookMs}
          check={check}
          onCheckDeeper={onCheckDeeper}
        />
      )}
    </div>
  );
}

interface ProblemAction {
  label: string;
  run: () => void;
}

function tryAgain(run: (() => void) | false | undefined): ProblemAction | undefined {
  return run ? { label: "Try again", run: () => run() } : undefined;
}

/** What went wrong, in the chat where it happened, and the way on. */
function Problem({ message, action }: { message: string; action?: ProblemAction }) {
  return (
    <div role="alert" className="msg-error">
      <Icon name="alert" />
      <span className="msg-error-text">{message}</span>
      {action && (
        <button type="button" className="btn btn-small" onClick={action.run}>
          {action.label}
        </button>
      )}
    </div>
  );
}

/** "2 pages · 5 items removed", or that a scan only gives its layout. */
function attachmentText(a: Attachment): string {
  const pages = `${a.pages} page${a.pages === 1 ? "" : "s"}`;
  if (a.scanned) return `${pages} · scan: layout only`;
  return a.removed ? `${pages} · ${a.removed} items removed` : pages;
}

/** "The drawing is ready", with the way to see it. */
function DrawingCard({ onOpen }: { onOpen: () => void }) {
  return (
    <div className="spec-card">
      <Icon name="shapes" />
      <span className="spec-card-text">The drawing is ready.</span>
      <button type="button" className="btn btn-small" onClick={onOpen}>
        Open drawing
      </button>
    </div>
  );
}

interface SlashOption {
  token: string;
  detail: string;
  group: "Commands" | "Skills" | "Odoo versions";
}

/** Names an Odoo version, also one that is not (or no longer) on this computer. */
const VERSION_TOKEN = /^\/version-(?:sh-|saas-)\d+\.\d$/;

/** The message with each known "/token" in a mark. */
function markTokens(text: string, known: Set<string>) {
  const parts = text.split(/((?<!\S)\/[\w-]+(?:\.[\w-]+)*)/);
  return parts.map((part, i) =>
    i % 2 === 1 && (known.has(part) || VERSION_TOKEN.test(part)) ? <mark key={i}>{part}</mark> : part,
  );
}

/** What "/…" can complete to: the commands, then skills, then version tokens. */
function slashOptions(
  typed: string,
  versions: string[],
  skills: { id: string; name: string; description: string }[],
): SlashOption[] {
  const word = typed.slice(1).toLowerCase();
  const commands: SlashOption[] = [
    { token: COMPACT, detail: "Shorten the conversation to a summary, to free room", group: "Commands" },
  ];
  const fromSkills: SlashOption[] = skills
    .filter((s) => s.id.startsWith(word) || s.name.toLowerCase().includes(word))
    .map((s) => ({ token: `/${s.id}`, detail: s.description || s.name, group: "Skills" }));
  const fromVersions: SlashOption[] = versionTokens(versions)
    .map((token) => ({ token, detail: describeVersion(token), group: "Odoo versions" as const }))
    // "/20" and "/online" find them too, not only "/version-…".
    .filter((o) => o.token.startsWith(typed) || o.detail.toLowerCase().includes(word));
  return [...commands.filter((c) => c.token.startsWith(typed)), ...fromSkills, ...fromVersions].filter(
    (o) => o.token !== typed,
  );
}
