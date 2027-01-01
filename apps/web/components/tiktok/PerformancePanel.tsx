'use client';

import { useState } from 'react';

import { Chip, ErrorState, LoadingBlock, Row } from '@/components/ui';
import { api } from '@/lib/api';
import type { StringKey } from '@/lib/i18n';
import { money } from '@/lib/network';
import { useSession } from '@/lib/session';
import {
  given, percentOf, playerUrl, safeUrl, signed, tiktokProblem, whenLine, type Performance, type TikTokSales,
} from '@/lib/tiktok';
import { useApi } from '@/lib/useApi';

import { Cover } from './Cover';
import styles from './tiktok.module.css';
import { ViewsChart } from './ViewsChart';

function Sales({ sales }: { sales: TikTokSales }) {
  const { t, locale } = useSession();
  return (
    <section className={styles.rows}>
      <strong>{t('tt.sales.title')}</strong>
      <p className="muted">{t('tt.sales.note')}</p>
      <Row label={t('tt.sales.clicks')} value={given(sales.clicks_human, locale)} />
      <Row label={t('tt.sales.orders')} value={given(sales.orders, locale)} />
      <Row label={t('tt.sales.confirmed')} value={given(sales.orders_confirmed, locale)} />
      <Row label={t('tt.sales.conversion')} value={percentOf(sales.conversion_bps, locale)} />
      <Row label={t('tt.sales.revenue')} value={money(sales.revenue_paisa, locale)} />
      <Row label={t('tt.sales.commission')} value={money(sales.commission_paisa, locale)} />
      <Row label={t('tt.sales.cost')} value={money(sales.spent_paisa || sales.committed_paisa, locale)} />
      <Row label={t('tt.sales.roi')} value={percentOf(sales.roi_bps, locale)} />
    </section>
  );
}

/**
 * How one TikTok video is doing. Three parts that never mix: what TikTok said (with the time
 * it was read), what ecomsbd works out from it, and, for the shop, its own orders. The shop
 * of a hire gets only the last part while TikTok's numbers are kept from it (`withheld`).
 */
export function PerformancePanel({ path, refreshPath }: { path: string; refreshPath?: string }) {
  const { t, locale } = useSession();
  const { data, error, reload } = useApi<Performance>(path);
  const [playing, setPlaying] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<unknown>(null);
  if (error && !data) return <ErrorState error={error} onRetry={reload} />;
  if (!data) return <LoadingBlock rows={3} columns={4} />;
  const { video, tiktok, derived, health, sales } = data;
  const link = safeUrl(video.url);
  const player = video.available ? playerUrl(video.content_id) : null;
  const known = problem ? tiktokProblem(problem) : null;

  async function refresh() {
    if (!refreshPath) return;
    setBusy(true);
    setProblem(null);
    try {
      await api.post(refreshPath, {});
      reload();
    } catch (caught) {
      setProblem(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={styles.panel}>
      {tiktok?.sandbox ? <p><Chip label={t('tt.sandbox')} tone="warn" /></p> : null}
      {health.status === 'STALE' || health.status === 'UNAVAILABLE' || health.status === 'DISCONNECTED' ? (
        <p className="notice notice--warn">
          {t(`tt.health.${health.status}`, { time: whenLine(tiktok?.read_at ?? null, locale) })}
        </p>
      ) : null}
      {data.money_held ? <p className="notice">{t(`tt.held.${data.money_held}` as StringKey)}</p> : null}
      <div className={styles.post}>
        <Cover url={video.cover_url} seconds={video.duration_seconds} />
        <div className="stack">
          {video.title ? <strong className="breakall">{video.title}</strong> : null}
          {video.published_at ? <span className="muted">{t('tt.perf.published', { time: whenLine(video.published_at, locale) })}</span> : null}
          <div className={`toolbar toolbar--flat ${styles.actions}`}>
            {link ? <a className="btn btn--sm" href={link} target="_blank" rel="noopener noreferrer">{t('tt.perf.open')}</a> : null}
            {player && !playing ? (
              <button type="button" className="btn btn--sm" onClick={() => setPlaying(true)}>{t('tt.perf.play')}</button>
            ) : null}
            {refreshPath && !data.withheld && health.status !== 'DISCONNECTED' ? (
              <button type="button" className="btn btn--sm" disabled={busy} onClick={() => void refresh()}>{t('tt.refresh')}</button>
            ) : null}
          </div>
        </div>
      </div>
      {problem ? (known ? <p className="notice notice--warn" role="alert">{t(known)}</p> : <ErrorState error={problem} />) : null}
      {player && playing ? (
        <iframe
          className={styles.player} src={player} title={video.title ?? t('tt.title')} loading="lazy" allowFullScreen
          sandbox="allow-scripts allow-same-origin allow-popups allow-presentation"
        />
      ) : null}
      {tiktok ? (
        <>
          <dl className={styles.numbers}>
            {(['views', 'likes', 'comments', 'shares'] as const).map((k) => (
              <div key={k}>
                <dt>{t(`tt.perf.${k}`)}</dt>
                <dd>{given(tiktok[k], locale)}</dd>
              </div>
            ))}
          </dl>
          <p className="muted">
            {t('tt.perf.from', { time: whenLine(tiktok.read_at, locale) })}{' '}
            {health.status === 'DISCONNECTED'
              ? null
              : health.every_minutes
                ? t('tt.perf.every', { n: given(health.every_minutes, locale) })
                : t('tt.perf.nightly')}
          </p>
          <section className={styles.rows}>
            <strong>{t('tt.perf.derived')}</strong>
            <Row label={t('tt.perf.engagement')} value={percentOf(derived.engagement_bps, locale)} />
            <Row label={t('tt.perf.previous')} value={signed(derived.views_since_previous, locale)} />
            <Row label={t('tt.perf.day')} value={signed(derived.views_24h, locale)} />
            <Row label={t('tt.perf.week')} value={signed(derived.views_7d, locale)} />
          </section>
          <ViewsChart series={data.series} />
        </>
      ) : data.withheld ? (
        <>
          {data.checked_at ? <p>{t(video.available ? 'tt.perf.up' : 'tt.perf.down', { time: whenLine(data.checked_at, locale) })}</p> : null}
          <p className="muted">{t('tt.perf.withheld')}</p>
        </>
      ) : health.status === 'WAITING' || health.status === 'FRESH' ? (
        <p className="muted">{t('tt.perf.none')}</p>
      ) : null}
      {sales ? <Sales sales={sales} /> : null}
    </div>
  );
}
