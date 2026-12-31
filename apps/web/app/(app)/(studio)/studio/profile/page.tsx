'use client';

import { useState, type FormEvent } from 'react';

import { ChipPicker } from '@/components/market/ChipPicker';
import { StudioOnboarding } from '@/components/market/StudioOnboarding';
import { IntroCard } from '@/components/market-v2/IntroCard';
import { useNetworkAccess } from '@/components/network/Access';
import { NetAvatar } from '@/components/network/CreatorCards';
import { PageHeader } from '@/components/shell';
import { Card, Chip, ErrorState, LoadingBlock } from '@/components/ui';
import { api, upload } from '@/lib/api';
import { platformName } from '@/lib/channel';
import {
  CHANNEL_PLATFORMS,
  DISTRICT_OPTIONS,
  nicheOptions,
  profileChanges,
  type ChannelView,
  type CreatorProfileView,
  type Niche,
  type ProfileDraft,
} from '@/lib/market';
import { hasPublicPage } from '@/lib/market-v2';
import { SITE } from '@/lib/network';
import { photoForm } from '@/lib/photo';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/**
 * The creator's profile and channels (§5.3.9). Counts are declared until support verifies them.
 * WP "Two personas" (B1, B4): the Profile hub (the public preview / "View as
 * seller") and which numbers the public page shows; Q-7: level, channels and rate
 * card are the section's tabs.
 */
export default function StudioProfilePage() {
  const { t, locale } = useSession();
  const profile = useApi<CreatorProfileView>('/market/creator/profile');
  const channels = useApi<{ items: ChannelView[] }>('/market/creator/channels');
  const [platform, setPlatform] = useState<string>(CHANNEL_PLATFORMS[0]);
  const [url, setUrl] = useState('');
  const [followers, setFollowers] = useState('');
  const [error, setError] = useState<unknown>(null);
  // Where "Saved." shows: beside the form's own button (it is long), else at the top.
  const [saved, setSaved] = useState<'form' | 'top' | null>(null);

  async function run(work: () => Promise<unknown>, where: 'form' | 'top' = 'top') {
    setError(null);
    setSaved(null);
    try {
      await work();
      setSaved(where);
      profile.reload();
      channels.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  function setPhoto(file: File | undefined) {
    if (!file) return;
    void run(async () => {
      await upload('/market/creator/profile/photo', await photoForm(file, t('mkt.photoBad')));
    });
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
        {saved === 'top' ? <div className="notice notice--good">{t('mkt.saved')}</div> : null}
        {/* The first questions of a new Studio; Home's setup line leads here. */}
        {profile.data && profile.data.next_step !== 'DONE' ? (
          <div id="start">
            <StudioOnboarding key={profile.data.next_step} profile={profile.data} onChanged={profile.reload} />
          </div>
        ) : null}
        <ProfileHub handle={profile.data?.handle ?? null} open={hasPublicPage(profile.data)} />
        {profile.data ? <IntroCard profile={profile.data} onChange={profile.reload} /> : null}
        <div className="grid2">
          {profile.data ? (
            <ProfileForm
              key={JSON.stringify([
                profile.data.handle,
                profile.data.display_name,
                profile.data.bio_en,
                profile.data.bio_bn,
                profile.data.niches,
                profile.data.audience_districts,
              ])}
              initial={profile.data}
              saved={saved === 'form'}
              onPhoto={setPhoto}
              onSave={(changes) => void run(() => api.patch('/market/creator/profile', changes), 'form')}
            />
          ) : null}
          {!profile.data && !profile.error ? <LoadingBlock rows={4} columns={1} /> : null}
          <Card title={t('mkt.profile.channels')}>
            {!channels.data && !channels.error ? <LoadingBlock rows={2} columns={2} /> : null}
            {(channels.data?.items ?? []).map((channel) => (
              <div className="row" key={channel.id}>
                <span>
                  <strong>{platformName(channel.platform.toLowerCase())}</strong>{' '}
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
                    {platformName(item.toLowerCase())}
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
  saved,
  onPhoto,
  onSave,
}: {
  initial: CreatorProfileView;
  saved: boolean;
  onPhoto: (file: File | undefined) => void;
  onSave: (changes: Partial<ProfileDraft>) => void;
}) {
  const { t, locale } = useSession();
  const list = useApi<{ niches: Niche[] }>('/market/creator/onboarding');
  const [handle, setHandle] = useState(initial.handle ?? '');
  const [niches, setNiches] = useState<string[]>(initial.niches);
  const [districts, setDistricts] = useState<string[]>(initial.audience_districts);
  const [name, setName] = useState(initial.display_name);
  const [bioEn, setBioEn] = useState(initial.bio_en ?? '');
  const [bioBn, setBioBn] = useState(initial.bio_bn ?? '');

  function submit(event: FormEvent) {
    event.preventDefault();
    onSave(
      profileChanges(initial, { handle, display_name: name, bio_en: bioEn, bio_bn: bioBn, niches, audience_districts: districts }),
    );
  }

  return (
    <Card title={t('mkt.profile.title')}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 12 }} data-testid="profile-photo">
        <NetAvatar name={initial.display_name} url={initial.avatar_url} large />
        <span>
          <label className="btn btn--sm">
            {t(initial.avatar_url ? 'mkt.profile.photoChange' : 'mkt.profile.photoAdd')}
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              hidden
              aria-label={t('mkt.profile.photo')}
              onChange={(e) => {
                onPhoto(e.target.files?.[0]);
                e.target.value = '';
              }}
            />
          </label>
          <span className="card__hint" style={{ display: 'block', marginTop: 6 }}>
            {t('mkt.profile.photoHint')}
          </span>
        </span>
      </div>
      <form onSubmit={submit} style={{ display: 'grid', gap: 12 }}>
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.studio.createName')}</span>
          <input className="input" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
        </label>
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.profile.handle')}</span>
          <input
            className="input"
            value={handle}
            maxLength={24}
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            onChange={(e) => setHandle(e.target.value.toLowerCase())}
            data-testid="profile-handle"
          />
          <span className="card__hint">{t('mkt.profile.handleHint')}</span>
        </label>
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.profile.bioEn')}</span>
          <textarea rows={3} maxLength={500} value={bioEn} onChange={(e) => setBioEn(e.target.value)} />
        </label>
        <label style={{ display: 'grid', gap: 6 }}>
          <span>{t('mkt.profile.bioBn')}</span>
          <textarea rows={3} maxLength={500} value={bioBn} onChange={(e) => setBioBn(e.target.value)} />
        </label>
        {list.error ? <ErrorState error={list.error} onRetry={list.reload} /> : null}
        {list.data ? (
          <ChipPicker legend={t('mkt.profile.niches')} options={nicheOptions(list.data.niches, locale)} picked={niches} onChange={setNiches} />
        ) : null}
        <ChipPicker legend={t('mkt.onb.districts')} options={DISTRICT_OPTIONS} picked={districts} onChange={setDistricts} />
        <div>
          <button className="btn btn--primary" type="submit">
            {t('mkt.settings.save')}
          </button>{' '}
          <span role="status">{saved ? t('mkt.saved') : null}</span>
        </div>
      </form>
    </Card>
  );
}

/** `open`: the account may have a public page; a test account never has one (QA-11). */
function ProfileHub({ handle, open }: { handle: string | null; open: boolean }) {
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
          {!open ? (
            <p className="card__hint" role="note" data-testid="private-profile">
              {t('mkt.profile.private')}
            </p>
          ) : approved && handle ? (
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
