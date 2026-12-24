import { appsText } from "../lib/odooApps";
import type { DatabaseInfo } from "../lib/types";
import { useState } from "react";
import type { Access } from "../lib/bindings/Access";
import { usePopover } from "../app/usePopover";
import { Icon, type IconName } from "./Icon";

export interface OdooMenuProps {
  databases: DatabaseInfo[];
  /** The session's database; null = Auto. */
  selected: string | null;
  disabled?: boolean;
  onChange: (name: string | null) => void;
  /** Manage the custom modules and Studio export of the chosen database. */
  onCustomize?: () => void;
  onCreate?: () => void;
  creating?: boolean;
  /** Open the chosen database in the browser, starting it when needed. */
  onOpen?: () => void;
  opening?: boolean;
  onStop?: () => void;
  /** Delete the chosen database, after the person confirms. */
  onDelete?: () => void;
  /** Other sessions using the chosen database: it cannot be deleted from here. */
  usedElsewhere?: number;
  /** What the AI may do on the database; its Odoo tools enforce it. */
  access?: Access;
  onAccessChange?: (access: Access) => void;
}

const SHOWN = 5;

const ACCESS: { value: Access; title: string; detail: string; icon: IconName }[] = [
  {
    value: "readOnly",
    title: "Read only",
    detail: "Looks at screens and never changes the database.",
    icon: "eye",
  },
  {
    value: "askFirst",
    title: "Ask first",
    detail: "Installs the apps it needs, and asks before it makes or changes records.",
    icon: "hand",
  },
  {
    value: "auto",
    title: "Auto",
    detail: "May make sample records for its screens, and asks before it deletes anything.",
    icon: "shieldCheck",
  },
];

const DbIcon = () => (
  <svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true">
    <ellipse cx="8" cy="3.5" rx="5.5" ry="2" fill="none" stroke="currentColor" strokeWidth="1.3" />
    <path
      d="M2.5 3.5v9c0 1.1 2.5 2 5.5 2s5.5-.9 5.5-2v-9M2.5 8c0 1.1 2.5 2 5.5 2s5.5-.9 5.5-2"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.3"
    />
  </svg>
);

export default function OdooMenu({
  databases,
  selected,
  disabled,
  onChange,
  onCustomize,
  onCreate,
  creating = false,
  onOpen,
  opening = false,
  onStop,
  onDelete,
  usedElsewhere = 0,
  access = "auto",
  onAccessChange,
}: OdooMenuProps) {
  const { open, setOpen, root } = usePopover();
  const allowed = ACCESS.find((m) => m.value === access) ?? ACCESS[0];

  const current = databases.find((d) => d.name === selected);
  const label = creating
    ? "Creating database…"
    : current
      ? `${current.label} · ${current.version.replace(/^saas-/, "")}`
      : selected
        ? "Deleted database"
        : "No database";
  const pick = (name: string | null) => {
    setOpen(false);
    if (name !== selected) onChange(name);
  };
  const [query, setQuery] = useState("");
  const [all, setAll] = useState(false);
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const found = [...databases]
    .sort((a, b) => b.lastUsed - a.lastUsed)
    .filter((d) => {
      const text = `${d.label} ${d.name} ${d.version} ${appsText(d.modules)}`.toLowerCase();
      return words.every((w) => text.includes(w));
    });
  // Searching shows every match; otherwise the five most recent, and the chosen one.
  const shown = all || words.length ? found : found.filter((d, i) => i < SHOWN || d.name === selected);
  const hidden = found.length - shown.length;

  return (
    <div className="model-menu db-chip-group" ref={root}>
      <button
        type="button"
        className="model-chip"
        aria-label={`Odoo: ${label}`}
        title={`The Odoo this session works on · ${allowed.title}`}
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={disabled || creating}
        onClick={() => {
          if (!open) {
            setQuery("");
            setAll(false);
          }
          setOpen((o) => !o);
        }}
      >
        {creating ? <span className="spinner spinner-small" aria-hidden="true" /> : <DbIcon />}
        <span className="chip-label">{label}</span>
        {current && !creating && (
          <span className="db-chip-state" data-running={current.running || undefined}>
            <span className="database-dot" data-running={current.running ? "true" : undefined} />
            {opening ? "starting" : current.running ? "running" : "stopped"}
          </span>
        )}
        <Icon name="chevron" size={12} />
      </button>
      {open && (
        <div className="menu menu-up db-menu" role="menu" aria-label="Odoo">
          <div role="group" className="menu-group">
            <Choice
              checked={!selected}
              onPick={() => pick(null)}
              title="No database"
              detail="Obis makes one when it needs Odoo screens"
            />
          </div>
          {current && (onOpen || onStop || onDelete) && (
            <div role="group" aria-label={current.label} className="menu-group">
              {onOpen && (
                <MenuAction
                  text={current.running ? "Open in browser" : "Start and open in browser"}
                  onRun={() => {
                    setOpen(false);
                    onOpen();
                  }}
                />
              )}
              {onStop && current.running && (
                <MenuAction
                  text="Stop"
                  onRun={() => {
                    setOpen(false);
                    onStop();
                  }}
                />
              )}
              {onDelete && (
                <MenuAction
                  text="Delete database…"
                  danger
                  disabledReason={
                    usedElsewhere
                      ? `${usedElsewhere} other session${usedElsewhere > 1 ? "s use" : " uses"} it`
                      : undefined
                  }
                  onRun={() => {
                    setOpen(false);
                    onDelete();
                  }}
                />
              )}
            </div>
          )}
          {databases.length > 0 && (
            <div role="group" aria-label="Your databases" className="menu-group db-choices">
              <div className="menu-head" aria-hidden="true">
                Your databases
              </div>
              <label className="menu-find">
                <Icon name="search" size={14} />
                <input
                  autoFocus
                  aria-label="Search databases"
                  placeholder="Find a database"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && found[0]) pick(found[0].name);
                  }}
                />
              </label>
              <div className="menu-scroll">
                {shown.map((d) => (
                  <Choice
                    key={d.name}
                    checked={d.name === selected}
                    onPick={() => pick(d.name)}
                    title={d.label}
                    detail={`Odoo ${d.version.replace(/^saas-/, "")}${d.enterprise ? " Enterprise" : ""}`}
                  />
                ))}
                {words.length > 0 && found.length === 0 && <p className="menu-empty">No database matches.</p>}
              </div>
              {hidden > 0 && (
                <button type="button" className="menu-item menu-link" onClick={() => setAll(true)}>
                  Show all ({databases.length})
                </button>
              )}
            </div>
          )}
          <div className="menu-group">
            {onCreate && (
              <button
                type="button"
                role="menuitem"
                className="menu-item menu-link"
                onClick={() => {
                  setOpen(false);
                  onCreate();
                }}
              >
                New database…
              </button>
            )}
            {onCustomize && current && (
              <button
                type="button"
                role="menuitem"
                className="menu-item menu-link"
                onClick={() => {
                  setOpen(false);
                  onCustomize();
                }}
              >
                Custom modules and Studio…
              </button>
            )}
          </div>
          {onAccessChange && (
            <div role="group" aria-label="What Obis may do" className="menu-group">
              <div className="menu-head" aria-hidden="true">
                What Obis may do
              </div>
              <div className="menu-segments">
                {ACCESS.map((m) => (
                  <button
                    key={m.value}
                    type="button"
                    role="menuitemradio"
                    aria-checked={m.value === access}
                    className="menu-segment"
                    onClick={() => m.value !== access && onAccessChange(m.value)}
                  >
                    <Icon name={m.icon} size={14} /> {m.title}
                  </button>
                ))}
              </div>
              <p className="menu-explain">{allowed.detail}</p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function Choice({
  checked,
  onPick,
  title,
  detail,
}: {
  checked: boolean;
  onPick: () => void;
  title: string;
  detail: string;
}) {
  return (
    <div
      role="menuitemradio"
      aria-checked={checked}
      aria-label={title}
      tabIndex={0}
      className="menu-item menu-item-2line"
      onClick={onPick}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onPick();
        }
      }}
    >
      <span className="menu-item-text">
        <span>{title}</span>
        <small>{detail}</small>
      </span>
      {checked && (
        <span className="menu-check" aria-hidden="true">
          ✓
        </span>
      )}
    </div>
  );
}

function MenuAction({
  text,
  danger,
  disabledReason,
  onRun,
}: {
  text: string;
  danger?: boolean;
  /** Why it cannot run now; shown and announced instead of running. */
  disabledReason?: string;
  onRun: () => void;
}) {
  return (
    <button
      type="button"
      role="menuitem"
      className={"menu-item menu-link" + (danger ? " menu-danger" : "")}
      aria-disabled={disabledReason ? true : undefined}
      title={disabledReason}
      onClick={() => !disabledReason && onRun()}
    >
      {text}
      {disabledReason && <small className="menu-note">{disabledReason}</small>}
    </button>
  );
}
