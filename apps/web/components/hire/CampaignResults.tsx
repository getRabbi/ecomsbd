'use client';

import Link from 'next/link';

import { Card, ErrorState, LoadingBlock, Row } from '@/components/ui';
import type { StringKey } from '@/lib/i18n';
import { money } from '@/lib/network';
import { useSession } from '@/lib/session';
import { given, percentOf, whenLine } from '@/lib/tiktok';
import { useApi } from '@/lib/useApi';

interface ResultRow {
  hire_id: string;
  creator: { display_name?: string; name?: string; handle?: string | null };
  state: string;
  views: number;
  /** `null`: nothing has been read yet, so `views` is not a count. Not on the totals. */
  views_read_at?: string | null;
  views_level: string | null;
  likes?: number | null;
  comments?: number | null;
  shares?: number | null;
  engagement_bps?: number | null;
  published_url?: string | null;
  orders_confirmed: number;
  revenue_paisa: number;
  commission_paisa: number;
  conversion_bps: number | null;
  roi_bps: number | null;
  clicks_human: number;
  orders: number;
  spent_paisa: number;
  committed_paisa: number;
  per_1000_views_paisa: number | null;
  per_click_paisa: number | null;
  per_order_paisa: number | null;
}

interface Dashboard {
  items: ResultRow[];
  totals: ResultRow & { hires: number };
}

/**
 * V6 WP-H3.5: the live campaign dashboard (spec §5): per hire, verified views from
 * the stored readings, human clicks on its link, orders and what was spent or is
 * committed, with the cost per 1,000 views, per click and per order.
 */
export function CampaignResults({ campaignId }: { campaignId: string }) {
  const { t, locale } = useSession();
  const board = useApi<Dashboard>(`/hire/campaigns/${campaignId}/dashboard`);
  if (board.error) return <ErrorState error={board.error} onRetry={board.reload} />;
  if (!board.data) return <LoadingBlock rows={2} columns={3} />;
  const { items, totals } = board.data;
  const number = (n: number) => n.toLocaleString(locale === 'bn' ? 'bn-BD' : 'en-US');
  const cost = (paisa: number | null) => (paisa === null ? '—' : money(paisa, locale));
  const line = (row: ResultRow) =>
    `${row.views_read_at === null ? '—' : number(row.views)} · ${number(row.clicks_human)} · ${number(row.orders)}`;
  const sales = (row: ResultRow) => (row.orders || row.revenue_paisa ? (
    <Row
      label={`${t('tt.sales.confirmed')} · ${t('tt.sales.revenue')} · ${t('tt.sales.commission')} · ${t('tt.sales.conversion')} · ${t('tt.sales.roi')}`}
      value={`${number(row.orders_confirmed)} · ${money(row.revenue_paisa, locale)} · ${money(row.commission_paisa, locale)} · ${percentOf(row.conversion_bps, locale)} · ${percentOf(row.roi_bps, locale)}`}
    />
  ) : null);
  return (
    <Card title={t('hire.d.dash.title')} hint={t('hire.d.dash.hint')}>
      {items.length ? (
        <div className="stack">
          <Row
            label={`${t('hire.d.dash.views')} · ${t('hire.d.dash.clicks')} · ${t('hire.d.dash.orders')}`}
            value={`${t('hire.d.dash.spent')} / ${t('hire.d.dash.committed')}`}
          />
          {items.map((row) => (
            <div key={row.hire_id} className="stack">
              <Row
                label={
                  <Link href={`/creators/hires/${row.hire_id}`}>
                    {row.creator.display_name ?? row.creator.name ?? row.creator.handle ?? '—'} ·{' '}
                    {t(`hire.w.hireState.${row.state}` as StringKey)}
                  </Link>
                }
                value={`${line(row)} · ${money(row.spent_paisa || row.committed_paisa, locale)}`}
              />
              <Row
                label={`${t('hire.d.dash.perThousand')} · ${t('hire.d.dash.perClick')} · ${t('hire.d.dash.perOrder')}`}
                value={`${cost(row.per_1000_views_paisa)} · ${cost(row.per_click_paisa)} · ${cost(row.per_order_paisa)}`}
              />
              {row.views_read_at ? (
                <Row
                  label={t('hire.d.counts', { likes: given(row.likes, locale), comments: given(row.comments, locale), shares: given(row.shares, locale) })}
                  value={`${t('tt.perf.rate')} ${percentOf(row.engagement_bps ?? null, locale)}`}
                />
              ) : null}
              {row.views_read_at ? (
                <p className="muted">
                  {row.views_level === 'T2' ? `${t('hire.d.testViews')} · ` : ''}
                  {t('hire.d.readAt', { date: whenLine(row.views_read_at, locale) })}
                </p>
              ) : null}
              {sales(row)}
            </div>
          ))}
          <Row
            label={<strong>{t('hire.d.dash.total')} ({number(totals.hires)})</strong>}
            value={`${line(totals)} · ${money(totals.spent_paisa + totals.committed_paisa, locale)}`}
          />
          <Row
            label={`${t('hire.d.dash.perThousand')} · ${t('hire.d.dash.perClick')} · ${t('hire.d.dash.perOrder')}`}
            value={`${cost(totals.per_1000_views_paisa)} · ${cost(totals.per_click_paisa)} · ${cost(totals.per_order_paisa)}`}
          />
          {sales(totals)}
        </div>
      ) : (
        <p className="muted">{t('hire.d.dash.none')}</p>
      )}
    </Card>
  );
}
