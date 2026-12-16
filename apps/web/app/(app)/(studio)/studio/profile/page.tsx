'use client';

import Link from 'next/link';
import { useState, type FormEvent } from 'react';

import { useNetworkAccess } from '@/components/network/Access';
import { PageHeader } from '@/components/shell';
import { Card, Chip, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { CHANNEL_PLATFORMS, type ChannelView, type CreatorProfileView } from '@/lib/market';
import { SITE } from '@/lib/network';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/**
 * The creator's profile and channels (§5.3.9). Counts are declared until support verifies them.
 * WP "Two personas" (B1, B4): the Profile hub (connected accounts, rate card and
 * media kit, level, the public preview / "View as seller") and which numbers the
 * public page shows.
 */
export default function StudioProfilePage() {
  const { t, locale } = useSession();
  const profile = useApi<CreatorProfileView>('/market/creator/profile');
  const channels = useApi<{ items: ChannelView[] }>('/market/creator/channels');
  const [platform, setPlatform] = useState<string>(CHANNEL_PLATFORMS[0]);
  const [url, setUrl] = useState('');
  const [followers, setFollowers] = useState('');
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);

  async function run(work: () => Promise<unknown>) {
    setError(null);
    setSaved(false);
    try {
      await work();
      setSaved(true);
      profile.reload();
      channels.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  function addChannel(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      await api.post('/market/creator/channels', { platform, url, followers_declared: Number(followers) || 0 });
      setUrl('');
      setFollowers('');
    });
  }

  const count = (value: number) => new Intl.NumberFormat(locale === 'bn' ? 'bn-BD' : 'en-BD').format(value);

  return (
    <>
      <PageHeader title={t('mkt.profile.title')} subtitle={profile.data?.handle ? `@${profile.data.handle}` : undefined} />
      <div className="content">
        {profile.error ? <ErrorState error={profile.error} onRetry={profile.reload} /> : null}
        {error ? <ErrorState error={error} /> : null}
        {saved ? <div className="notice notice--good">{t('mkt.saved')}</div> : null}
        <ProfileHub handle={profile.data?.handle ?? null} />
        <div className="grid2">
          {profile.data ? (
            <ProfileForm
              key={`${profile.data.display_name}|${profile.data.bio_en}|${profile.data.bio_bn}`}
              initial={profile.data}
              onSave={(changes) => void run(() => api.patch('/market/creator/profile', changes))}
            />
          ) : null}
          <Card title={t('mkt.profile.channels')}>
            {(channels.data?.items ?? []).map((channel) => (
              <div className="row" key={channel.id}>
                <span>
                  <strong>{channel.platform.replace('_', ' ').toLowerCase()}</strong>{' '}
                  <span className="table__sub">
                    {channel.url} · {count(channel.followers_verified ?? channel.followers_declared)}{' '}
                    ({channel.verified ? t('mkt.profile.verified') : t('mkt.profile.declared')})
                  </span>
                </span>
                <button
                  type="button"
                  className="btn btn--ghost btn--sm"
                  onClick={() => void run(() => api.delete(`/market/creator/channels/${channel.id}`))}
                >
                  {t('mkt.profile.remove')}
                </button>
              </div>
            ))}
            <form onSubmit={addChannel} style={{ display: 'grid', gap: 8, marginTop: 12 }}>
              <select className="select" value={platform} onChange={(e) => setPlatform(e.target.value)} aria-label={t('mkt.onb.platform')}>
                {CHANNEL_PLATFORMS.map((item) => (
                  <option key={item} value={item}>
                    {item.replace('_', ' ').toLowerCase()}
                  </option>
                ))}
              </select>
              <input className="input" value={url} required placeholder={t('mkt.onb.url')} aria-label={t('mkt.onb.url')} onChange={(e) => setUrl(e.target.value)} />
              <input
                className="input"
                inputMode="numeric"
                value={followers}
                placeholder={t('mkt.onb.followers')}
                aria-label={t('mkt.onb.followers')}
                onChange={(e) => setFollowers(e.target.value.replace(/\D/g, ''))}
              />
              <div>
                <button className="btn" type="submit">
                  {t('mkt.profile.add')}
                </button>
              </div>
            </form>
          </Card>
        </div>
      </div>
    </>
  );
}

/** Seeded once from the loaded profile; a reload remounts it with the saved values. */
function ProfileForm({
  initial,
  onSave,
}: {
  initial: CreatorProfileView;
  onSave: (changes: Record<string, string>) => void;
}) {
  const { t } = useSession();
  const [name, setName] = useState(initial.display_name);
  const [bioEn, setBioEn] = useState(initial.bio_en ?? '');
  const [bioBn, setBioBn] = useState(initial.bio_bn ?? '');

  function submit(event: FormEvent) {
    event.preventDefault();
    onSave({ display_name: name, bio_en: bioEn, bio_bn: bioBn });
  }

  return (
    <Card title={t('mkt.profile.title')}>
      <form onSubmit={submit} style={{ display: 'grid', gap: 12 }}>
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.studio.createName')}</span>
          <input className="input" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
        </label>
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.profile.bioEn')}</span>
          <textarea rows={3} maxLength={500} value={bioEn} onChange={(e) => setBioEn(e.target.value)} />
        </label>
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.profile.bioBn')}</span>
          <textarea rows={3} maxLength={500} value={bioBn} onChange={(e) => setBioBn(e.target.value)} />
        </label>
        <div>
          <button className="btn btn--primary" type="submit">
            {t('mkt.settings.save')}
          </button>
        </div>
      </form>
    </Card>
  );
}

function ProfileHub({ handle }: { handle: string | null }) {
  const { t } = useSession();
  const access = useNetworkAccess();
  const [stats, setStats] = useState<{ followers: boolean; median_views: boolean } | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [noted, setNoted] = useState(false);
  const shown = stats ?? access.data?.public_stats ?? { followers: true, median_views: true };
  const approved = access.data?.approved === true;

  async function change(next: { followers: boolean; median_views: boolean }) {
    setStats(next);
    setNoted(false);
    setError(null);
    try {
      await api.put('/network/public-stats', next);
      setNoted(true);
    } catch (caught) {
      setError(caught);
    }
  }

  return (
    <div className="grid2" data-testid="profile-hub">
      <Card title={t('nav.profile')} hint={t('net.profile.subtitle')}>
        <div className="toolbar">
          <Link href="/studio/channels" className="btn btn--sm">
            {t('net.profile.channels')}
          </Link>
          <Link href="/studio/rate-card" className="btn btn--sm">
            {t('net.profile.rateCard')}
          </Link>
          <Link href="/studio/level" className="btn btn--sm">
            {t('net.profile.level')}
          </Link>
          {approved && handle ? (
            <a className="btn btn--sm btn--primary" href={`${SITE}/@${handle}`} target="_blank" rel="noopener noreferrer" data-testid="view-as-seller">
              {t('net.home.viewAsSeller')}
            </a>
          ) : (
            <Chip label={`${t('net.profile.preview')} · ${t('net.cr.locked')}`} />
          )}
        </div>
      </Card>
      <Card title={t('net.home.publicStats')}>
        {error ? <ErrorState error={error} /> : null}
        <label className="choice">
          <input
            type="checkbox"
            checked={shown.followers}
            onChange={(event) => void change({ ...shown, followers: event.target.checked })}
            data-testid="public-followers"
          />{' '}
          {t('net.home.showFollowers')}
        </label>
        <label className="choice">
          <input
            type="checkbox"
            checked={shown.median_views}
            onChange={(event) => void change({ ...shown, median_views: event.target.checked })}
          />{' '}
          {t('net.home.showViews')}
        </label>
        {noted ? <p className="card__hint">{t('net.home.savedStats')}</p> : null}
      </Card>
    </div>
  );
}
