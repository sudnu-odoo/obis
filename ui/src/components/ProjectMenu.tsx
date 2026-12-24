import { usePopover } from "../app/usePopover";
import { Icon } from "./Icon";

/** Who a new session is for: its project's files, instructions and databases come with it. */
export default function ProjectMenu({
  projects,
  selected,
  onChange,
  onCreate,
}: {
  projects: string[];
  /** "" = no project. */
  selected: string;
  onChange: (project: string) => void;
  onCreate: () => void;
}) {
  const { open, toggle, close, root } = usePopover();
  const choices = ["", ...projects];
  return (
    <div className="model-menu" ref={root}>
      <button
        type="button"
        className="model-chip"
        aria-label={`Project: ${selected || "No project"}`}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={toggle}
      >
        <Icon name="user" size={14} />
        <span className="chip-label">{selected || "No project"}</span>
        <Icon name="chevron" size={12} />
      </button>
      {open && (
        <div className="menu menu-up project-menu" role="menu" aria-label="Project">
          {choices.map((name) => (
            <button
              key={name}
              type="button"
              role="menuitemradio"
              aria-checked={name === selected}
              className="menu-item"
              onClick={() => {
                close();
                onChange(name);
              }}
            >
              <span className="menu-item-name">{name || "No project"}</span>
              {name === selected && (
                <span className="menu-check" aria-hidden="true">
                  <Icon name="check" size={14} />
                </span>
              )}
            </button>
          ))}
          <div className="menu-group menu-group-last">
            <button
              type="button"
              role="menuitem"
              className="menu-item"
              onClick={() => {
                close();
                onCreate();
              }}
            >
              New project…
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
