import { useState, type CSSProperties } from "react";
import { usePopover } from "../app/usePopover";

export default function VersionPicker({
  versions,
  value,
  onChange,
}: {
  versions: string[];
  value: string;
  onChange: (version: string) => void;
}) {
  const { open, setOpen, root } = usePopover();
  // Fixed to the window so a scrolling settings page never clips the list.
  const [place, setPlace] = useState<CSSProperties>({});
  const [query, setQuery] = useState("");
  const shown = versions.filter((v) => v.toLowerCase().includes(query.trim().toLowerCase()));
  const choose = (v: string) => {
    onChange(v);
    setOpen(false);
    setQuery("");
  };

  function toggle() {
    const box = root.current?.getBoundingClientRect();
    if (box) {
      const below = window.innerHeight - box.bottom;
      const up = below < 350 && box.top > below;
      setPlace({
        right: window.innerWidth - box.right,
        ...(up ? { bottom: window.innerHeight - box.top + 4 } : { top: box.bottom + 4 }),
      });
    }
    setOpen((o) => !o);
  }

  return (
    <div className="version-picker" ref={root}>
      <button
        type="button"
        className="btn btn-small version-picker-button"
        aria-label={`Version to add: ${value ? value : "none chosen"}`}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={toggle}
      >
        {value ? value : "Choose…"}
        <svg viewBox="0 0 12 12" width="10" height="10" aria-hidden="true">
          <path d="M3 4.5 6 7.5 9 4.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
        </svg>
      </button>
      {open && (
        <div className="menu version-list" style={place}>
          <input
            className="version-search"
            type="search"
            placeholder="Search, e.g. saas-19 or 18.0"
            aria-label="Search versions"
            value={query}
            autoFocus
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && shown.length) {
                e.preventDefault();
                choose(shown[0]);
              }
            }}
          />
          <ul role="listbox" aria-label="Versions Odoo publishes">
            {shown.map((v) => (
              <li
                key={v}
                role="option"
                aria-selected={v === value}
                className="menu-item"
                tabIndex={0}
                onClick={() => choose(v)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    choose(v);
                  }
                }}
              >
                {v}
              </li>
            ))}
            {!shown.length && <li className="menu-item version-none">No version matches</li>}
          </ul>
        </div>
      )}
    </div>
  );
}
