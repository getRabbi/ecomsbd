'use client';

import { useState, type ReactNode } from 'react';

import { Field, Problem, problem } from './AdminConsole';

/**
 * One admin action that needs a written reason: a button that opens the reason and a second
 * button in place (never a browser dialog). `run` gets the reason; what it throws is shown.
 */
export function ReasonAction({
  label,
  reasonLabel = 'Reason, 8 letters or more (audited)',
  least = 8,
  most = 400,
  warn,
  tick,
  primary = false,
  testId,
  run,
}: {
  label: string;
  reasonLabel?: string;
  /** The fewest letters; 0 makes the text optional. */
  least?: number;
  /** The most letters the API takes. */
  most?: number;
  /** What happens when it is done, before it is done. */
  warn?: ReactNode;
  /** Something the person must confirm they checked. */
  tick?: string;
  primary?: boolean;
  testId: string;
  run: (reason: string) => Promise<unknown>;
}) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState('');
  const [ticked, setTicked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  async function go() {
    setBusy(true);
    setFailed(null);
    try {
      await run(reason.trim());
      setOpen(false);
      setReason('');
      setTicked(false);
    } catch (caught) {
      setFailed(problem(caught));
    } finally {
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <button type="button" className={`btn btn--sm${primary ? ' btn--primary' : ''}`} onClick={() => setOpen(true)} data-testid={testId}>
        {label}
      </button>
    );
  }
  return (
    <div className="admin__ask">
      {warn ? <p className="admin__effect">{warn}</p> : null}
      <Field label={reasonLabel}>
        <input className="input" autoFocus value={reason} maxLength={most} autoComplete="off" onChange={(event) => setReason(event.target.value)} data-testid={`${testId}-reason`} />
      </Field>
      {tick ? (
        <label className="choice">
          <input type="checkbox" checked={ticked} onChange={(event) => setTicked(event.target.checked)} data-testid={`${testId}-tick`} /> {tick}
        </label>
      ) : null}
      <div className="admin__row">
        <button type="button" className="btn btn--primary btn--sm" disabled={busy || reason.trim().length < least || (tick !== undefined && !ticked)} onClick={() => void go()} data-testid={`${testId}-go`}>
          {label}
        </button>
        <button type="button" className="btn btn--ghost btn--sm" disabled={busy} onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
      <Problem text={failed} />
    </div>
  );
}
