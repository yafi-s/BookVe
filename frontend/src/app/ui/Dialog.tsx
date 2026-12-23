import { useEffect, useRef, type ReactNode } from 'react';

/** Native modal dialog: the browser supplies the focus trap, Escape and the inert background. */
export function Dialog({ labelledBy, onClose, children }: { labelledBy: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    const opener = document.activeElement;
    dialog?.showModal();
    // Start at the title, not on whichever control happens to be first.
    dialog?.querySelector<HTMLElement>('h2')?.focus({ preventScroll: true });
    return () => {
      dialog?.close();
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, []);

  return (
    // The click handler only adds "click outside to close"; Escape and the Close button do the same.
    // eslint-disable-next-line jsx-a11y/click-events-have-key-events, jsx-a11y/no-noninteractive-element-interactions
    <dialog
      ref={ref}
      className="dialog"
      aria-labelledby={labelledBy}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => e.target === ref.current && onClose()}
    >
      <div className="dialog-body">
        {children}
        <button type="button" className="button quiet dialog-close" onClick={onClose}>
          Close
        </button>
      </div>
    </dialog>
  );
}
