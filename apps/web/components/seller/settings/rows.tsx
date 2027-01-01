'use client';

import { useState, type ReactNode } from 'react';

import { api } from '@/lib/api';
import { errorMessage } from '@/lib/orders';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** One setting: its name, what it does, and the control at the right. */
export function SetRow({ title, hint, children, below, testId }: { title: string; hint?: ReactNode; children?: ReactNode; /** Opens under the row (a field the choice needs). */ below?: ReactNode; testId?: string }) {
  return (
    <div className="sl-set" data-testid={testId}>
      <span>
        <b>{title}</b>
        {hint ? <small>{hint}</small> : null}
      </span>
      {children}
      {below ? <div className="sl-set__below">{below}</div> : null}
    </div>
  );
}

export function Toggle({ on, label, disabled, onChange, testId }: { on: boolean; label: string; disabled?: boolean; onChange: (on: boolean) => void; testId?: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} className="sl-toggle" disabled={disabled} onClick={() => onChange(!on)} data-testid={testId}>
      <span />
    </button>
  );
}

/**
 * Settings that save the moment they change: the new value shows at once; if the server
 * refuses, the old one comes back and the reason is said.
 */
export function useSaved<T extends object>(path: string | null) {
  const { t } = useSession();
  const answer = useApi<T>(path);
  const [ours, setOurs] = useState<Partial<T>>({});
  const [note, setNote] = useState<{ good: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const data = answer.data ? { ...answer.data, ...ours } : null;

  /** `shown`: what the page shows meanwhile, when it is not what is sent. */
  async function change(body: Partial<T> & Record<string, unknown>, shown: Partial<T> = body): Promise<boolean> {
    if (!path) return false;
    const before = ours;
    setOurs({ ...ours, ...shown });
    setBusy(true);
    setNote(null);
    try {
      await api.patch(path, body);
      setNote({ good: true, text: t('s.set.saved') });
      return true;
    } catch (caught) {
      setOurs(before);
      setNote({ good: false, text: errorMessage(caught) });
      return false;
    } finally {
      setBusy(false);
    }
  }
  const said = note ? (
    <p className={note.good ? 'sf-soft sl-set__said' : 'sf-bad sl-set__said'} role={note.good ? 'status' : 'alert'}>
      {note.text}
    </p>
  ) : null;
  return { data, error: answer.data ? null : answer.error, reload: answer.reload, change, busy, said };
}

/** A line of text with its own Save, shown once it differs from what is saved. */
export function SetText({ value, label, onSave, suffix, disabled, check, ...input }: { value: string; label: string; onSave: (value: string) => Promise<boolean>; suffix?: string; disabled?: boolean; check?: (value: string) => boolean } & Omit<React.InputHTMLAttributes<HTMLInputElement>, 'value' | 'onChange'>) {
  const { t } = useSession();
  const [draft, setDraft] = useState<string | null>(null);
  const shown = draft ?? value;
  const ok = draft !== null && draft.trim() !== value && (check ? check(draft) : draft.trim() !== '');
  return (
    <form
      className="sl-settext"
      onSubmit={(event) => {
        event.preventDefault();
        if (ok) void onSave(shown.trim()).then((saved) => (saved ? setDraft(null) : undefined));
      }}
    >
      <span className="sl-settext__box">
        <input {...input} className="sf-input" aria-label={label} disabled={disabled} value={shown} onChange={(event) => setDraft(event.target.value)} />
        {suffix ? <i>{suffix}</i> : null}
      </span>
      {draft !== null && draft.trim() !== value ? (
        <button type="submit" className="sf-btn sf-btn--main" disabled={!ok || disabled}>
          {t('s.shop.save')}
        </button>
      ) : null}
    </form>
  );
}
