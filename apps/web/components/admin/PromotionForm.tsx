'use client';

import { useEffect, useState } from 'react';

import { Field, Problem, problem, useAdmin } from '@/components/admin/AdminConsole';
import {
  bodyOf,
  DEAL_TYPES,
  formOf,
  mathLines,
  newForm,
  runwayDays,
  TEMPLATES,
  type Economics,
  type PromotionForm as Form,
  type PromotionRow,
} from '@/lib/admin-promos';

/** Write or change a promotion, with its cost beside it. Once shops have seen an offer the
 * API lets only its words, end, budget and number of uses change. */

const TYPES = [
  ['WELCOME_DEAL', 'First deals of a new shop'],
  ['FEE_HOLIDAY', 'A lower fee for some days'],
  ['COUPON', 'A code the seller types'],
  ['REFERRAL', 'Two shops, one invites the other'],
] as const;
const BENEFITS = [
  ['FEE_SET_BPS', 'The fee becomes …'],
  ['FEE_PERCENT_OFF', '… % off the fee'],
  ['CREDIT_GRANT', 'SMS and calls'],
  ['PACK_PERCENT_OFF', '… % off a pack (web only)'],
] as const;
const AUDIENCES = [
  ['ALL', 'Every shop'],
  ['NEW_SHOPS', 'New shops'],
  ['NO_DEAL_YET', 'Shops with no creator deal yet'],
  ['SHOPS', 'Shops I list (their ids)'],
  ['DISTRICTS', 'Districts'],
  ['CATEGORIES', 'Business categories'],
] as const;

export function MathPanel({ economics, runway = null }: { economics: Economics; runway?: number | null }) {
  return (
    <dl className="admin__math" data-testid="promo-math">
      {mathLines(economics, runway).map((line) => (
        <div key={line.label}>
          <dt>{line.label}</dt>
          <dd>
            <strong>{line.value}</strong>
            <span className="card__hint">{line.hint}</span>
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** Asks the API a moment after the last change, so the numbers are the server's own. */
function useMath(form: Form): { economics: Economics | null; error: string | null } {
  const { call } = useAdmin();
  const read = bodyOf(form);
  const key = 'body' in read ? JSON.stringify(read.body) : null;
  const [seen, setSeen] = useState<{ key: string; economics: Economics | null; error: string | null } | null>(null);
  useEffect(() => {
    if (key === null) return undefined;
    let live = true;
    const timer = setTimeout(() => {
      call<Economics>('/promotions/simulate', { method: 'POST', body: JSON.parse(key) }).then(
        (economics) => live && setSeen({ key, economics, error: null }),
        (caught: unknown) => live && setSeen({ key, economics: null, error: problem(caught) }),
      );
    }, 400);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [call, key]);
  if ('field' in read) return { economics: null, error: `Check this field: ${read.field}` };
  return { economics: seen?.economics ?? null, error: seen?.error ?? null };
}

export function PromotionForm({ row, onSaved, onCancel }: { row?: PromotionRow; onSaved: (saved: PromotionRow) => void; onCancel: () => void }) {
  const { call } = useAdmin();
  const [form, setForm] = useState<Form>(() => (row ? formOf(row) : newForm(Date.now(), TEMPLATES[0]!.name)));
  const [now] = useState(() => Date.now());
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const math = useMath(form);
  const started = row !== undefined && row.status !== 'DRAFT';
  const set = (next: Partial<Form>) => setForm({ ...form, ...next });

  const text = (name: keyof Form & string, label: string, hint?: string, locked = started) => (
    <Field label={label} hint={hint}>
      <input
        className="input"
        value={String(form[name])}
        disabled={locked}
        onChange={(event) => set({ [name]: event.target.value })}
        data-testid={`promo-${name}`}
      />
    </Field>
  );
  const pick = (name: 'type' | 'benefit' | 'audience', label: string, options: readonly (readonly [string, string])[]) => (
    <Field label={label}>
      <select className="input" value={form[name]} disabled={started} onChange={(event) => set({ [name]: event.target.value } as Partial<Form>)} data-testid={`promo-${name}`}>
        {options.map(([value, words]) => (
          <option key={value} value={value}>
            {words}
          </option>
        ))}
      </select>
    </Field>
  );
  const day = (name: 'valid_from' | 'valid_to', label: string, locked: boolean) => (
    <Field label={label}>
      <input className="input" type="datetime-local" value={form[name]} disabled={locked} onChange={(event) => set({ [name]: event.target.value })} />
    </Field>
  );

  async function submit() {
    const read = bodyOf(form);
    if ('field' in read) {
      setFailed(`Check this field: ${read.field}`);
      return;
    }
    setBusy(true);
    setFailed(null);
    try {
      onSaved(await call<PromotionRow>(row ? `/promotions/${row.id}` : '/promotions', { method: row ? 'PUT' : 'POST', body: read.body }));
    } catch (caught) {
      setFailed(problem(caught));
    } finally {
      setBusy(false);
    }
  }

  const fee = form.benefit === 'FEE_SET_BPS' || form.benefit === 'FEE_PERCENT_OFF';
  return (
    <section className="admin__split" data-testid="promo-form">
      <div className="card card__body">
        <h2>{row ? `Change "${row.name_en}"` : 'New promotion'}</h2>
        {row ? null : (
          <div className="chiprow" role="group" aria-label="Start from">
            {TEMPLATES.map(({ name }) => (
              <button key={name} type="button" className="btn btn--ghost btn--sm" onClick={() => setForm(newForm(now, name))}>
                {name}
              </button>
            ))}
          </div>
        )}
        {started ? <p className="card__hint">Shops have seen this offer: only its words, end, budget, number of uses and channel can change.</p> : null}
        <h3>What</h3>
        <div className="admin__fields">
          {pick('type', 'Type', TYPES)}
          {pick('benefit', 'Gives', form.type === 'COUPON' ? BENEFITS : BENEFITS.slice(0, 2))}
          {form.benefit === 'FEE_SET_BPS' ? text('fee_percent', 'New fee (%)', '0 = no fee') : null}
          {form.benefit === 'FEE_PERCENT_OFF' || form.benefit === 'PACK_PERCENT_OFF' ? text('percent_off', 'Percent off (%)') : null}
          {form.benefit === 'CREDIT_GRANT' ? (
            <>
              {text('sms', 'SMS')}
              {text('calls', 'Calls')}
              {text('valid_days', 'Days the credit lasts')}
            </>
          ) : (
            text('cap', 'Most one use saves (৳)')
          )}
        </div>
        <h3>Words shops see</h3>
        <div className="admin__fields admin__fields--2">
          {text('name_en', 'Name, English', undefined, false)}
          {text('name_bn', 'Name, Bangla', undefined, false)}
          {text('rule_en', 'Rule, English', 'One short line', false)}
          {text('rule_bn', 'Rule, Bangla', 'One short line', false)}
        </div>
        <h3>Who and which deals</h3>
        <div className="admin__fields">
          {pick('audience', 'For', AUDIENCES)}
          {form.audience === 'NEW_SHOPS' ? text('signup_days', 'Signed up in the last (days)') : null}
          {['SHOPS', 'DISTRICTS', 'CATEGORIES'].includes(form.audience) ? text('list', 'Which ones', 'Separate with commas') : null}
          {fee ? text('min_deal', 'Smallest deal (৳)', "The creator's price. Not checked on commission deals.") : null}
          {form.type === 'FEE_HOLIDAY' ? (
            <>
              {text('days_after_signup', 'Days after signup', 'Empty: the dates below')}
              {text('shop_cap', 'Most one shop saves (৳)')}
            </>
          ) : null}
          {form.type === 'REFERRAL' ? text('trigger_min', 'Deal that earns it (৳)') : null}
        </div>
        {fee ? (
          <div className="admin__row">
            {DEAL_TYPES.map((kind) => (
              <label key={kind} className="choice">
                <input
                  type="checkbox"
                  checked={form.deal_types.includes(kind)}
                  disabled={started}
                  onChange={(event) => set({ deal_types: DEAL_TYPES.filter((k) => (k === kind ? event.target.checked : form.deal_types.includes(k))) })}
                />{' '}
                {{ COMMISSION: 'commission', SPONSOR: 'sponsored post', HIRE: 'hire' }[kind]}
              </label>
            ))}
            <label className="choice">
              <input type="checkbox" checked={form.first_deal_only} disabled={started} onChange={(event) => set({ first_deal_only: event.target.checked })} /> only a
              shop&apos;s first deal
            </label>
          </div>
        ) : null}
        <h3>Limits</h3>
        <div className="admin__fields">
          {day('valid_from', 'Starts (Dhaka time)', started)}
          {day('valid_to', 'Ends (at most 180 days)', false)}
          {text('budget', 'Budget (৳)', 'It stops when this is used', false)}
          {text('max_redemptions', 'Uses in all', undefined, false)}
          {text('per_shop_limit', 'Uses per shop', form.type === 'COUPON' ? 'A code works once per shop' : undefined)}
          {form.advertised ? null : text('holdout', 'Comparison group (%)', 'These shops do not get it, so its effect can be measured')}
          {text('channel', 'Channel', 'For your own reports', false)}
        </div>
        <label className="choice">
          <input type="checkbox" checked={form.advertised} disabled={started} onChange={(event) => set({ advertised: event.target.checked })} /> Show it on the public
          site (then everybody gets it: no comparison group)
        </label>
      </div>
      <aside className="admin__aside">
        <div className="card card__body">
          <h2>What it costs</h2>
          {math.economics ? (
            <MathPanel economics={math.economics} runway={row ? runwayDays(row, now) : null} />
          ) : (
            <p className="card__hint">{math.error ?? 'Counting…'}</p>
          )}
          {math.economics && math.error ? <Problem text={math.error} /> : null}
        </div>
        <Problem text={failed} />
        <button type="button" className="btn btn--primary btn--block" disabled={busy} onClick={() => void submit()} data-testid="promo-save">
          {row ? 'Save' : 'Save as a draft'}
        </button>
        <button type="button" className="btn btn--ghost btn--block" onClick={onCancel}>
          Cancel
        </button>
      </aside>
    </section>
  );
}
