'use client';

import { useState } from 'react';

import { ApiError, api } from '@/lib/api';
import { codeStep, feesCopy, type CodeAnswer, type CodeContext } from '@/lib/fees';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';

/**
 * "Have a code?": check first, then use. Every answer is the API's own sentence, so the web
 * and the phone app say the same. Only who may manage billing sees it, as in the API.
 */
export function CodeField({ context, onUsed, label }: { context: CodeContext; onUsed: () => void; label?: string }) {
  const { locale } = useSession();
  const { can } = useShop();
  const c = feesCopy[locale];
  const [code, setCode] = useState('');
  const [answer, setAnswer] = useState<CodeAnswer | null>(null);
  const [used, setUsed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  if (!can('billing.manage')) return null;
  const step = codeStep(answer, used);

  async function send(what: 'check' | 'apply') {
    setBusy(true);
    setFailed(null);
    try {
      const got = await api.post<CodeAnswer>(`/promotions/code/${what}`, { code: code.trim(), context });
      setAnswer(got);
      if (what === 'apply' && got.valid) {
        setUsed(true);
        onUsed();
      }
    } catch (caught) {
      setAnswer(null);
      setFailed(caught instanceof ApiError ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="field" data-testid="code-field">
      <summary className="linkbtn">{label ?? c.haveCode}</summary>
      {/* Not a form: the field also sits inside the sponsored offer's form. */}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 6 }}>
        <input
          className="input"
          value={code}
          maxLength={32}
          autoCapitalize="characters"
          spellCheck={false}
          aria-label={c.codeLabel}
          style={{ maxWidth: 180 }}
          onChange={(event) => {
            setCode(event.target.value);
            setAnswer(null);
            setUsed(false);
          }}
          onKeyDown={(event) => {
            if (event.key !== 'Enter') return;
            event.preventDefault();
            if (!busy && code.trim()) void send('check');
          }}
        />
        {step === 'offer' ? (
          <button type="button" className="btn btn--primary btn--sm" disabled={busy} onClick={() => void send('apply')} data-testid="code-use">
            {c.use}
          </button>
        ) : step === 'done' ? null : (
          <button type="button" className="btn btn--sm" disabled={busy || !code.trim()} onClick={() => void send('check')} data-testid="code-check">
            {c.check}
          </button>
        )}
      </div>
      {answer ? (
        <p className={step === 'bad' ? 'field__error' : 'card__hint'} role="status" data-testid="code-answer">
          {locale === 'bn' ? answer.message_bn : answer.message_en}
          {step === 'done' ? ` ${answer.result === 'APPLIED' ? c.applied : context.place === 'PACK' ? c.savedPack : c.saved}` : ''}
        </p>
      ) : null}
      {failed ? (
        <p className="field__error" role="alert">
          {failed}
        </p>
      ) : null}
    </details>
  );
}
