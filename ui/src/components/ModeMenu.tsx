import { usePopover } from "../app/usePopover";
import type { Mode } from "../lib/bindings/Mode";
import { Icon } from "./Icon";

const MODES: { value: Mode; title: string; detail: string }[] = [
  {
    value: "auto",
    title: "Auto",
    detail: "Chooses Balanced or Deeper for each question, and says why",
  },
  {
    value: "balanced",
    title: "Balanced",
    detail: "The answer, the steps and what to know before you do it",
  },
  {
    value: "deeper",
    title: "Deeper",
    detail: "Also questions the request and looks for cases that break it. Takes longer",
  },
];

/** How far Obis checks its answers on how Odoo works. */
export default function ModeMenu({
  mode,
  disabled,
  onChange,
}: {
  mode: Mode;
  disabled?: boolean;
  onChange: (mode: Mode) => void;
}) {
  const { open, setOpen, root } = usePopover();
  const current = MODES.find((m) => m.value === mode) ?? MODES[0];
  const pick = (value: Mode) => {
    setOpen(false);
    if (value !== mode) onChange(value);
  };
  return (
    <div className="model-menu" ref={root}>
      <button
        type="button"
        className="model-chip"
        aria-label={`Checking: ${current.title}`}
        title={current.detail}
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={disabled}
        onClick={() => setOpen((o) => !o)}
      >
        <Icon name="shieldCheck" size={14} />
        <span className="chip-label">{current.title}</span>
        <Icon name="chevron" size={12} />
      </button>
      {open && (
        <div className="menu menu-up mode-menu" role="menu" aria-label="How far to check">
          <div className="menu-head" aria-hidden="true">
            How far to check
          </div>
          {MODES.map((m) => (
            <button
              key={m.value}
              type="button"
              role="menuitemradio"
              aria-checked={m.value === mode}
              aria-label={m.title}
              className="menu-item menu-item-2line"
              onClick={() => pick(m.value)}
            >
              <span className="menu-item-text">
                <span>{m.title}</span>
                <small>{m.detail}</small>
              </span>
              {m.value === mode && (
                <span className="menu-check" aria-hidden="true">
                  ✓
                </span>
              )}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
