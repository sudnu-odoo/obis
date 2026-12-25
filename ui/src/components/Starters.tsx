import { Icon, type IconName } from "./Icon";

interface Starter {
  icon: IconName;
  title: string;
  detail: string;
  /** The start of the message, naming the skill that does the job. */
  text: string;
}

/** Newest first, as the versions on this computer are listed. */
function starters(versions: string[]): Starter[] {
  const [newest = "19.0"] = versions;
  const oldest = versions.at(-1) ?? newest;
  const range = oldest === newest ? "" : ` between ${oldest} and ${newest}`;
  return [
    {
      icon: "help",
      title: "Ask about Odoo",
      detail: "How to do something, or a way around a limit",
      text: "/odoo-howto How do I ",
    },
    {
      icon: "compare",
      title: "Compare versions",
      detail: "What changed, and what it means for you",
      text: `/version-comparison What changed${range} in `,
    },
    {
      icon: "checklist",
      title: "Score requirements",
      detail: "Standard, configuration or development, line by line",
      text: "/gap-analysis Score these requirements: ",
    },
    {
      icon: "sheet",
      title: "RFP & GAP sheet",
      detail: "The team's spreadsheet, filled in from a client's request",
      text: "/rfp-gap Fill in the RFP & GAP sheet for ",
    },
    {
      icon: "shapes",
      title: "Draw a process",
      detail: "A flow anyone can read, on a whiteboard",
      text: "/process-map Draw how ",
    },
    {
      icon: "note",
      title: "Write a spec",
      detail: "Annotated Odoo screens for the developers",
      text: "/dev-spec ",
    },
  ];
}

/** What Obis is for, as ways to begin: each one starts the message in the box below. */
export default function Starters({
  versions,
  onBegin,
}: {
  versions: string[];
  onBegin: (text: string) => void;
}) {
  return (
    <div className="starters">
      <h2>What do you need?</h2>
      <p className="starters-lead">Type your question below, or start with one of these.</p>
      <ul>
        {starters(versions).map((s) => (
          <li key={s.title}>
            <button type="button" className="starter" onClick={() => onBegin(s.text)}>
              <Icon name={s.icon} size={18} />
              <span>
                <strong>{s.title}</strong>
                <small>{s.detail}</small>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
