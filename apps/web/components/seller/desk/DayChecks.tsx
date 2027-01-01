'use client';

import Link from 'next/link';
import { useState } from 'react';

import { Panel, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { courierName, createNotPermitted, type CourierAccount } from '@/lib/couriers';
import type { StringKey } from '@/lib/i18n';
import { useShop } from '@/lib/shop';
import { SHOWN, useApi } from '@/lib/useApi';

interface Day {
  orders_today: number;
  delivered_today: number;
  returned_today: number;
  gross_sales_paisa: number;
  realized_revenue_paisa: number;
  contribution_profit_paisa: number;
  cod_expected_today_paisa: number;
  cod_unforecast_paisa: number;
  cod_overdue_paisa: number;
  mismatch_paisa: number;
  mismatch_count: number;
  return_loss_paisa: number;
  estimated_parcels: number;
  incomplete_parcels: number;
  alerts: { kind: string; severity: string; count: number; amount_paisa: number }[];
}

/** Where each alert is worked on. */
const ALERT_ROUTES: Record<string, string> = {
  DELIVERED_BUT_UNPAID: '/money/receivables',
  PAYOUT_OVERDUE: '/money/receivables',
  UNDERPAID: '/reconciliation',
  RECONCILIATION_DISCREPANCY: '/reconciliation',
  STALE_IN_TRANSIT: '/orders?desk=stuck',
  COURIER_STATUS_STUCK: '/orders?desk=stuck',
  RETURNED_NOT_RESTOCKED: '/returns',
  RETURN_SPIKE: '/returns',
  HIGH_RTO: '/returns',
  LOW_STOCK: '/products',
  STOCKOUT_PREDICTED: '/forecasting',
  NEGATIVE_MARGIN: '/insights',
  IMPORT_FAILURE: '/imports',
  PURCHASE_ORDER_OVERDUE: '/procurement',
  PARTIAL_RECEIPT_PENDING: '/procurement',
  SUPPLIER_PAYMENT_OVERDUE: '/procurement/payables',
  COURIER_ACCOUNT_PROBLEM: '/couriers',
  COURIER_CREATE_NOT_PERMITTED: '/couriers',
  FOLLOW_UP_DUE: '/customers?segment=FOLLOW_UP_DUE',
  CHAT_ORDER_READY: '/inbox',
  DEVICE_NEEDS_ATTENTION: '/integrations',
};

/**
 * What else is wrong today, and today's money: what the old dashboard said. Nothing wrong:
 * only the money line.
 */
export function DayChecks() {
  const { t, money, count } = useSums();
  const { can, permissions } = useShop();
  const seesMoney = can('money.view');
  const ask = permissions !== null;
  const home = useApi<Day>(ask && seesMoney ? '/analytics/home' : null);
  const summary = useApi<{ unknown_deduction_paisa: number; unexplained_payout_paisa: number; open_case_count: number }>(ask && seesMoney ? '/money/summary' : null);
  const stock = useApi<{ low_stock_items: number; out_of_stock_items: number }>(ask && can('product.view') ? '/products/stock-summary' : null);
  const accounts = useApi<CourierAccount[]>(ask ? '/couriers/accounts' : null, undefined, SHOWN);
  const day = home.data;

  const checks: { key: string; href: string; text: string; bad: boolean }[] = [];
  const add = (key: string, href: string, text: string, bad = false) => checks.push({ key, href, text, bad });
  for (const alert of day?.alerts ?? []) {
    if (alert.count <= 0) continue;
    const key = `dash.alert.${alert.kind}` as StringKey;
    const label = t(key) === key ? alert.kind.replaceAll('_', ' ').toLowerCase() : t(key);
    add(alert.kind, ALERT_ROUTES[alert.kind] ?? '/notifications', [label, count(alert.count), alert.amount_paisa ? money(alert.amount_paisa) : null].filter(Boolean).join(', '), alert.severity === 'CRITICAL');
  }
  if (summary.data?.open_case_count) add('cases', '/reconciliation', t('dash.openCases', { count: summary.data.open_case_count }));
  if (summary.data && summary.data.unexplained_payout_paisa > 0) add('unexplained', '/money/payouts', t('dash.unexplained', { amount: money(summary.data.unexplained_payout_paisa) }));
  // A deduction nobody can name stays apart from the known charges.
  if (summary.data && summary.data.unknown_deduction_paisa > 0) add('unknown', '/money', t('dash.unknownDeduction', { amount: money(summary.data.unknown_deduction_paisa) }));
  if (stock.data?.out_of_stock_items) add('out', '/products', t('dash.outOfStock', { count: stock.data.out_of_stock_items }), true);
  if (stock.data?.low_stock_items) add('low', '/products', t('dash.lowStock', { count: stock.data.low_stock_items }));
  for (const account of accounts.data ?? []) {
    if (account.needs_reconnect) add(`courier-${account.provider}`, '/couriers', t('dash.reconnect', { courier: courierName(account.provider) }));
    else if (createNotPermitted(account)) add(`refused-${account.provider}`, '/couriers', t('dash.createRefused', { courier: courierName(account.provider) }), true);
  }

  return (
    <div className="sl-checks">
      {checks.length ? (
        <Panel title={t('s.desk.checks')} testId="day-checks">
          <ul className="sl-checks__list">
            {checks.map((check) => (
              <li key={check.key} data-bad={check.bad}>
                <Link href={check.href}>{check.text}</Link>
              </li>
            ))}
          </ul>
        </Panel>
      ) : null}
      {seesMoney ? <DayMoney day={day} error={home.error} reload={home.reload} /> : null}
    </div>
  );
}

/** Today's money, one tap away. An estimate says that it is one. */
function DayMoney({ day, error, reload }: { day: Day | null; error: unknown; reload: () => void }) {
  const { t, money, count } = useSums();
  const [open, setOpen] = useState(false);
  const estimated = day ? day.estimated_parcels > 0 || day.incomplete_parcels > 0 : false;
  return (
    <details className="sf-card sf-more" open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>{t('s.desk.money')}</summary>
      {error && !day ? <ErrorState error={error} onRetry={reload} /> : null}
      {day ? (
        <>
          <dl className="sf-sums" data-testid="day-money">
            {(
              [
                ['dash.ordersToday', count(day.orders_today)],
                ['dash.grossSales', money(day.gross_sales_paisa)],
                ['dash.delivered', count(day.delivered_today)],
                ['dash.returned', count(day.returned_today)],
                ['dash.realized', money(day.realized_revenue_paisa)],
                ['dash.contribution', money(day.contribution_profit_paisa)],
                ['dash.expectedToday', money(day.cod_expected_today_paisa)],
                ['dash.unforecast', money(day.cod_unforecast_paisa)],
                ['dash.returnLoss', money(day.return_loss_paisa)],
              ] as const
            ).map(([key, value]) => (
              <div key={key}>
                <dt>{t(key)}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          {estimated ? <p className="sf-soft">{t('dash.estimateNote', { estimated: day.estimated_parcels, incomplete: day.incomplete_parcels })}</p> : null}
          {day.mismatch_count ? (
            <p>
              <Link className="sf-link" href="/reconciliation">
                {t('dash.mismatch', { count: day.mismatch_count, amount: money(day.mismatch_paisa) })}
              </Link>
            </p>
          ) : null}
          <p>
            <Link className="sf-link" href="/insights">
              {t('nav.reports')}
            </Link>
          </p>
        </>
      ) : null}
    </details>
  );
}
