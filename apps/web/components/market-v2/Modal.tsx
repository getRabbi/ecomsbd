'use client';

import { useLayoutEffect, useRef, type KeyboardEvent, type ReactNode } from 'react';

/**
 * A native `<dialog>`: the browser keeps the focus inside, closes it on Escape and gives the
 * focus back to what opened it. Drawn in place (not in a portal), so it has the colours of
 * the side it is opened from. The page behind stands still (`market-v2.css`).
 */
export function Modal({
  label,
  className = '',
  onClose,
  onKeyDown,
  children,
}: {
  label: string;
  className?: string;
  onClose: () => void;
  onKeyDown?: (event: KeyboardEvent<HTMLDialogElement>) => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement | null>(null);
  useLayoutEffect(() => {
    const node = ref.current;
    if (node && !node.open) node.showModal();
    // Without this the browser takes the first button, which may be one only a mouse uses.
    node?.querySelector<HTMLElement>('[data-focus]')?.focus();
    // Closed before React takes it out of the page: only then does the focus go back.
    return () => node?.close();
  }, []);

  return (
    <dialog
      ref={ref}
      className={`mv-modal ${className}`}
      aria-label={label}
      onKeyDown={onKeyDown}
      onCancel={(event) => {
        if (event.target !== event.currentTarget) return;
        event.preventDefault();
        onClose();
      }}
      // The browser may close it without asking (a second Escape); an open one was only re-mounted.
      onClose={(event) => {
        if (event.target === event.currentTarget && !event.currentTarget.open) onClose();
      }}
      // The dark part around the content.
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      {children}
    </dialog>
  );
}
