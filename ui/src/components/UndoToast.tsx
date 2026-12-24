import { useEffect } from "react";

const SHOWN_MS = 10_000;

/** "Deleted …" with a way back, for a few seconds. */
export default function UndoToast({
  title,
  onUndo,
  onClose,
}: {
  title: string;
  onUndo: () => void;
  onClose: () => void;
}) {
  useEffect(() => {
    const t = setTimeout(onClose, SHOWN_MS);
    return () => clearTimeout(t);
  }, [onClose]);
  return (
    <div className="toast" role="status">
      <span className="toast-text">Deleted “{title}”</span>
      <button type="button" className="toast-action" onClick={onUndo}>
        Undo
      </button>
      <button type="button" className="icon-btn" aria-label="Dismiss" onClick={onClose}>
        ×
      </button>
    </div>
  );
}
