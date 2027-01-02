'use client';

import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useEffect, useRef, useState } from 'react';

import { OnlineRows } from '@/components/fees/OnlineHistory';
import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import { taka } from '@/lib/fees';
import { forgetAnswers } from '@/lib/last-answers';
import { formatDate } from '@/lib/money';
import { POLLS, POLL_MS, chipText, itemName, onlineCopy, paymentNumber, resultText, settled, stateTone, type OnlinePayment } from '@/lib/online-pay';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/**
 * Where a buyer lands after the payment page, and the list of every online payment. What the
 * address says about the payment is only its number; the state is always the server's.
 */
export default function OnlinePaymentsPage() {
  const { locale } = useSession();
  return (
    <>
      <PageHeader title={onlineCopy[locale].method} />
      <div className="content">
        <Suspense fallback={<LoadingBlock rows={2} columns={2} />}>
          <Body />
        </Suspense>
      </div>
    </>
  );
}

function Body() {
  const { locale } = useSession();
  const c = onlineCopy[locale];
  const number = paymentNumber(useSearchParams().get('payment'));
  const list = useApi<OnlinePayment[]>('/billing/online');
  return (
    <>
      {number ? <Result key={number} number={number} onSettled={list.reload} /> : null}
      <Card title={c.history}>
        {list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : null}
        {!list.data && !list.error ? <LoadingBlock rows={2} columns={3} /> : null}
        {list.data?.length ? <OnlineRows payments={list.data} current={number} /> : null}
        {list.data && !list.data.length ? <EmptyState icon="money" title={c.none} /> : null}
        <p>
          <Link href="/creators/plan#plans">{c.back}</Link>
        </p>
      </Card>
    </>
  );
}

function Result({ number, onSettled }: { number: string; onSettled: () => void }) {
  const { locale } = useSession();
  const c = onlineCopy[locale];
  const [payment, setPayment] = useState<OnlinePayment | null>(null);
  const [error, setError] = useState<unknown>(null);
  /** The question asked last, the one answered last, and how many the page asked by itself. */
  const [round, setRound] = useState(0);
  const [answered, setAnswered] = useState(-1);
  const [polls, setPolls] = useState(0);
  const asking = answered !== round;
  const done = payment ? settled(payment) : false;
  const told = useRef(false);
  const whenSettled = useRef(onSettled);
  useEffect(() => {
    whenSettled.current = onSettled;
  }, [onSettled]);

  useEffect(() => {
    let live = true;
    api.get<OnlinePayment>(`/billing/online/${number}`).then(
      (found) => {
        if (!live) return;
        setPayment(found);
        setError(null);
        setAnswered(round);
      },
      (caught: unknown) => {
        if (!live) return;
        setError(caught);
        setAnswered(round);
      },
    );
    return () => {
      live = false;
    };
  }, [number, round]);

  // Every ten seconds for two minutes, while the end is unknown and the page is looked at.
  useEffect(() => {
    if (done || asking || polls >= POLLS) return undefined;
    const timer = window.setTimeout(() => {
      setPolls((n) => n + 1);
      setRound((n) => n + 1);
    }, POLL_MS);
    return () => window.clearTimeout(timer);
  }, [done, asking, polls]);

  // The plan, the credit and the lists changed: what other screens remembered is old.
  useEffect(() => {
    if (!payment || !done || told.current) return;
    told.current = true;
    forgetAnswers();
    whenSettled.current();
  }, [payment, done]);

  if (error && !payment) {
    return (
      <Card>
        <ErrorState error={error} onRetry={() => setRound((n) => n + 1)} />
      </Card>
    );
  }
  if (!payment) return <LoadingBlock rows={2} columns={2} />;
  const text = resultText(payment, locale, (iso) => formatDate(iso, { locale }));
  const waited = !done && polls >= POLLS;
  return (
    <Card>
      <div role="status" aria-live="polite" data-testid="online-result" data-state={payment.state}>
        <h2 className="card__title">{text.head}</h2>
        <p>{text.body}</p>
        {waited ? <p data-testid="online-keep">{c.keep}</p> : null}
      </div>
      <dl className="onlinepay__sum">
        <div>
          <dt>
            {itemName(payment, locale)}
            <small>{formatDate(payment.created_at, { locale })}</small>
          </dt>
          <dd>
            <strong>{taka(payment.amount_paisa, locale)}</strong> <Chip label={chipText(payment, locale)} tone={stateTone(payment)} />
          </dd>
        </div>
        <div>
          <dt>{c.number}</dt>
          <dd style={{ overflowWrap: 'anywhere' }}>{payment.merchant_txn_id}</dd>
        </div>
      </dl>
      {error ? <ErrorState error={error} /> : null}
      {!payment.checking ? null : (
        <button type="button" className="btn btn--sm" disabled={asking} onClick={() => setRound((n) => n + 1)} data-testid="online-again">
          {c.again}
        </button>
      )}
      {payment.purpose === 'MARKET_FEE' || payment.purpose === 'MARKET_WALLET' ? (
        <p>
          <Link href="/creators/money">{payment.purpose === 'MARKET_FEE' ? c.backInvoices : c.backWallet}</Link>
        </p>
      ) : null}
    </Card>
  );
}
