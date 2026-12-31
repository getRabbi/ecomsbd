'use client';

import { useState } from 'react';

import { SidePanel } from '@/components/studio/SidePanel';
import { Holding, Nothing, Panel, Pill, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { downloadCsv } from '@/lib/download';
import { paidLine } from '@/lib/market-money';
import { firstName } from '@/lib/market-v2';
import { errorMessage } from '@/lib/orders';
import { payState, paymentsCsv, type PayRow } from '@/lib/seller-pay';
import { shownShop } from '@/lib/me';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

import { STATE_TONE, usePayWhat } from './PayPanel';

interface SentPage {
  items: PayRow[];
  next_cursor: string | null;
}

/** At most this many payments go in one file: 20 calls of 100. */
const FILE_PAGES = 20;

const usePaidState = () => {
  const { t } = useSums();
  return (row: PayRow) => t(row.state === 'GOT' ? (row.auto_confirmed ? 's.pay.p.auto' : 's.pay.p.got') : row.state === 'SENT' ? 's.pay.p.sent' : 's.pay.p.refused', { name: firstName(row.creator.name) });
};

/** What was paid, as a table; on a phone each payment is a list item. A row opens the payment. */
export function PaidTable({ rows, onOpen }: { rows: PayRow[]; onOpen: (id: string) => void }) {
  const { t, money, num, dayMonth } = useSums();
  const what = usePayWhat();
  const stateOf = usePaidState();
  return (
    <table className="sl-table sl-stack sl-paidtable" data-testid="paid-table">
      <thead>
        <tr>
          {(['who', 'on', 'how', 'sum', 'state'] as const).map((key) => (
            <th key={key} scope="col">
              {t(`s.pay.col.${key}`)}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.id}>
            <th scope="row">
              <button type="button" className="sl-open" onClick={() => onOpen(row.id)}>
                <b>{row.creator.name}</b>
                <small>{what(row)}</small>
              </button>
            </th>
            <td data-label={t('s.pay.col.on')}>{row.sent_at ? dayMonth(row.sent_at) : ''}</td>
            <td data-label={t('s.pay.col.how')}>{row.trx_ref ? num(paidLine(row.trx_ref)) : ''}</td>
            <td data-label={t('s.pay.col.sum')}>
              <b>{money(row.amount_paisa)}</b>
            </td>
            <td data-label={t('s.pay.col.state')}>
              <Pill tone={STATE_TONE[payState(row)]}>{stateOf(row)}</Pill>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Every payment as a file; the API gives them page by page. */
export function PaidCsv() {
  const { t } = useSums();
  const what = usePayWhat();
  const stateOf = usePaidState();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function download() {
    setBusy(true);
    setError(null);
    try {
      const rows: PayRow[] = [];
      let cursor: string | null = null;
      for (let page = 0; page < FILE_PAGES; page += 1) {
        const next: SentPage = await api.get<SentPage>('/market/seller-payments/sent', { limit: 100, ...(cursor ? { cursor } : {}) });
        rows.push(...next.items);
        cursor = next.next_cursor;
        if (!cursor) break;
      }
      const head = (['on', 'who', 'what', 'how', 'sum', 'state'] as const).map((key) => t(`s.pay.col.${key}`));
      downloadCsv('ecomsbd-payments.csv', paymentsCsv(rows, head, { what, state: stateOf }));
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {error ? (
        <span className="sf-bad" role="alert">
          {error}
        </span>
      ) : null}
      <button type="button" className="sf-link" disabled={busy} onClick={() => void download()} data-testid="paid-csv">
        {t('s.pay.csv')}
      </button>
    </>
  );
}

/** The Paid tab: everything, newest first. */
export function PaidAll({ onOpen }: { onOpen: (id: string) => void }) {
  const { t } = useSums();
  const first = useApi<SentPage>('/market/seller-payments/sent');
  const [more, setMore] = useState<{ after: string; page: SentPage } | null>(null);
  const [error, setError] = useState<unknown>(null);
  if (first.error && !first.data) return <ErrorState error={first.error} onRetry={first.reload} />;
  if (!first.data) return <Holding height={360} />;
  // Older rows are kept only while they follow the first page that is shown.
  const start = first.data.next_cursor;
  const older = more && more.after === start ? more.page : null;
  const rows = [...first.data.items, ...(older?.items ?? [])];
  const next = older ? older.next_cursor : start;
  if (!rows.length) return <Nothing title={t('s.pay.nonePaid')} hint={t('s.pay.nonePaidHint')} />;

  async function load() {
    if (!next || !start) return;
    setError(null);
    try {
      const page = await api.get<SentPage>('/market/seller-payments/sent', { cursor: next });
      setMore({ after: start, page: { items: [...(older?.items ?? []), ...page.items], next_cursor: page.next_cursor } });
    } catch (caught) {
      setError(caught);
    }
  }

  return (
    <Panel title={t('s.pay.tab.sent')} aside={<PaidCsv />}>
      <PaidTable rows={rows} onOpen={onOpen} />
      {error ? <ErrorState error={error} /> : null}
      {next ? (
        <button type="button" className="sf-btn" onClick={() => void load()}>
          {t('s.ord.more')}
        </button>
      ) : null}
    </Panel>
  );
}

/** A receipt to print or keep as a PDF; the page behind is not printed (`studio.css`). */
export function PayReceipt({ row, onClose }: { row: PayRow; onClose: () => void }) {
  const { t, money, num, dayYear } = useSums();
  const { me } = useShop();
  const what = usePayWhat();
  const lines: ['from' | 'to' | 'for' | 'sent' | 'got' | 'how', string][] = [
    ['from', shownShop(me)?.name ?? ''],
    ['to', row.creator.name],
    ['for', what(row)],
    ['sent', row.sent_at ? dayYear(row.sent_at) : ''],
    ['got', row.confirmed_at ? dayYear(row.confirmed_at) : ''],
    ['how', row.trx_ref ? num(paidLine(row.trx_ref)) : ''],
  ];
  return (
    <SidePanel
      title={t('s.pay.r.title')}
      back={t('s.pay.back')}
      onClose={onClose}
      foot={
        <button type="button" className="sf-btn sf-btn--main sf-btn--big sf-btn--wide" onClick={() => window.print()}>
          {t('s.pay.r.print')}
        </button>
      }
    >
      <div className="sf-receipt" data-testid="pay-receipt">
        <b>ecomsbd</b>
        <dl className="sf-sums">
          {lines.map(([key, value]) =>
            value ? (
              <div key={key}>
                <dt>{t(`s.pay.r.${key}`)}</dt>
                <dd>{value}</dd>
              </div>
            ) : null,
          )}
          <div data-total>
            <dt>{t('s.pay.r.sum')}</dt>
            <dd>{money(row.amount_paisa)}</dd>
          </div>
        </dl>
        <p className="sf-soft">{t('s.pay.r.note')}</p>
      </div>
    </SidePanel>
  );
}
