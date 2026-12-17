'use client';

import { useSearchParams } from 'next/navigation';
import { Suspense, useState, type FormEvent } from 'react';

import { PageHeader } from '@/components/shell';
import { Card, Chip, EmptyState, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import { count, platformName } from '@/lib/channel';
import type { PlatformStatus, PortfolioItemView, SocialChannelView, SocialConnectionView } from '@/lib/hire';
import type { StringKey } from '@/lib/i18n';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

const RESULTS = ['connected', 'declined', 'expired', 'failed'];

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
  const result = useSearchParams().get('social');
  const channels = useApi<{ items: SocialChannelView[] }>('/social/channels');
  const platforms = useApi<{ items: PlatformStatus[] }>('/social/platforms');
  const connections = useApi<{ items: SocialConnectionView[] }>('/social/connections');
  const portfolio = useApi<{ items: PortfolioItemView[] }>('/portfolio');
  const [url, setUrl] = useState('');
  const [videoUrl, setVideoUrl] = useState('');
  const [link, setLink] = useState('');
  const [error, setError] = useState<unknown>(null);

  async function run(work: () => Promise<unknown>) {
    setError(null);
    try {
      await work();
      channels.reload();
      connections.reload();
      portfolio.reload();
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
      await api.post('/portfolio', { platform: 'youtube', url: link });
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
  const linked = (platforms.data?.items ?? []).filter((p) => p.needs_connection);
  return (
    <>
      <PageHeader title={t('hire.ch.title')} subtitle={t('hire.ch.subtitle')} />
      <div className="content">
        {result && RESULTS.includes(result) ? (
          <div className={`notice ${result === 'connected' ? 'notice--good' : 'notice--warn'}`}>
            {t(`hire.ch.result.${result}` as StringKey)}
          </div>
        ) : null}
        {error ? <ErrorState error={error} /> : null}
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
            {!closed && channels.data && !channels.data.items.length ? <p className="muted">{t('hire.ch.empty')}</p> : null}
            {channels.data?.items.map((c) => (
              <div key={c.id} className="notice">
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
            {connections.data?.items.map((c) => (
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
        <Card title={t('hire.pf.title')}>
          <p className="muted">{t('hire.pf.sub')}</p>
          {closed ?? (
          <form onSubmit={addVideo}>
            <label className="field">
              <span className="field__label">{t('hire.pf.addLink')}</span>
              <input value={link} onChange={(e) => setLink(e.target.value)} placeholder="youtu.be/…" required />
            </label>
            <button className="btn" type="submit">{t('hire.ch.addButton')}</button>
          </form>
          )}
          {portfolio.error ? <ErrorState error={portfolio.error} onRetry={portfolio.reload} /> : null}
          {!portfolio.data && !portfolio.error ? <LoadingBlock rows={3} columns={3} /> : null}
          {portfolio.data && !portfolio.data.items.length ? <EmptyState title={t('hire.pf.empty')} /> : null}
          {portfolio.data?.items.length ? (
            <div className="tablewrap" tabIndex={0}>
              <table className="table">
                <tbody>
                  {portfolio.data.items.map((item) => (
                    <tr key={item.id}>
                      <td>
                        <a href={item.url} target="_blank" rel="noopener noreferrer">{item.title ?? item.url}</a>
                        {!item.available ? <> <Chip label={t('hire.pf.gone')} tone="warn" /></> : null}
                      </td>
                      <td>
                        {item.views !== null && item.source_level !== 'L0'
                          ? `${count(item.views, locale)} ${t('hire.pf.views')}`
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
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
        </Card>
      </div>
    </>
  );
}
