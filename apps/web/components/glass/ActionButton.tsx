'use client';

import { useState, type ReactNode } from 'react';

import { useKit } from './runtime';

/**
 * P6: the one main action of a screen, with its real promise ("Invite", "Hire",
 * "Take this deal"). Lite: a primary pill that says pending and done; full: the
 * kit's GlassActionButton. `sweep` runs `change` inside the kit's one sweep.
 */
export function ActionButton({
  children,
  onAction,
  pendingLabel,
  successLabel,
  done = false,
  disabled = false,
  sweep,
  testId,
}: {
  children: ReactNode;
  onAction: () => Promise<unknown> | unknown;
  pendingLabel: string;
  successLabel: string;
  done?: boolean;
  disabled?: boolean;
  sweep?: () => unknown;
  testId?: string;
}) {
  const kit = useKit();
  const [state, setState] = useState<'idle' | 'pending' | 'done'>('idle');
  const shown = done ? 'done' : state;

  if (kit && !disabled && !done) {
    return (
      <span data-glass-host="" data-testid={testId}>
        <kit.GlassActionButton
          onAction={onAction}
          pendingLabel={pendingLabel}
          successLabel={successLabel}
          material="tinted"
          className="bg-[var(--brand)] text-[var(--ink)]"
          sweep={sweep ? { change: sweep } : undefined}
        >
          {children}
        </kit.GlassActionButton>
      </span>
    );
  }

  async function run() {
    setState('pending');
    try {
      await onAction();
      setState('done');
      sweep?.();
    } catch {
      setState('idle');
    }
  }

  return (
    <button type="button" className="btn btn--primary" disabled={disabled || shown !== 'idle'} onClick={() => void run()} data-testid={testId} data-state={shown}>
      {shown === 'pending' ? pendingLabel : shown === 'done' ? successLabel : children}
    </button>
  );
}
