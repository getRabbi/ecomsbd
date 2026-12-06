'use client';

import { useState, type FormEvent } from 'react';

import { PageHeader } from '@/components/shell';
import { Card, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { CHANNEL_PLATFORMS, type ChannelView, type CreatorProfileView } from '@/lib/market';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** The creator's profile and channels (§5.3.9). Counts are declared until support verifies them. */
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
              <input className="input" value={url} required placeholder={t('mkt.onb.url')} onChange={(e) => setUrl(e.target.value)} />
              <input
                className="input"
                inputMode="numeric"
                value={followers}
                placeholder={t('mkt.onb.followers')}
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
