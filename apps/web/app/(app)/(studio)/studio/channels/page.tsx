'use client';

import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';

import { PageHeader } from '@/components/shell';
import { ConnectAccounts } from '@/components/social/ConnectAccounts';
import { PerformancePanel } from '@/components/tiktok/PerformancePanel';
import styles from '@/components/tiktok/tiktok.module.css';
import { TikTokAccountCard } from '@/components/tiktok/TikTokCard';
import { Card, Chip, Drawer, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import { count, platformName } from '@/lib/channel';
import type { PortfolioItemView, SocialChannelView } from '@/lib/hire';
import type { CreatorProfileView } from '@/lib/market';
import { useSession } from '@/lib/session';
import { loginResult, type FinishAnswer, type SocialAccounts } from '@/lib/social';
import { linkPlatform, safeUrl, tiktokProblem, viewsLabel, type TikTokOverview } from '@/lib/tiktok';
import { useApi } from '@/lib/useApi';

/** A ticket works once: React may run an effect twice, and Back may show the address again. */
const usedTickets = new Set<string>();

/** Add one of my videos by its link. Where no platform is open, its note stands here instead. */
function VideoLinkForm({
  closed, value, onChange, onSubmit,
}: {
  closed: ReactNode;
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
            <input value={value} onChange={(e) => onChange(e.target.value)} placeholder="https://…" required />
            <span className="muted">{t('sc.linkHint')}</span>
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
  const accounts = useApi<SocialAccounts>('/social/accounts');
  // Only after connecting: a creator who is still setting up goes on from here.
  const profile = useApi<CreatorProfileView>(result === 'connected' ? '/market/creator/profile' : null);
  const portfolio = useApi<{ items: PortfolioItemView[] }>('/portfolio');
  const tiktok = useApi<TikTokOverview>('/social/tiktok');
  const [numbersOf, setNumbersOf] = useState<PortfolioItemView | null>(null);
  const [url, setUrl] = useState('');
  const [videoUrl, setVideoUrl] = useState('');
  const [link, setLink] = useState('');
  const [error, setError] = useState<unknown>(null);

  function reloadAll() {
    channels.reload();
    accounts.reload();
    portfolio.reload();
    tiktok.reload();
  }
  const reload = useRef(reloadAll);
  useEffect(() => {
    reload.current = reloadAll;
  });

  // Back from the platform's login: this signed-in session, and no other, finishes it.
  useEffect(() => {
    if (!ticket || usedTickets.has(ticket)) return;
    usedTickets.add(ticket);
    void (async () => {
      let done: FinishAnswer = { outcome: 'failed', platform: null, account_ids: [] };
      try {
        done = await api.post<FinishAnswer>('/social/connections/finish', { ticket });
      } catch {
        // The notice says it did not work; the creator can start again.
      }
      window.history.replaceState(null, '', `${window.location.pathname}?social=${done.outcome}${done.platform ? `&on=${done.platform}` : ''}`);
      reload.current();
      if (done.outcome !== 'connected' || done.platform === 'tiktok') return;
      // The newest posts now; without this they come with the next hourly reading.
      await Promise.allSettled(done.account_ids.map((id) => api.post(`/social/accounts/${id}/refresh`, {})));
      reload.current();
    })();
  }, [ticket]);

  /** "Connected" is over once an account is disconnected: the notice goes, also after a reload. */
  function clearResult() {
    if (result) window.history.replaceState(null, '', window.location.pathname);
  }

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

  async function connectTikTok() {
    await run(async () => {
      const started = await api.post<{ authorize_url: string }>('/social/connections/tiktok/start', {});
      window.location.assign(started.authorize_url);
    });
  }

  // Adding by link works only where the platform is open; until then the form would always fail.
  const youtube = accounts.data?.platforms.find((p) => p.code === 'youtube');
  const closed = youtube?.connect === null ? <p className="muted">{t('hire.ch.linkOff')}</p> : null;
  const live = accounts.data?.platforms.some((p) => p.accounts.some((a) => a.state === 'LIVE')) ?? false;
  // Where a channel cannot be connected by signing in, a code in its description proves it.
  const byCode = youtube?.connect === 'code';
  const waiting = channels.data?.items.filter((c) => c.status === 'PENDING') ?? [];
  // TikTok's own card (choosing videos, permissions) in the account's place, never next to it.
  const tiktokCards: Record<string, ReactNode> = {};
  for (const account of tiktok.data?.accounts ?? []) {
    if (!account.profile) continue;
    tiktokCards[account.profile.channel_row_id] = (
      <TikTokAccountCard account={account} canConnect={tiktok.data?.available ?? false} onConnect={() => void connectTikTok()} onChanged={reloadAll} onLeft={clearResult} />
    );
  }
  const outcome = loginResult(result, params.get('on'));
  const problem = error && linkPlatform(link) === 'tiktok' ? tiktokProblem(error) : null;
  return (
    <>
      <PageHeader title={t('hire.ch.title')} subtitle={t('hire.ch.subtitle')} />
      <div className="content">
        {outcome ? (
          <div className={`notice ${outcome.good ? 'notice--good' : 'notice--warn'}`} role="status">
            {t(outcome.key)}
            {profile.data && profile.data.next_step !== 'DONE' ? <> <Link className={styles.link} href="/studio/setup">{t('sc.next')}</Link></> : null}
          </div>
        ) : null}
        {ticket ? <div className="notice" role="status">{t('sc.finishing')}</div> : null}
        {error ? (problem ? <p className="notice notice--warn" role="alert">{t(problem)}</p> : <ErrorState error={error} />) : null}
        {channels.error ? <ErrorState error={channels.error} onRetry={channels.reload} /> : null}
        <ConnectAccounts accounts={accounts} manage instead={tiktokCards} onChanged={reloadAll} onLeft={clearResult}>
          {/* Without this read TikTok stands there like the others, but without its controls. */}
          {tiktok.error && !tiktok.data ? <ErrorState error={tiktok.error} onRetry={tiktok.reload} /> : null}
        </ConnectAccounts>
        {byCode || waiting.length ? (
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
            {waiting.map((c) => (
              <div key={c.id} className="notice">
                <strong>{c.title ?? c.url}</strong>{' '}
                <Chip label={t('hire.ch.pending')} tone="warn" />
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
        ) : null}
        <Card title={t('hire.pf.title')}>
          <p className="muted">{t('hire.pf.sub')}</p>
          <VideoLinkForm
            closed={accounts.data && !live ? <p className="muted">{t('sc.linkFirst')}</p> : null}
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
                        <a href={item.url} target="_blank" rel="noopener noreferrer">{item.title || t(item.platform === 'tiktok' ? 'tt.post' : 'sc.post')}</a>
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
