'use client';

import { useEffect, useRef, useSyncExternalStore } from 'react';

import { useSession } from '@/lib/session';

/**
 * P6: the 9 `window.confirm()` calls become one Confirm, written the kit's way: the
 * title says what happens, Cancel first, the main action last. `confirmAction()`
 * resolves true or false; the one `<ConfirmHost />` in the workspace layout draws
 * it as a native modal `<dialog>` with the L1 glass look (focus trap, Escape).
 */
export interface ConfirmRequest {
  title: string;
  body?: string;
  action: string;
  danger?: boolean;
}

type Pending = ConfirmRequest & { resolve: (ok: boolean) => void };

let current: Pending | null = null;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

export function confirmAction(request: ConfirmRequest): Promise<boolean> {
  current?.resolve(false);
  return new Promise((resolve) => {
    current = { ...request, resolve };
    emit();
  });
}

function settle(ok: boolean) {
  const pending = current;
  current = null;
  emit();
  pending?.resolve(ok);
}

export function ConfirmHost() {
  const { t } = useSession();
  const request = useSyncExternalStore(
    (l) => (listeners.add(l), () => listeners.delete(l)),
    () => current,
    () => null,
  );
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (request && !dialog.open) dialog.showModal();
    if (!request && dialog.open) dialog.close();
  }, [request]);

  return (
    <dialog ref={ref} className="confirm" aria-labelledby="confirm-title" onCancel={(event) => { event.preventDefault(); settle(false); }} data-testid="confirm">
      {request ? (
        <form method="dialog" className="confirm__body" onSubmit={(event) => { event.preventDefault(); settle(true); }}>
          <h2 id="confirm-title" className="confirm__title">
            {request.title}
          </h2>
          {request.body ? <p className="card__hint">{request.body}</p> : null}
          <div className="confirm__actions">
            <button type="button" className="btn" onClick={() => settle(false)} data-testid="confirm-cancel">
              {t('common.cancel')}
            </button>
            <button type="submit" className={`btn ${request.danger ? 'btn--danger' : 'btn--primary'}`} autoFocus data-testid="confirm-ok">
              {request.action}
            </button>
          </div>
        </form>
      ) : null}
    </dialog>
  );
}
