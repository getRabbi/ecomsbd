'use client';

import Link from 'next/link';
import { useState, type FormEvent, type ReactNode } from 'react';

import { SidePanel } from '@/components/studio/SidePanel';
import { Holding, Nothing, Pill, useSums, useTitle } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api, upload } from '@/lib/api';
import { jobTitle } from '@/lib/channel';
import { paidLine, type DisputeView, type PayMethod, type StatementDetail } from '@/lib/market-money';
import { firstName } from '@/lib/market-v2';
import { errorMessage } from '@/lib/orders';
import { blockedBy, blockWords, nextToPay, payState, payWords, takenOff, type PayRow, type SellerPayments } from '@/lib/seller-pay';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

import { PayForm, PayTo } from './PayForm';

export const STATE_TONE = { due: 'plain', late: 'bad', sent: 'wait', got: 'good', refused: 'bad', nonumber: 'wait', cameback: 'plain' } as const;

const payName = (row: PayRow) => firstName(row.creator.name);
export const chatWith = (row: Pick<PayRow, 'creator'>) => (row.creator.handle ? `/creators/inbox?with=${encodeURIComponent(row.creator.handle)}` : '/creators/inbox');

/** For what: delivered orders of a week, or a part of a job. */
export function usePayWhat() {
  const { t, locale } = useSums();
  return (row: PayRow) => (row.kind === 'WEEK' ? t('s.pay.orders', { n: row.orders }) : t(row.part === 'ADVANCE' || row.part === 'FINAL' ? `s.pay.job.${row.part}` : 's.pay.job.other', { title: jobTitle(row.title ?? '', locale) }));
}

export function usePaySay() {
  const { t, money, dayMonth } = useSums();
  return { t, money, day: dayMonth, name: payName };
}

type Detail = Pick<StatementDetail, 'pay_to'> & {
  payout_note?: string | null;
  commissions?: { id: string; order_number: string | null; title_en: string | null; title_bn: string | null; earned_at: string | null; net_to_creator_paisa: number }[];
  taken_off?: { returned: boolean; amount_paisa: number; at: string; order_number: string | null; title_en: string | null; title_bn: string | null }[];
};

/**
 * One payment (PayPanel.dc.html, PhonePay.dc.html): its two steps while it waits, what
 * happens next once it was sent, the receipt when it came. The full number is asked from the
 * API only when it is needed to pay, and the API logs each look (D17).
 */
export function PayPanel({ row, data, onClose, onNext, onReceipt, onChanged }: { row: PayRow; data: SellerPayments | null; onClose: () => void; onNext: (id: string) => void; onReceipt: (row: PayRow) => void; onChanged: () => void }) {
  const { t, money, num } = useSums();
  const say = usePaySay();
  const { can } = useShop();
  // What was paid here and now: the panel then speaks of what comes next, not of the row.
  const [paid, setPaid] = useState<string | null>(null);
  const state = payState(row);
  const week = row.kind === 'WEEK';
  const toPay = row.state === 'DUE' && !paid;
  const detail = useApi<Detail>(week ? `/market/statements/${row.id}${toPay ? '' : '?number=false'}` : toPay && row.hire_id ? `/hires/${row.hire_id}` : null);
  const name = payName(row);
  const words = payWords(row, say);
  const mayPay = can('market.money');

  async function markPaid(reference: string | null) {
    await api.post(week ? `/market/statements/${row.id}/mark-paid` : `/hires/${row.hire_id}/milestones/${row.id}/paid`, { trx_ref: reference });
    setPaid(reference ?? '');
    onChanged();
  }

  const title = toPay ? t('s.pay.panel', { name, sum: money(row.amount_paisa) }) : paid !== null ? t('s.pay.done', { name }) : words.title;
  return (
    <SidePanel title={title} back={t('s.pay.back')} onClose={onClose}>
      <div className="sl-paypanel" data-testid="pay-panel" data-state={state}>
        {paid !== null ? (
          <PaidNow row={row} data={data} reference={paid} onNext={onNext} onClose={onClose} />
        ) : toPay ? (
          <>
            <p className="sl-paypanel__line" data-late={row.days_late > 0 || row.refused}>
              {words.line}
            </p>
            {detail.error && !detail.data ? <ErrorState error={detail.error} onRetry={detail.reload} /> : null}
            {!detail.data && !detail.error ? <Holding height={260} /> : null}
            {detail.data ? (
              <>
                {detail.data.pay_to ? (
                  <section>
                    <h3>{t('s.pay.step1')}</h3>
                    <PayTo to={detail.data.pay_to} name={name} paisa={row.amount_paisa} />
                  </section>
                ) : (
                  <Link className="sf-btn sf-btn--big sf-btn--wide" href={chatWith(row)}>
                    {t('s.pay.message', { name })}
                  </Link>
                )}
                {mayPay ? (
                  <section>
                    <h3>{t('s.pay.step2')}</h3>
                    <PayForm
                      name={name}
                      usual={(detail.data.pay_to?.kind as PayMethod | undefined) ?? null}
                      proof={week ? `/market/statements/${row.id}/proof` : undefined}
                      busy={false}
                      label={t('s.pay.sent', { sum: money(row.amount_paisa) })}
                      onSend={markPaid}
                    />
                  </section>
                ) : null}
              </>
            ) : null}
          </>
        ) : (
          <After row={row} words={words} onReceipt={onReceipt} onChanged={onChanged} />
        )}
        {detail.data?.payout_note && week ? <p className="sf-soft sl-paynote">{num(detail.data.payout_note)}</p> : null}
        {week && detail.data ? <OrdersOf row={row} detail={detail.data} /> : null}
        {!week && row.hire_id ? (
          <Link className="sf-link" href={`/creators/hires/${row.hire_id}`}>
            {t('s.pay.seeJob')}
          </Link>
        ) : null}
      </div>
    </SidePanel>
  );
}

function PaidNow({ row, data, reference, onNext, onClose }: { row: PayRow; data: SellerPayments | null; reference: string; onNext: (id: string) => void; onClose: () => void }) {
  const { t, money, num } = useSums();
  const say = usePaySay();
  const name = payName(row);
  const sum = money(row.amount_paisa);
  // As it was when the panel opened, without this one: only then may it say that it lifts.
  const wasBlocked = data ? blockedBy(data) !== null || (row.kind === 'WEEK' && row.days_late > 0) : false;
  const still = data ? blockedBy(data, row.id) : null;
  const next = data ? nextToPay(data.to_pay, row.id) : null;
  return (
    <div className="sl-paid" role="status" data-testid="pay-done">
      <span className="sl-sent" aria-hidden="true">
        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
          <path d="m5 12.5 4.5 4.5L19 7.5" />
        </svg>
      </span>
      <p>
        {t(row.kind === 'WEEK' ? 's.pay.doneWeek' : 's.pay.doneJob', { name, sum })} {wasBlocked ? (still ? blockWords(still, say) : t('s.pay.free')) : ''}
      </p>
      {reference ? <p className="sf-soft">{num(paidLine(reference))}</p> : null}
      {next ? (
        <button type="button" className="sf-btn sf-btn--main sf-btn--big" onClick={() => onNext(next.id)} data-testid="pay-next">
          {t('s.pay.next', { name: payName(next), sum: money(next.amount_paisa) })}
        </button>
      ) : null}
      <button type="button" className="sf-btn sf-btn--big" onClick={onClose}>
        {t('s.pay.back')}
      </button>
    </div>
  );
}

/** Sent, received or refused: what it is waiting for and what can still be done. */
function After({ row, words, onReceipt, onChanged }: { row: PayRow; words: { state: string; title: string; line: string }; onReceipt: (row: PayRow) => void; onChanged: () => void }) {
  const { t, money, num, when } = useSums();
  const { can } = useShop();
  const [changing, setChanging] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const name = payName(row);
  const week = row.kind === 'WEEK';
  const mayPay = can('market.money');

  async function screenshot(file: File | undefined) {
    if (!file) return;
    setError(null);
    const form = new FormData();
    form.append('image', file);
    try {
      await upload(`/market/statements/${row.id}/proof`, form);
      setNote(t('s.pay.shotOn', { name }));
      onChanged();
    } catch {
      setError(t('s.pay.shotBad'));
    }
  }

  async function change(reference: string | null) {
    setError(null);
    try {
      await api.post(`/market/statements/${row.id}/mark-paid`, { trx_ref: reference, change: true });
      setChanging(false);
      setNote(t('s.pay.changed', { name }));
      onChanged();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  const method = (['NAGAD', 'BANK'].includes(row.creator.pay_to_kind ?? '') ? row.creator.pay_to_kind : 'BKASH') as PayMethod;
  return (
    <>
      <div className="sl-paysum">
        <b>{money(row.amount_paisa)}</b>
        <Pill tone={STATE_TONE[words.state as keyof typeof STATE_TONE]}>{t(row.state === 'GOT' ? (row.auto_confirmed ? 's.pay.p.auto' : 's.pay.p.got') : row.state === 'SENT' ? 's.pay.p.sent' : 's.pay.p.refused', { name })}</Pill>
      </div>
      <p className="sl-paypanel__line" data-late={row.state === 'REFUSED' && Boolean(row.answer_by)}>
        {words.line}
      </p>
      <p className="sf-soft">{[row.sent_at ? when(row.sent_at) : null, row.trx_ref ? num(paidLine(row.trx_ref)) : null].filter(Boolean).join(', ')}</p>
      {row.proof_url ? (
        <a className="sf-link" href={row.proof_url} target="_blank" rel="noreferrer noopener">
          {t('s.msg.picture')}
        </a>
      ) : null}
      {note ? (
        <p className="sl-ok" role="status">
          {note}
        </p>
      ) : null}
      {error ? (
        <p className="sf-bad" role="alert">
          {error}
        </p>
      ) : null}
      {row.state === 'GOT' ? (
        <button type="button" className="sf-btn sf-btn--main sf-btn--big" onClick={() => onReceipt(row)}>
          {t('s.pay.receipt')}
        </button>
      ) : null}
      {row.state === 'REFUSED' && row.dispute_id ? (
        <Answer id={row.dispute_id} name={name} may={mayPay} onSent={onChanged} />
      ) : null}
      {week && mayPay && row.state !== 'GOT' ? (
        changing ? (
          <PayForm name={name} usual={method} busy={false} label={t('s.pay.changeGo')} onSend={change}>
            <p className="sf-soft">{t('s.pay.changeHint', { name })}</p>
          </PayForm>
        ) : (
          <div className="sl-payacts">
            <label className="sf-btn sf-btn--big">
              {t('s.pay.shotSend')}
              <input className="sf-hidden" type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => void screenshot(event.target.files?.[0])} />
            </label>
            {row.state === 'SENT' ? (
              <button type="button" className="sf-btn sf-btn--big" onClick={() => setChanging(true)} data-testid="pay-change">
                {t('s.pay.change')}
              </button>
            ) : null}
          </div>
        )
      ) : null}
      {row.state === 'GOT' ? null : (
        <Link className="sf-link" href={chatWith(row)}>
          {t('s.pay.talk', { name })}
        </Link>
      )}
    </>
  );
}

/** "It did not come": what the creator wrote, and the shop's answer under it. */
function Answer({ id, name, may, onSent }: { id: string; name: string; may: boolean; onSent: () => void }) {
  const { t } = useSums();
  const talk = useApi<DisputeView>(`/market/disputes/${id}`);
  const [words, setWords] = useState('');
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<{ ok: boolean; text: string } | null>(null);

  async function send(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setSaid(null);
    try {
      await api.post(`/market/disputes/${id}/events`, { action: 'RESPOND', body: words.trim() });
      setWords('');
      setSaid({ ok: true, text: t('s.pay.a.sent', { name }) });
      talk.reload();
      onSent();
    } catch (caught) {
      setSaid({ ok: false, text: errorMessage(caught) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="sl-answer" onSubmit={(event) => void send(event)}>
      {(talk.data?.events ?? [])
        .filter((one) => one.body)
        .map((one) => (
          <p key={one.id} data-mine={one.mine}>
            <b>{one.mine ? t('s.pay.a.you') : one.actor_side === 'CREATOR' ? name : 'ecomsbd'}</b>
            {one.body}
          </p>
        ))}
      {may ? (
        <>
          <label className="sf-field">
            <span>{t('s.pay.a.field')}</span>
            <textarea className="sf-input" rows={3} maxLength={2000} value={words} placeholder={t('s.pay.a.example')} onChange={(event) => setWords(event.target.value)} data-testid="pay-answer" />
          </label>
          <button type="submit" className="sf-btn sf-btn--main sf-btn--big" disabled={busy || words.trim().length < 3} data-testid="pay-answer-send">
            {t('s.pay.a.send')}
          </button>
        </>
      ) : null}
      {said ? (
        <p className={said.ok ? 'sl-ok' : 'sf-bad'} role={said.ok ? 'status' : 'alert'}>
          {said.text}
        </p>
      ) : null}
    </form>
  );
}

function OrdersOf({ row, detail }: { row: PayRow; detail: Detail }) {
  const { t, money, num, dayMonth } = useSums();
  const titleOf = useTitle();
  const orders = detail.commissions ?? [];
  const off = detail.taken_off ?? [];
  const lines: { key: string; name: string; when: string | null; paisa: number; sub?: ReactNode }[] = [
    ...orders.map((one) => ({ key: one.id, name: titleOf(one) || one.order_number || '', when: one.earned_at, paisa: one.net_to_creator_paisa })),
    ...(row.credit_paisa ? [{ key: 'added', name: t('s.pay.o.added'), when: null, paisa: row.credit_paisa }] : []),
    ...off.map((one, index) => ({ key: `off-${index}`, name: titleOf(one) || one.order_number || '', when: one.at, paisa: -one.amount_paisa, sub: t(one.returned ? 's.pay.o.returned' : 's.pay.o.fixed') })),
  ];
  if (!lines.length) return null;
  return (
    <details className="sl-payorders" open={row.taken_off_paisa > 0 || undefined}>
      <summary>{t('s.pay.seeOrders', { n: row.orders })}</summary>
      {row.taken_off_paisa > 0 ? <p className="sf-soft">{takenOff(row, { t, money })}</p> : null}
      <table className="sl-table">
        <thead>
          <tr>
            <th scope="col">{t('s.pay.o.order')}</th>
            <th scope="col">{t('s.pay.o.delivered')}</th>
            <th scope="col">{t('s.pay.o.earns')}</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((one) => (
            <tr key={one.key}>
              <th scope="row">
                {num(one.name)}
                {one.sub ? <small>{one.sub}</small> : null}
              </th>
              <td>{one.when ? dayMonth(one.when) : ''}</td>
              <td>{one.paisa < 0 ? `−${money(-one.paisa)}` : money(one.paisa)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

/** A payment's own link: also one that is not on the first screen. */
export function PayPanelById({ id, onClose, ...rest }: { id: string; data: SellerPayments | null; onClose: () => void; onNext: (id: string) => void; onReceipt: (row: PayRow) => void; onChanged: () => void }) {
  const { t } = useSums();
  const one = useApi<PayRow>(`/market/seller-payments/${id}`);
  if (one.data && one.data.id === id) return <PayPanel key={id} row={one.data} onClose={onClose} {...rest} />;
  return (
    <SidePanel title={t('s.pay.title')} back={t('s.pay.back')} onClose={onClose}>
      {one.error ? <Nothing title={t('s.pay.notFound')} /> : <Holding height={260} />}
    </SidePanel>
  );
}
