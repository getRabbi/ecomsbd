'use client';

import { useState } from 'react';

import { useKit } from './runtime';

/**
 * P6: money leaving a seller (paying a creator's statement). Full: the kit's
 * slide-to-confirm; lite: a two-step button (press, then confirm), so a stray tap
 * never pays.
 */
export function SlideToConfirm({ label, confirmLabel, pendingLabel, successLabel, onConfirm, disabled, testId }: { label: string; confirmLabel: string; pendingLabel: string; successLabel: string; onConfirm: () => Promise<unknown>; disabled?: boolean; testId?: string }) {
  const kit = useKit();
  const [armed, setArmed] = useState(false);
  const [state, setState] = useState<'idle' | 'pending' | 'done'>('idle');

  if (kit) {
    return (
      <div className="slideconfirm" data-glass-host="" data-testid={testId}>
        <kit.GlassSlideToConfirm onConfirm={onConfirm} pendingLabel={pendingLabel} successLabel={successLabel} disabled={disabled} size="md">
          {label}
        </kit.GlassSlideToConfirm>
      </div>
    );
  }

  async function confirm() {
    setState('pending');
    try {
      await onConfirm();
      setState('done');
    } catch {
      setState('idle');
      setArmed(false);
    }
  }

  if (state !== 'idle') {
    return (
      <button type="button" className="btn btn--primary" disabled data-testid={testId}>
        {state === 'pending' ? pendingLabel : successLabel}
      </button>
    );
  }
  return armed ? (
    <span className="chiprow" data-testid={testId}>
      <button type="button" className="btn" onClick={() => setArmed(false)}>
        ✕
      </button>
      <button type="button" className="btn btn--primary" onClick={() => void confirm()} autoFocus>
        {confirmLabel}
      </button>
    </span>
  ) : (
    <button type="button" className="btn btn--primary" disabled={disabled} onClick={() => setArmed(true)} data-testid={testId}>
      {label}
    </button>
  );
}
