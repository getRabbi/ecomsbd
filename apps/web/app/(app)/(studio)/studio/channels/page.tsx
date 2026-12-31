'use client';

import { useSearchParams } from 'next/navigation';
import { Suspense, useEffect, useState, type FormEvent, type ReactNode } from 'react';

import { PageHeader } from '@/components/shell';
import { PerformancePanel } from '@/components/tiktok/PerformancePanel';
import styles from '@/components/tiktok/tiktok.module.css';
import { TikTokCard } from '@/components/tiktok/TikTokCard';
import { Card, Chip, Drawer, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import { count, platformName } from '@/lib/channel';
import type { PlatformStatus, PortfolioItemView, SocialChannelView, SocialConnectionView } from '@/lib/hire';
import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';
import { linkPlatform, safeUrl, tiktokProblem, viewsLabel, type TikTokOverview } from '@/lib/tiktok';
import { useApi } from '@/lib/useApi';

const RESULTS: Record<string, StringKey> = {
  connected: 'hire.ch.result.connected',
  declined: 'hire.ch.result.declined',
  expired: 'hire.ch.result.expired',
  failed: 'hire.ch.result.failed',
  claimed: 'tt.result.claimed',
  tiktok: 'tt.result.connected',
};
/** A ticket works once: React may run an effect twice, and Back may show the address again. */
const usedTickets = new Set<string>();

/** Add one of my videos by its link. Where no platform is open, its note stands here instead. */
function VideoLinkForm({
  closed, hint, placeholder, value, onChange, onSubmit,
}: {
  closed: ReactNode;
  hint: StringKey | null;
  placeholder: string;
  value: string;
  onChange: (value: string) => void;
  onSubmit: (event: FormEvent) => void;
}) {
  const { t } = useSession();
  return (
    <>
      {closed ?? (
        <form onSubmit={onSubmit}>
          <label className="field">
            <span className="field__label">{t('hire.pf.addLink')}</span>
            <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} required />
            {hint ? <span className="muted">{t(hint)}</span> : null}
          </label>
          <button type="submit" className="btn">{t('hire.ch.addButton')}</button>
        </form>
      )}
    </>
  );
}

/** V6 WP-H1.3: the creator's channels, connections and portfolio (spec §3.1). */
export default function StudioChannelsPage() {
  return (
    <Suspense fallback={null}>
      <Channels />
    </Suspense>
  );
}

function Channels() {
  const { t, locale } = useSession();
  const params = useSearchParams();
  const result = params.get('social');
  const ticket = result === 'finish' ? params.get('ticket') : null;
  const channels = useApi<{ items: SocialChannelView[] }>('/social/channels');
  const platforms = useApi<{ items: PlatformStatus[] }>('/social/platforms');
  const connections = useApi<{ items: SocialConnectionView[] }>('/social/connections');
  const portfolio = useApi<{ items: PortfolioItemView[] }>('/portfolio');
  const tiktok = useApi<TikTokOverview>('/social/tiktok');
  const [numbersOf, setNumbersOf] = useState<PortfolioItemView | null>(null);
  const [url, setUrl] = useState('');
  const [videoUrl, setVideoUrl] = useState('');
  const [link, setLink] = useState('');
  const [error, setError] = useState<unknown>(null);

  function reloadAll() {
    channels.reload();
    connections.reload();
    portfolio.reload();
    tiktok.reload();
  }

  // Back from TikTok: this signed-in session, and no other, finishes the connection.
  const reloadTikTok = tiktok.reload;
  useEffect(() => {
    if (!ticket || usedTickets.has(ticket)) return;
    usedTickets.add(ticket);
    void (async () => {
      let outcome = 'failed';
      try {
        outcome = (await api.post<{ outcome: string }>('/social/tiktok/finish', { ticket })).outcome;
      } catch {
        // The notice says it did not work; the creator can start again.
      }
      const shown = outcome === 'connected' ? 'tiktok' : outcome in RESULTS ? outcome : 'failed';
      window.history.replaceState(null, '', `${window.location.pathname}?social=${shown}`);
      reloadTikTok();
    })();
  }, [ticket, reloadTikTok]);

  async function run(work: () => Promise<unknown>) {
    setError(null);
    try {
      await work();
      reloadAll();
    } catch (caught) {
      setError(caught);
    }
  }

  function addChannel(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      await api.post('/social/channels', { platform: 'youtube', url });
      setUrl('');
    });
  }

  function addVideo(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      await api.post('/portfolio', { platform: linkPlatform(link), url: link });
      setLink('');
    });
  }

  async function connect(platform: string) {
    await run(async () => {
      const started = await api.post<{ authorize_url: string }>(`/social/connections/${platform}/start`, {});
      window.location.assign(started.authorize_url);
    });
  }

  // Adding by link works only where the platform is open; until then the form would always fail.
  const youtube = platforms.data?.items.find((p) => p.code === 'youtube');
  const closed = platforms.data && !youtube?.available ? <p className="muted">{t('hire.ch.linkOff')}</p> : null;
  // TikTok has its own card.
  const linked = (platforms.data?.items ?? []).filter((p) => p.needs_connection && p.code !== 'tiktok');
  const onTikTok = tiktok.data?.accounts.some((a) => a.status === 'LIVE') ?? false;
  const outcome = result ? RESULTS[result] : undefined;
  const problem = error && linkPlatform(link) === 'tiktok' ? tiktokProblem(error) : null;
  return (
    <>
      <PageHeader title={t('hire.ch.title')} subtitle={t('hire.ch.subtitle')} />
      <div className="content">
        {outcome ? (
          <div className={`notice ${result === 'connected' || result === 'tiktok' ? 'notice--good' : 'notice--warn'}`} role="status">
            {t(outcome)}
          </div>
        ) : null}
        {ticket ? <div className="notice" role="status">{t('tt.finishing')}</div> : null}
        {error ? (problem ? <p className="notice notice--warn" role="alert">{t(problem)}</p> : <ErrorState error={error} />) : null}
        {channels.error ? <ErrorState error={channels.error} onRetry={channels.reload} /> : null}
        <div className="grid2">
          <Card title={t('hire.ch.add')}>
            {closed ?? (
            <form onSubmit={addChannel}>
              <label className="field">
                <span className="field__label">{t('hire.ch.link')}</span>
                <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="youtube.com/@yourchannel" required />
              </label>
              <button className="btn btn--primary" type="submit">{t('hire.ch.addButton')}</button>
            </form>
            )}
            {!closed && channels.data && !channels.data.items.some((c) => c.platform !== 'tiktok') ? <p className="muted">{t('hire.ch.empty')}</p> : null}
            {channels.data?.items.filter((c) => c.platform !== 'tiktok').map((c) => (
              <div key={c.id} className="notice" style={{ flexWrap: 'wrap' }}>
                <strong>{c.title ?? c.url}</strong>{' '}
                <Chip
                  label={t(c.status === 'VERIFIED' ? 'hire.ch.verified' : 'hire.ch.pending')}
                  tone={c.status === 'VERIFIED' ? 'good' : 'warn'}
                />
                <p>
                  {platformName(c.platform)}
                  {c.followers !== null ? ` · ${count(c.followers, locale)} ${t('hire.ch.followers')}` : ''}
                </p>
                {c.ownership_code ? (
                  <>
                    <p>{t('hire.ch.code')}: <code>{c.ownership_code}</code></p>
                    <p>{c.ownership_how_to?.[locale]}</p>
                    <label className="field">
                      <span className="field__label">{t('hire.ch.videoLink')}</span>
                      <input value={videoUrl} onChange={(e) => setVideoUrl(e.target.value)} />
                    </label>
                    <button
                      className="btn btn--primary btn--sm"
                      type="button"
                      onClick={() =>
                        void run(() =>
                          api.post(`/social/channels/${c.id}/verify-ownership`, videoUrl ? { video_url: videoUrl } : {}),
                        )
                      }
                    >
                      {t('hire.ch.verify')}
                    </button>{' '}
                  </>
                ) : null}
                <button
                  className="btn btn--ghost btn--sm"
                  type="button"
                  onClick={() => void run(() => api.delete(`/social/channels/${c.id}`))}
                >
                  {t('hire.ch.remove')}
                </button>
              </div>
            ))}
          </Card>
          <Card title={t('hire.ch.connections')}>
            {connections.data?.items.filter((c) => c.platform !== 'tiktok').map((c) => (
              <p key={c.id}>
                {platformName(c.platform)} · {c.account_name}{' '}
                {c.status === 'EXPIRED' ? <Chip label={t('hire.ch.expired')} tone="warn" /> : null}{' '}
                <button
                  className="btn btn--ghost btn--sm"
                  type="button"
                  onClick={() => void run(() => api.delete(`/social/connections/${c.id}`))}
                >
                  {t('hire.ch.disconnect')}
                </button>
              </p>
            ))}
            {linked.map((p) =>
              p.available ? (
                <button key={p.code} className="btn btn--sm" type="button" onClick={() => void connect(p.code)}>
                  {t('hire.ch.connect', { name: p.name })}
                </button>
              ) : (
                <p key={p.code} className="muted">{t('hire.ch.notYet', { name: p.name })}</p>
              ),
            )}
          </Card>
        </div>
        <TikTokCard overview={tiktok} onConnect={() => void connect('tiktok')} onChanged={reloadAll} />
        <Card title={t('hire.pf.title')}>
          <p className="muted">{t('hire.pf.sub')}</p>
          <VideoLinkForm
            closed={closed && !onTikTok ? closed : null}
            hint={onTikTok ? (closed ? 'tt.linkHintTiktok' : 'tt.linkHint') : tiktok.data?.available ? 'tt.linkHintYoutube' : null}
            placeholder={onTikTok ? 'tiktok.com/@you/video/…' : 'youtu.be/…'}
            value={link}
            onChange={setLink}
            onSubmit={addVideo}
          />
          {portfolio.error ? <ErrorState error={portfolio.error} onRetry={portfolio.reload} /> : null}
          {!portfolio.data && !portfolio.error ? <LoadingBlock rows={3} columns={3} /> : null}
          {portfolio.data && !portfolio.data.items.length ? <EmptyState title={t('hire.pf.empty')} /> : null}
          {portfolio.data?.items.length ? (
            <div className="tablewrap" tabIndex={0}>
              <table className={`table ${styles.works}`}>
                <tbody>
                  {portfolio.data.items.map((item) => (
                    <tr key={item.id}>
                      <td>
                        {safeUrl(item.cover_url) ? (
                          // eslint-disable-next-line @next/next/no-img-element
                          <img className={styles.thumb} src={safeUrl(item.cover_url) ?? ''} alt="" loading="lazy" referrerPolicy="no-referrer" />
                        ) : null}
                        <a href={item.url} target="_blank" rel="noopener noreferrer">{item.title ?? (item.platform === 'tiktok' ? t('tt.post') : item.url)}</a>
                        <span className="muted"> · {platformName(item.platform)}</span>
                        {!item.available ? <> <Chip label={t('hire.pf.gone')} tone="warn" /></> : null}
                      </td>
                      <td>
                        {item.views !== null && item.source_level !== 'L0'
                          ? `${count(item.views, locale)} ${t(viewsLabel(item.platform, item.source_level))}`
                          : '—'}
                      </td>
                      <td>
                        <button
                          className="btn btn--ghost btn--sm"
                          type="button"
                          onClick={() => void run(() => api.patch(`/portfolio/${item.id}`, { featured: !item.featured }))}
                        >
                          {t(item.featured ? 'hire.pf.unfeature' : 'hire.pf.feature')}
                        </button>
                        <button
                          className="btn btn--ghost btn--sm"
                          type="button"
                          onClick={() => void run(() => api.patch(`/portfolio/${item.id}`, { hidden: !item.hidden }))}
                        >
                          {t(item.hidden ? 'hire.pf.show' : 'hire.pf.hide')}
                        </button>
                        {item.platform === 'tiktok' ? (
                          <>
                            <button className="btn btn--ghost btn--sm" type="button" onClick={() => setNumbersOf(item)}>
                              {t('tt.numbers')}
                            </button>
                            <button
                              className="btn btn--ghost btn--sm"
                              type="button"
                              onClick={() => void run(() => api.delete(`/portfolio/${item.id}`))}
                            >
                              {t('tt.remove')}
                            </button>
                          </>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </Card>
      </div>
      {numbersOf ? (
        <Drawer title={t('tt.perf.title')} onClose={() => setNumbersOf(null)} wide>
          <PerformancePanel path={`/portfolio/${numbersOf.id}/performance`} />
        </Drawer>
      ) : null}
    </>
  );
}
