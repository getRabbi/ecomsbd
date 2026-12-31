'use client';

import { useState } from 'react';

import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { methodText } from '@/lib/withdraw';
import { SHOWN, useApi } from '@/lib/useApi';

import { Holding, Nothing, Panel, Pill, Thumb, useSums, useTitle, type PillTone } from './parts';

export interface ActivityRow {
  id: string;
  kind: 'COMMISSION' | 'RETURNED' | 'ADJUSTMENT' | 'CAMPAIGN' | 'WITHDRAWAL';
  at: string;
  amount_paisa: number;
  state: string;
  hold_until: string | null;
  order_number: string | null;
  title_en: string | null;
  title_bn: string | null;
  image_url: string | null;
  seller_name: string | null;
  hire_id: string | null;
  fee_paisa: number | null;
  destination: string | null;
}

interface ActivityPage {
  items: ActivityRow[];
  next_cursor: string | null;
}

/** Everything that moved the creator's money, newest first. */
export function Activity() {
  const { t } = useSums();
  const first = useApi<ActivityPage>('/market/earnings/activity', undefined, SHOWN);
  const [rest, setRest] = useState<{ of: ActivityPage; pages: ActivityPage[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  // Later pages belong to the first page they follow: a fresh one starts the list again.
  const pages = first.data ? [first.data, ...(rest?.of === first.data ? rest.pages : [])] : [];
  const cursor = pages.at(-1)?.next_cursor ?? null;

  async function more() {
    if (!cursor || !first.data) return;
    const of = first.data;
    setBusy(true);
    setError(null);
    try {
      const page = await api.get<ActivityPage>('/market/earnings/activity', { cursor });
      setRest((was) => ({ of, pages: [...(was?.of === of ? was.pages : []), page] }));
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  const rows = pages.flatMap((page) => page.items);
  return (
    <Panel title={t('se.activity')} testId="earn-activity">
      {first.error && !first.data ? <ErrorState error={first.error} onRetry={first.reload} /> : null}
      {!first.data && !first.error ? <Holding height={280} /> : null}
      {first.data && !rows.length ? <Nothing title={t('se.activityNone')} hint={t('se.activityNoneHint')} /> : null}
      {rows.length ? (
        <div className="sf-list sf-list--activity" role="table" aria-label={t('se.activity')}>
          <div className="sf-row sf-row--head" role="row">
            <span role="columnheader">{t('se.col.what')}</span>
            <span role="columnheader">{t('se.col.date')}</span>
            <span role="columnheader">{t('se.col.status')}</span>
            <span role="columnheader">{t('se.col.amount')}</span>
          </div>
          {rows.map((row) => (
            <Line key={row.id} row={row} />
          ))}
        </div>
      ) : null}
      {error ? <ErrorState error={error} /> : null}
      {cursor ? (
        <button type="button" className="sf-btn sf-btn--more" disabled={busy} onClick={() => void more()}>
          {t('se.more')}
        </button>
      ) : null}
    </Panel>
  );
}

function Line({ row }: { row: ActivityRow }) {
  const { t, locale, money, signed, day } = useSums();
  const titleOf = useTitle();
  const to = methodText(row.destination, locale) ?? t('wd.yourMethod');
  const order = row.order_number ?? '';
  const about = {
    COMMISSION: () => t('se.a.COMMISSION', { order }),
    RETURNED: () => t('se.a.RETURNED', { order }),
    ADJUSTMENT: () => (order ? t('se.a.ADJUSTMENT', { order }) : t('se.a.ADJUSTMENT.plain')),
    CAMPAIGN: () => (row.seller_name ? t('se.a.CAMPAIGN.shop', { shop: row.seller_name }) : t('se.a.CAMPAIGN')),
    WITHDRAWAL: () =>
      row.state === 'FAILED' ? t('wd.noFeeTaken') : t('se.a.WITHDRAWAL.sub', { fee: money(row.fee_paisa ?? 0), net: money(Math.abs(row.amount_paisa) - (row.fee_paisa ?? 0)) }),
  }[row.kind]();
  const title = row.kind === 'WITHDRAWAL' ? t('se.a.WITHDRAWAL', { to }) : titleOf(row);
  const [tone, state] = pillOf(row, t, day);
  return (
    <div className="sf-row" role="row">
      <span role="cell" className="sf-what">
        {row.kind === 'WITHDRAWAL' ? null : <Thumb url={row.image_url} name={title || about} />}
        <span className="sf-grow">
          <b>{title || about}</b>
          {title ? <span className="sf-soft">{about}</span> : null}
        </span>
      </span>
      <span role="cell" className="sf-soft">
        {day(row.at)}
      </span>
      <span role="cell">
        <Pill tone={tone}>{state}</Pill>
      </span>
      <b role="cell" className="sf-num">
        {/* A failed one took nothing: the money never left. */}
        {signed(row.kind === 'WITHDRAWAL' && row.state === 'FAILED' ? 0 : row.amount_paisa)}
      </b>
    </div>
  );
}

function pillOf(row: ActivityRow, t: ReturnType<typeof useSums>['t'], day: (iso: string) => string): [PillTone, string] {
  if (row.kind === 'WITHDRAWAL') {
    if (row.state === 'SUCCEEDED') return ['good', t('wd.state.SUCCEEDED')];
    return row.state === 'FAILED' ? ['bad', t('wd.state.FAILED')] : ['brand', t('wd.state.PROCESSING')];
  }
  if (row.kind === 'RETURNED') return ['plain', t('se.st.void')];
  // Campaign money that a shop paid straight is paid; what ecomsbd held is in the balance.
  if (row.kind === 'CAMPAIGN') {
    if (row.amount_paisa < 0) return ['plain', t('se.st.taken')];
    return ['good', t(row.state === 'ADVANCE' || row.state === 'FINAL' ? 'se.st.paid' : 'se.st.available')];
  }
  if (row.kind === 'ADJUSTMENT') return row.amount_paisa < 0 ? ['plain', t('se.st.taken')] : ['good', t('se.st.added')];
  switch (row.state) {
    case 'on_hold':
      return ['wait', row.hold_until ? t('se.st.on_hold', { date: day(row.hold_until) }) : t('se.st.on_hold.plain')];
    case 'due':
      return ['wait', t('se.st.due')];
    case 'paid':
      return ['good', t('se.st.paid')];
    case 'void':
      return ['plain', t('se.st.void')];
    case 'tracked':
    case 'pending':
      return ['plain', t('se.st.tracked')];
    default:
      return ['good', t('se.st.available')];
  }
}
