'use client';

import { useState } from 'react';

import { Field, Problem, problem, useAdmin, useAdminData } from '@/components/admin/AdminConsole';
import { LogoLoader } from '@/components/Loader';
import {
  bound,
  changeText,
  fromDhakaInput,
  percent,
  PLAN_FIELDS,
  PLAN_NAMES,
  PLAN_RULES,
  PRICE_FIELDS,
  PRICE_GROUPS,
  priceBody,
  priceDiff,
  priceForm,
  taka,
  when,
  type PackForm,
  type PlanForm,
  type PriceForm,
  type PricingVersion,
} from '@/lib/admin-promos';

/**
 * Fees program P5: the Pricing Book. One version is in force, one may be a draft and one may
 * wait for its day. Publishing and going back are the API's rules; this page only explains them.
 */

type Side = { tau: number; net_revenue_paisa: number; benefit_cost_paisa: number };
type Change = { key: string; old: unknown; new: unknown; worse: boolean };
type PlanPoint = { deals_paisa: number; seller_pays_paisa: number; net_web_paisa: number; net_play_paisa: number };
type PlanRow = {
  code: 'free' | 'starter' | 'pro';
  name_en: string;
  price_monthly_paisa: number;
  seller_fee_bps: number;
  tau: number;
  fixed_net_paisa: { web: number; play: number };
  break_even_paisa: number | null;
  at: PlanPoint[];
  shops_best: number;
};
type Preview = {
  settled_deals: number;
  deals_paisa: number;
  now: Side;
  draft: Side;
  shops_active: number;
  shops_affected: number;
  shops_paying_more: number;
  changes: Change[];
  needs_notice: boolean;
  notice_days: number;
  plans?: { g_points_paisa: number[]; plans: PlanRow[]; shops_would_save: number };
};

const CHIP = { ACTIVE: 'chip chip--good', SCHEDULED: 'chip chip--warn', DRAFT: 'chip chip--neutral', RETIRED: 'chip chip--neutral' };

export default function PricingPage() {
  const admin = useAdmin();
  const { data, error, reload } = useAdminData<{ items: PricingVersion[] }>('/pricing/versions');
  const [failed, setFailed] = useState<string | null>(null);
  if (!data) return error ? <Problem text={error} /> : <LogoLoader label="Loading…" />;
  const active = data.items.find((row) => row.state === 'ACTIVE');
  const draft = data.items.find((row) => row.state === 'DRAFT');
  const canWrite = admin.can('admin.pricing_write');

  async function startDraft() {
    setFailed(null);
    try {
      await admin.call('/pricing/draft', { method: 'POST', body: {} });
      reload();
    } catch (caught) {
      setFailed(problem(caught));
    }
  }

  return (
    <>
      <header className="admin__head">
        <h1>Pricing Book</h1>
        {!draft && canWrite ? (
          <button type="button" className="btn btn--primary" onClick={() => void startDraft()} data-testid="pricing-start-draft">
            Start a draft
          </button>
        ) : null}
      </header>
      <Problem text={error ?? failed} />
      {active ? <ActiveCard version={active} /> : null}
      {draft ? <Draft key={draft.id} draft={draft} canWrite={canWrite} onChange={reload} /> : null}
      <History versions={data.items} canWrite={canWrite} onChange={reload} />
    </>
  );
}

function ActiveCard({ version: { body, ...version } }: { version: PricingVersion }) {
  return (
    <section className="card card__body" data-testid="pricing-active">
      <h2>
        Version {version.number} <span className={CHIP[version.state]}>in force</span>{' '}
        <span className="card__hint">since {when(version.effective_from)}</span>
      </h2>
      <div className="admin__tiles">
        {[
          ['Seller fee', percent(body.seller_fee_bps), 'VAT included'],
          ['Creator fee', percent(body.creator_fee_bps), 'on hires'],
          [
            'SMS and calls',
            body.benefits.metered ? `${body.benefits.sms_segments} and ${body.benefits.auto_calls}` : 'not counted',
            body.benefits.metered ? 'free a month' : 'only the daily caps',
          ],
          ['Ad bonus', `${body.ad_bonus.sms_per_1000} SMS, ${body.ad_bonus.calls_per_1000} calls`, 'per ৳1,000 of deals'],
        ].map(([label, value, hint]) => (
          <div className="stat" key={label}>
            <span className="card__hint">{label}</span>
            <span className="stat__value">{value}</span>
            <span className="card__hint">{hint}</span>
          </div>
        ))}
      </div>
      {body.plans?.length ? (
        <div className="admin__tiles" data-testid="pricing-active-plans">
          {[...body.plans]
            .sort((a, b) => a.price_monthly_paisa - b.price_monthly_paisa)
            .map((plan) => (
              <div className="stat" key={plan.code}>
                <span className="card__hint">
                  {plan.name_en} {plan.on_sale ? null : <span className="chip chip--neutral">not on sale</span>}
                </span>
                <span className="stat__value">{plan.price_monthly_paisa ? `${taka(plan.price_monthly_paisa)} + ${percent(plan.seller_fee_bps)}` : percent(plan.seller_fee_bps)}</span>
                <span className="card__hint">
                  {plan.sms_segments} SMS, {plan.auto_calls} calls a month{plan.trial_days ? `, ${plan.trial_days}-day trial` : ''}
                </span>
              </div>
            ))}
        </div>
      ) : null}
    </section>
  );
}

function Draft({ draft, canWrite, onChange }: { draft: PricingVersion; canWrite: boolean; onChange: () => void }) {
  const { call } = useAdmin();
  const [form, setForm] = useState<PriceForm>(() => priceForm(draft.body));
  const [preview, setPreview] = useState<Preview | null>(null);
  const [later, setLater] = useState(false);
  const [at, setAt] = useState('');
  const [reason, setReason] = useState('');
  const [replace, setReplace] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const read = priceBody(form);

  function edit(next: Partial<PriceForm>) {
    setForm({ ...form, ...next });
    setPreview(null); // Those numbers belong to the old draft.
  }
  const editPack = (index: number, next: Partial<PackForm>) =>
    edit({ packs: form.packs.map((pack, i) => (i === index ? { ...pack, ...next } : pack)) });
  const editPlan = (index: number, next: Partial<PlanForm>) =>
    edit({ plans: form.plans.map((plan, i) => (i === index ? { ...plan, ...next } : plan)) });

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setFailed(null);
    try {
      await work();
    } catch (caught) {
      setFailed(problem(caught));
    } finally {
      setBusy(false);
    }
  }
  async function store() {
    if ('field' in read) throw new Error(`Check this field: ${read.field}`);
    await call('/pricing/draft', { method: 'PUT', body: { body: read.body } });
  }
  const show = () =>
    run(async () => {
      if (canWrite) await store();
      setPreview(await call<Preview>('/pricing/draft/preview', { method: 'POST' }));
    });
  const publish = () =>
    run(async () => {
      const from = later ? fromDhakaInput(at) : null;
      if (later && !from) throw new Error('Choose the day and time it starts');
      await store();
      await call('/pricing/draft/publish', { method: 'POST', body: { effective_from: from, reason, replace_scheduled: replace } });
      onChange();
    });

  return (
    <section className="admin__split" data-testid="pricing-draft">
      <div className="card card__body">
        <h2>
          Draft, version {draft.number} {'field' in read ? <span className="chip chip--bad">check: {read.field}</span> : null}
        </h2>
        {PRICE_GROUPS.map((group) => (
          <fieldset key={group} disabled={!canWrite} style={{ border: 0, padding: 0, margin: 0 }}>
            <h3>{group}</h3>
            <div className="admin__fields">
              {PRICE_FIELDS.filter((field) => field.group === group).map((field) => (
                <Field key={field.path} label={`${field.label} (${{ percent: '%', taka: '৳', count: 'units' }[field.unit]})`} hint={bound(field.unit, field.max)}>
                  <input
                    className="input"
                    inputMode="decimal"
                    value={form.values[field.path]}
                    onChange={(event) => edit({ values: { ...form.values, [field.path]: event.target.value } })}
                    data-testid={`price-${field.path}`}
                  />
                </Field>
              ))}
            </div>
            {group === 'Benefits' ? (
              <label className="choice">
                <input type="checkbox" checked={form.metered} onChange={(event) => edit({ metered: event.target.checked })} /> Count SMS and calls against the
                free amount (off: free, only the daily caps)
              </label>
            ) : null}
          </fieldset>
        ))}
        <h3>Packs</h3>
        <div className="tablewrap">
          <table className="table">
            <thead>
              <tr>
                <th>Code (Play product)</th>
                <th>Kind</th>
                <th>Name, English</th>
                <th>Name, Bangla</th>
                <th>Units</th>
                <th>Price (৳)</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {form.packs.map((pack, index) => (
                <tr key={index}>
                  {(['code', 'kind', 'name_en', 'name_bn', 'units', 'price'] as const).map((name) => (
                    <td key={name}>
                      {name === 'kind' ? (
                        <select className="input" aria-label="Kind" value={pack.kind} disabled={!canWrite} onChange={(event) => editPack(index, { kind: event.target.value as PackForm['kind'] })}>
                          <option value="SMS">SMS</option>
                          <option value="CALLS">Calls</option>
                        </select>
                      ) : (
                        <input className="input" aria-label={name.replace('_', ' ')} value={pack[name]} disabled={!canWrite} onChange={(event) => editPack(index, { [name]: event.target.value })} style={{ width: '100%', minWidth: 80 }} />
                      )}
                    </td>
                  ))}
                  <td>
                    <button type="button" className="btn btn--ghost btn--sm" disabled={!canWrite || form.packs.length < 2} onClick={() => edit({ packs: form.packs.filter((_, i) => i !== index) })}>
                      Remove
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {canWrite ? (
          <button type="button" className="btn btn--ghost btn--sm" style={{ marginTop: 8 }} onClick={() => edit({ packs: [...form.packs, { code: '', kind: 'SMS', name_en: '', name_bn: '', units: '', price: '' }] })}>
            Add a pack
          </button>
        ) : null}
        <h3>Plans</h3>
        {form.plans.length ? (
          <div className="tablewrap" data-testid="pricing-plans">
            <table className="table">
              <thead>
                <tr>
                  <th>Plan</th>
                  <th>Name, English</th>
                  <th>Name, Bangla</th>
                  {PLAN_FIELDS.map((field) => (
                    <th key={field.key} title={bound(field.unit, field.max)}>
                      {field.label}
                    </th>
                  ))}
                  <th>Priority support</th>
                  <th>On sale</th>
                </tr>
              </thead>
              <tbody>
                {form.plans.map((plan, index) => {
                  const free = plan.code === 'free';
                  return (
                    <tr key={plan.code}>
                      <td>{PLAN_NAMES[plan.code]}</td>
                      {(['name_en', 'name_bn'] as const).map((name) => (
                        <td key={name}>
                          <input className="input" aria-label={`${PLAN_NAMES[plan.code]} ${name.replace('_', ' ')}`} value={plan[name]} disabled={!canWrite} onChange={(event) => editPlan(index, { [name]: event.target.value })} style={{ minWidth: 90 }} />
                        </td>
                      ))}
                      {PLAN_FIELDS.map((field) => {
                        // Free's price and trial are 0; its fee, SMS and calls are the Fees and Benefits above.
                        const fixed = free && !field.free;
                        const shown = fixed ? (field.key === 'seller_fee_bps' ? form.values.seller_fee_bps : field.key === 'sms_segments' ? form.values['benefits.sms_segments'] : field.key === 'auto_calls' ? form.values['benefits.auto_calls'] : '0') : plan.values[field.key];
                        return (
                          <td key={field.key}>
                            <input
                              className="input"
                              inputMode="decimal"
                              aria-label={`${PLAN_NAMES[plan.code]} ${field.label}`}
                              value={shown ?? ''}
                              disabled={!canWrite || fixed}
                              onChange={(event) => editPlan(index, { values: { ...plan.values, [field.key]: event.target.value } })}
                              style={{ width: '100%', minWidth: 70 }}
                              data-testid={`plan-${plan.code}-${field.key}`}
                            />
                          </td>
                        );
                      })}
                      <td>
                        <input type="checkbox" aria-label={`${PLAN_NAMES[plan.code]} priority support`} checked={plan.priority_support} disabled={!canWrite} onChange={(event) => editPlan(index, { priority_support: event.target.checked })} />
                      </td>
                      <td>
                        <input type="checkbox" aria-label={`${PLAN_NAMES[plan.code]} on sale`} checked={plan.on_sale} disabled={!canWrite || free} onChange={(event) => editPlan(index, { on_sale: event.target.checked })} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="card__hint">This book has only Free (its fee and benefits are above). Plans are added by the release script.</p>
        )}
        <ul className="card__hint" style={{ paddingLeft: 16 }}>
          {PLAN_RULES.map((rule) => (
            <li key={rule}>{rule}</li>
          ))}
        </ul>
      </div>
      <aside className="admin__aside">
        <div className="card card__body">
          <h2>Effect</h2>
          <button type="button" className="btn btn--ghost btn--block" disabled={busy} onClick={() => void show()} data-testid="pricing-preview">
            {canWrite ? 'Save and preview' : 'Preview'}
          </button>
          {preview ? <Effect preview={preview} /> : <p className="card__hint">The last 90 days, priced with this draft.</p>}
        </div>
        {canWrite ? (
          <div className="card card__body">
            <h2>Publish</h2>
            <label className="choice">
              <input type="radio" name="when" checked={!later} onChange={() => setLater(false)} /> Now
            </label>
            <label className="choice">
              <input type="radio" name="when" checked={later} onChange={() => setLater(true)} /> On a day
            </label>
            {later ? (
              <Field label="Starts (Dhaka time)">
                <input className="input" type="datetime-local" value={at} onChange={(event) => setAt(event.target.value)} />
              </Field>
            ) : null}
            <Field label="Reason (audited)">
              <input className="input" value={reason} maxLength={300} onChange={(event) => setReason(event.target.value)} />
            </Field>
            <label className="choice">
              <input type="checkbox" checked={replace} onChange={(event) => setReplace(event.target.checked)} /> Replace the version that waits for its day
            </label>
            <p className="card__hint">
              A change that costs shops or creators more needs {preview?.notice_days ?? 7} days of notice. Deals already made keep their old price.
            </p>
            <Problem text={failed} />
            <button type="button" className="btn btn--primary btn--block" disabled={busy || reason.trim().length < 3 || 'field' in read} onClick={() => void publish()} data-testid="pricing-publish">
              Publish
            </button>
          </div>
        ) : (
          <Problem text={failed} />
        )}
      </aside>
    </section>
  );
}

function Effect({ preview }: { preview: Preview }) {
  const rows: [string, string, string][] = [
    ['Kept of ৳100 of deals', taka(Math.round(preview.now.tau * 10_000)), taka(Math.round(preview.draft.tau * 10_000))],
    ['Net fees, 90 days', taka(preview.now.net_revenue_paisa), taka(preview.draft.net_revenue_paisa)],
    ['Free SMS and calls cost', taka(preview.now.benefit_cost_paisa), taka(preview.draft.benefit_cost_paisa)],
  ];
  return (
    <div data-testid="pricing-effect">
      <table className="table">
        <thead>
          <tr>
            <th />
            <th className="num">Now</th>
            <th className="num">Draft</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, before, after]) => (
            <tr key={label}>
              <td style={{ whiteSpace: 'normal' }}>{label}</td>
              <td className="num">{before}</td>
              <td className="num">{after}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="card__hint">
        {preview.settled_deals} settled deals worth {taka(preview.deals_paisa)}. {preview.shops_affected} of {preview.shops_active} shops would pay a different
        amount, {preview.shops_paying_more} of them more.
      </p>
      {preview.plans ? <PlanEffect plans={preview.plans} /> : null}
      <Changes changes={preview.changes} />
      {preview.needs_notice ? (
        <p className="field__hint field__hint--warn">This costs somebody more, so it can start in {preview.notice_days} days at the earliest.</p>
      ) : null}
    </div>
  );
}

/** Per plan: where it starts to pay for a seller, and what ecomsbd keeps a month at four deal values. */
function PlanEffect({ plans }: { plans: NonNullable<Preview['plans']> }) {
  const [channel, setChannel] = useState<'web' | 'play'>('web');
  return (
    <div data-testid="pricing-plan-effect">
      <h3>Plans</h3>
      <div className="admin__row" role="radiogroup" aria-label="Paid on">
        {(['web', 'play'] as const).map((name) => (
          <label className="choice" key={name}>
            <input type="radio" name="plan-channel" checked={channel === name} onChange={() => setChannel(name)} /> {name === 'web' ? 'Paid on the web' : 'Paid in Google Play'}
          </label>
        ))}
      </div>
      <table className="table">
        <thead>
          <tr>
            <th>Deals a month</th>
            {plans.plans.map((plan) => (
              <th className="num" key={plan.code}>
                {PLAN_NAMES[plan.code]}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <td style={{ whiteSpace: 'normal' }}>Pays for itself from</td>
            {plans.plans.map((plan) => (
              <td className="num" key={plan.code}>
                {plan.break_even_paisa === null ? '—' : taka(Math.ceil(plan.break_even_paisa / 100) * 100)}
              </td>
            ))}
          </tr>
          {plans.g_points_paisa.map((g, index) => (
            <tr key={g}>
              <td>
                {taka(g)}
                <div className="table__sub">seller pays / we keep</div>
              </td>
              {plans.plans.map((plan) => {
                const point = plan.at[index]!;
                return (
                  <td className="num" key={plan.code}>
                    {taka(point.seller_pays_paisa)}
                    <div className="table__sub">{taka(channel === 'web' ? point.net_web_paisa : point.net_play_paisa)}</div>
                  </td>
                );
              })}
            </tr>
          ))}
          <tr>
            <td style={{ whiteSpace: 'normal' }}>Cheapest for, of the last 90 days&apos; shops</td>
            {plans.plans.map((plan) => (
              <td className="num" key={plan.code}>
                {plan.shops_best}
              </td>
            ))}
          </tr>
        </tbody>
      </table>
      <p className="card__hint">
        {plans.shops_would_save} shops would pay less on another plan than on the one they are on. We keep: the subscription without VAT{channel === 'play' ? " and Google's share" : ''}, less the extra SMS and calls, plus the fee without VAT and collection.
      </p>
    </div>
  );
}

function Changes({ changes }: { changes: { key: string; old: unknown; new: unknown; worse?: boolean }[] }) {
  if (changes.length === 0) return <p className="card__hint">No change.</p>;
  return (
    <ul className="card__hint" style={{ paddingLeft: 16 }}>
      {changes.map((change) => {
        const text = changeText(change);
        return (
          <li key={change.key}>
            {text.label}: {text.old} → <strong>{text.new}</strong> {change.worse ? <span className="chip chip--warn">costs more</span> : null}
          </li>
        );
      })}
    </ul>
  );
}

function History({ versions, canWrite, onChange }: { versions: PricingVersion[]; canWrite: boolean; onChange: () => void }) {
  const { call } = useAdmin();
  const [back, setBack] = useState<number | null>(null);
  const [reason, setReason] = useState('');
  const [failed, setFailed] = useState<string | null>(null);
  const [told, setTold] = useState(false);
  const published = versions.filter((row) => row.state !== 'DRAFT').sort((a, b) => b.number - a.number);

  async function rollback(number: number) {
    setFailed(null);
    try {
      await call('/pricing/rollback', { method: 'POST', body: { to_version: number, reason } });
      setBack(null);
      setReason('');
      onChange();
    } catch (caught) {
      setFailed(problem(caught));
    }
  }

  async function announce() {
    setFailed(null);
    try {
      await call('/pricing/announce', { method: 'POST', body: { reason: 'told shops about the prices in force' } });
      setTold(true);
    } catch (caught) {
      setFailed(problem(caught));
    }
  }

  return (
    <section className="card card__body">
      <h2>History</h2>
      <div className="tablewrap">
        <table className="table" data-testid="pricing-history">
          <thead>
            <tr>
              <th>Version</th>
              <th>State</th>
              <th>From</th>
              <th>Changed</th>
              <th>Reason</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {published.map((row, index) => {
              const before = published[index + 1];
              return (
                <tr key={row.id}>
                  <td>{row.number}</td>
                  <td>
                    <span className={CHIP[row.state]}>{row.state.toLowerCase()}</span>
                  </td>
                  <td>{when(row.effective_from)}</td>
                  <td className="admin__wrap">{before ? <Changes changes={priceDiff(before.body, row.body)} /> : <span className="card__hint">the first one</span>}</td>
                  <td className="admin__wrap">
                    {row.reason ?? '—'}
                    <div className="table__sub">{row.published_by ?? row.created_by}</div>
                  </td>
                  <td>
                    {canWrite && row.state === 'RETIRED' ? (
                      back === row.number ? (
                        <div className="admin__row">
                          <input className="input" placeholder="Reason (audited)" aria-label="Reason" value={reason} onChange={(event) => setReason(event.target.value)} />
                          <button type="button" className="btn btn--primary btn--sm" disabled={reason.trim().length < 3} onClick={() => void rollback(row.number)}>
                            Publish again
                          </button>
                        </div>
                      ) : (
                        <button type="button" className="btn btn--ghost btn--sm" onClick={() => setBack(row.number)}>
                          Roll back to this
                        </button>
                      )
                    ) : null}
                    {canWrite && row.state === 'ACTIVE' && row.published_by === 'SYSTEM' ? (
                      <button type="button" className="btn btn--ghost btn--sm" disabled={told} onClick={() => void announce()}>
                        {told ? 'Shops are being told' : 'Tell shops now'}
                      </button>
                    ) : null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="card__hint">Going back publishes the old prices as a new version, with the same notice rule.</p>
      <Problem text={failed} />
    </section>
  );
}
