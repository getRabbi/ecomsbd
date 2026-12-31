'use client';

import '@/lib/studio-final-register';
import './studio.css';
import Link from 'next/link';
import { useId, useRef, useState, type FormEvent, type ReactNode } from 'react';

import { PageHeader } from '@/components/shell';
import { ErrorState } from '@/components/ui';
import { api, ApiError } from '@/lib/api';
import type { CreatorProfileView } from '@/lib/market';
import type { ReceiveMethod } from '@/lib/market-money';
import { EMPTY_PAY, PAY_KINDS, payBody, payProblems, sameName, type PayField, type PayForm, type PayKind } from '@/lib/payout-form';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';
import { methodText } from '@/lib/withdraw';

import { Holding, Panel, Pill, useSums } from './parts';
import { MethodMark } from './WithdrawPanel';

const PATH = '/market/creator/receive-method';

/**
 * Where the creator's money goes (`Settings › Payout method`). The API keeps the number
 * encrypted and answers with dots; a changed number waits and the creator is told, so there
 * is time to stop someone else. The name is compared here only to say so: nothing is refused
 * for it, staff look before they send.
 */
export function PayoutMethod() {
  const { t, locale, dayYear } = useSums();
  const { me } = useShop();
  const method = useApi<ReceiveMethod>(PATH);
  const profile = useApi<CreatorProfileView>('/market/creator/profile');
  const escrow = me?.market_escrow === true;
  const now = method.data;
  const label = now?.set ? methodText(now.masked, locale) : null;
  return (
    <>
      <PageHeader title={t('pm.title')} subtitle={t(escrow ? 'pm.sub' : 'pm.subDue')} />
      <div className="content sf-page" data-testid="payout-method">
        <Link className="sf-link sf-back" href="/studio/settings">
          ← {t('nav.settings')}
        </Link>
        {method.error && !now ? <ErrorState error={method.error} onRetry={method.reload} /> : null}
        {!now && !method.error ? <Holding height={420} /> : null}
        {now ? (
          <>
            <section className="sf-card sf-method" data-testid="payout-now">
              <MethodMark method={label ? now.masked : null} />
              <span className="sf-grow">
                <b>{label ? t('pm.now', { method: label }) : t('pm.none')}</b>
                {now.changed_at ? <span className="sf-soft">{t('pm.changed', { date: dayYear(now.changed_at) })}</span> : label ? null : <span className="sf-soft">{t('pm.noneHint')}</span>}
              </span>
              {label ? <Pill tone="good">{t('pm.active')}</Pill> : null}
            </section>
            <div className="sf-two">
              <MethodForm key={now.kind ?? 'none'} kind={now.kind ?? 'BKASH'} name={profile.data?.display_name ?? ''} escrow={escrow} before={now} onSaved={method.reload} />
              <Safe escrow={escrow} />
            </div>
          </>
        ) : null}
      </div>
    </>
  );
}

function MethodForm({ kind, name, escrow, before, onSaved }: { kind: PayKind; name: string; escrow: boolean; before: ReceiveMethod; onSaved: () => void }) {
  const { t } = useSums();
  const [form, setForm] = useState<PayForm>({ ...EMPTY_PAY, kind });
  const [checked, setChecked] = useState(false);
  const [refused, setRefused] = useState<PayField | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<'pm.saved' | 'pm.savedWait' | 'pm.savedDue' | null>(null);
  const node = useRef<HTMLFormElement | null>(null);
  const problems = payProblems(form);
  const wrong = (field: PayField) => (checked && problems.includes(field)) || refused === field;

  function set(field: keyof PayForm, value: string) {
    setForm((old) => ({ ...old, [field]: value }));
    setRefused(null);
    setSaid(null);
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    setChecked(true);
    setError(null);
    setSaid(null);
    if (problems[0]) {
      node.current?.querySelector<HTMLInputElement>(`[name="${problems[0]}"]`)?.focus();
      return;
    }
    setBusy(true);
    try {
      const answer = await api.put<ReceiveMethod>(PATH, payBody(form));
      const moved = answer.changed_at && answer.changed_at !== before.changed_at;
      setSaid(moved ? (escrow ? 'pm.savedWait' : 'pm.savedDue') : 'pm.saved');
      setForm({ ...EMPTY_PAY, kind: form.kind });
      setChecked(false);
      onSaved();
    } catch (caught) {
      const field = caught instanceof ApiError ? caught.details?.field : null;
      const ours = field === 'number' || field === 'account_name' || field === 'bank_name' || field === 'account_number';
      if (ours) setRefused(field);
      else setError(caught);
    } finally {
      setBusy(false);
    }
  }

  const other = form.account_name.trim() !== '' && name !== '' && !sameName(form.account_name, name);
  const nameField = (
    <Field
      name="account_name"
      label={t('pm.accountName')}
      hint={name ? t('pm.nameHint', { name }) : ''}
      bad={wrong('account_name') ? t('pm.bad.account_name') : null}
      value={form.account_name}
      onChange={(value) => set('account_name', value)}
      autoComplete="name"
      maxLength={80}
    />
  );
  return (
    <Panel title={t('pm.where')} testId="payout-form">
      <form ref={node} className="sf-pay" onSubmit={(event) => void save(event)} noValidate>
        <fieldset className="sf-kinds">
          <legend className="sf-hidden">{t('pm.where')}</legend>
          {PAY_KINDS.map((value) => (
            <label key={value} data-on={form.kind === value}>
              <input type="radio" name="kind" value={value} checked={form.kind === value} onChange={() => set('kind', value)} />
              <MethodMark method={value} />
              <span>
                <b>{t(`pm.${value}`)}</b>
                <span className="sf-soft">{t(value === 'BANK' ? 'pm.anyBank' : 'pm.personal')}</span>
              </span>
            </label>
          ))}
        </fieldset>
        {form.kind === 'BANK' ? (
          <div className="sf-fields">
            <Field name="bank_name" label={t('pm.bankName')} bad={wrong('bank_name') ? t('pm.bad.bank_name') : null} value={form.bank_name} onChange={(value) => set('bank_name', value)} maxLength={80} />
            <Field name="branch" label={t('pm.branch')} hint={t('pm.optional')} value={form.branch} onChange={(value) => set('branch', value)} maxLength={80} />
            <Field
              name="account_number"
              label={t('pm.accountNumber')}
              hint={t('pm.accountHint')}
              bad={wrong('account_number') ? t('pm.bad.account_number') : null}
              value={form.account_number}
              onChange={(value) => set('account_number', value)}
              inputMode="numeric"
              maxLength={30}
            />
            {nameField}
          </div>
        ) : (
          <div className="sf-fields">
            <Field
              name="number"
              label={t(`pm.number.${form.kind}`)}
              hint={t('pm.numberHint')}
              bad={wrong('number') ? t('pm.bad.number') : null}
              value={form.number}
              onChange={(value) => set('number', value)}
              inputMode="numeric"
              placeholder="01XXXXXXXXX"
              maxLength={20}
            />
            {nameField}
          </div>
        )}
        {other ? (
          <p className="notice notice--warn" data-testid="payout-other-name">
            {t('pm.nameOther', { name })}
          </p>
        ) : null}
        {error ? <ErrorState error={error} /> : null}
        <div className="sf-end">
          <button type="submit" className="sf-btn sf-btn--main" disabled={busy} data-testid="payout-save">
            {t(busy ? 'pm.saving' : 'pm.save')}
          </button>
        </div>
        <div role="status">{said ? <p className="notice notice--good">{t(said)}</p> : null}</div>
      </form>
    </Panel>
  );
}

function Field({
  name,
  label,
  hint = '',
  bad = null,
  value,
  onChange,
  ...input
}: {
  name: string;
  label: string;
  hint?: string;
  bad?: string | null;
  value: string;
  onChange: (value: string) => void;
  inputMode?: 'numeric';
  placeholder?: string;
  autoComplete?: string;
  maxLength: number;
}) {
  const id = useId();
  return (
    <div className="sf-field">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        name={name}
        className="sf-input"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={bad ? true : undefined}
        aria-describedby={bad || hint ? `${id}-note` : undefined}
        autoComplete="off"
        {...input}
      />
      {bad || hint ? (
        <span id={`${id}-note`} className={bad ? 'sf-bad' : 'sf-soft'} role={bad ? 'alert' : undefined}>
          {bad ?? hint}
        </span>
      ) : null}
    </div>
  );
}

const LOCK = (
  <>
    <rect x="5" y="11" width="14" height="9" rx="2" />
    <path d="M8 11V8a4 4 0 0 1 8 0v3" />
  </>
);
const CLOCK = (
  <>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M12 7.5V12l3 2" />
  </>
);
const TICK = <path d="m5 12.5 4.5 4.5L19 7.5" />;

/** While shops pay straight, a shop that owes does see the number: it could not pay without. */
function Safe({ escrow }: { escrow: boolean }) {
  const { t } = useSums();
  const lines: [ReactNode, string, string][] = [
    escrow ? [LOCK, t('pm.safe.only'), t('pm.safe.onlyBody')] : [LOCK, t('pm.safe.shops'), t('pm.safe.shopsBody')],
    escrow ? [CLOCK, t('pm.safe.wait'), t('pm.safe.waitBody')] : [CLOCK, t('pm.safe.tell'), t('pm.safe.tellBody')],
    [TICK, t('pm.safe.one'), t('pm.safe.oneBody')],
  ];
  return (
    <Panel title={t('pm.safe')}>
      <ul className="sf-safe">
        {lines.map(([icon, title, body]) => (
          <li key={title}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              {icon}
            </svg>
            <span>
              <b>{title}</b>
              <span className="sf-soft">{body}</span>
            </span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
