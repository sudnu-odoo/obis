import type { Pages } from "../app/useFittedPages";
import { Icon } from "./Icon";

/** Like Odoo's: which items are shown, and the way to the previous and next ones. */
export default function Pager<T>({ label, pages }: { label: string; pages: Pages<T> }) {
  if (pages.total === 0) return null;
  return (
    <nav className="database-pager" aria-label={label}>
      <span>
        {pages.start + 1}–{pages.start + pages.shown.length} / {pages.total}
      </span>
      <button
        type="button"
        className="pager-btn"
        aria-label="Previous"
        disabled={!pages.previous}
        onClick={() => pages.previous?.()}
      >
        <Icon name="chevron" size={16} />
      </button>
      <button
        type="button"
        className="pager-btn"
        aria-label="Next"
        disabled={!pages.next}
        onClick={() => pages.next?.()}
      >
        <Icon name="chevron" size={16} />
      </button>
    </nav>
  );
}
