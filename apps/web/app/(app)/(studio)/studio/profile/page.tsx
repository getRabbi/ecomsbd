'use client';

// Q-1 item 4: this screen's strings load with it.
import '@/lib/network-screen-register';
import '@/lib/studio-final-register';
import '@/components/studio/studio.css';
import Link from 'next/link';
import { Suspense, useState, type FormEvent } from 'react';

import { ChipPicker } from '@/components/market/ChipPicker';
import { SetupCard } from '@/components/setup/SetupCard';
import { IntroCard } from '@/components/market-v2/IntroCard';
import { Icon } from '@/components/icons';
import { useNetworkAccess } from '@/components/network/Access';
import { NetAvatar } from '@/components/network/CreatorCards';
import { PageHeader } from '@/components/shell';
import { Holding, useAddress } from '@/components/studio/parts';
import { ProfileCard, ProfileChannels, ProfileRates, ProfileScore } from '@/components/studio/ProfileOverview';
import { Standing } from '@/components/studio/Standing';
import { Card, ErrorState } from '@/components/ui';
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
 * The creator's profile (§5.3.9), as a brand reads it: who they are, their channels and
 * prices, and what is left to 100%. `?edit=1` is the form (Back leaves it). Counts a creator
 * wrote are theirs until they are checked. Which numbers the public page shows is in
 * Settings, under Profile visibility.
 */
export default function StudioProfilePage() {
  return (
    <Suspense fallback={null}>
      <Profile />
    </Suspense>
  );
}

function Profile() {
  const { t } = useSession();
  const { params, open, close } = useAddress();
  const profile = useApi<CreatorProfileView>('/market/creator/profile');
  const channels = useApi<{ items: ChannelView[] }>('/market/creator/channels');
  const access = useNetworkAccess();
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const data = profile.data;
  const editing = params.get('edit') !== null;
  const basics = data !== null && data !== undefined && data.next_step !== 'DONE';

  async function run(work: () => Promise<unknown>) {
    setError(null);
    setSaved(false);
    try {
      await work();
      setSaved(true);
      profile.reload();
      channels.reload();
      access.reload();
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

  const page = hasPublicPage(data);
  return (
    <>
      <PageHeader
        title={t('nav.profile')}
        actions={
          page && access.data?.approved && data?.handle ? (
            <a className="btn" href={`${SITE}/@${data.handle}`} target="_blank" rel="noopener noreferrer" data-testid="view-as-seller">
              {t('pf.asBrand')}
            </a>
          ) : undefined
        }
      />
      <div className="content sf-page">
        {profile.error && !data ? <ErrorState error={profile.error} onRetry={profile.reload} /> : null}
        {error ? <ErrorState error={error} /> : null}
        {data && !page ? (
          <p className="notice" role="note" data-testid="private-profile">
            {t('mkt.profile.private')}
          </p>
        ) : null}
        {/* Until the four first steps are done: where the creator stopped, and back in. */}
        {data && basics ? (
          <div id="start">
            <SetupCard next={data.next_step} />
          </div>
        ) : null}
        {!data && !profile.error ? <Holding height={520} /> : null}
        {data && editing ? (
          <>
            <button type="button" className="sf-link sf-back" onClick={() => close('edit')}>
              ← {t('pf.back')}
            </button>
            <ProfileForm
              key={JSON.stringify([data.handle, data.display_name, data.bio_en, data.bio_bn, data.niches, data.audience_districts])}
              initial={data}
              saved={saved}
              onPhoto={setPhoto}
              onSave={(changes) => void run(() => api.patch('/market/creator/profile', changes))}
            />
          </>
        ) : null}
        {data && !editing ? (
          <div className="sf-two sf-two--profile">
            <div className="sf-block">
              <ProfileCard
                profile={data}
                onEdit={() => {
                  setSaved(false);
                  open('edit');
                }}
              />
              <ProfileChannels links={channels.data?.items ?? []}>
                <OwnLinks channels={channels.data?.items ?? []} run={run} />
              </ProfileChannels>
              <ProfileRates />
              <div id="intro">
                <IntroCard profile={data} onChange={() => (profile.reload(), access.reload())} />
              </div>
            </div>
            <div className="sf-block sf-first">
              {access.data ? <Standing access={access.data} next={data.next_step} /> : null}
              {access.data?.setup ? <ProfileScore setup={access.data.setup} basics={basics} /> : null}
              {/* The phone's bar has no Settings. */}
              <Link className="sf-card sf-go sf-narrow" href="/studio/settings">
                <Icon name="settings" />
                <b className="sf-grow">{t('nav.settings')}</b>
                <span aria-hidden="true">›</span>
              </Link>
            </div>
          </div>
        ) : null}
      </div>
    </>
  );
}

/** Links the creator wrote down (nobody has checked them): see, remove, add. */
function OwnLinks({ channels, run }: { channels: ChannelView[]; run: (work: () => Promise<unknown>) => Promise<void> }) {
  const { t, locale } = useSession();
  const [platform, setPlatform] = useState<string>(CHANNEL_PLATFORMS[0]);
  const [url, setUrl] = useState('');
  const [followers, setFollowers] = useState('');
  const count = (value: number) => new Intl.NumberFormat(locale === 'bn' ? 'bn-BD' : 'en-BD').format(value);

  function add(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      await api.post('/market/creator/channels', { platform, url, followers_declared: Number(followers) || 0 });
      setUrl('');
      setFollowers('');
    });
  }

  return (
    <details className="sf-more" data-testid="own-links">
      <summary>{t('pf.links')}</summary>
      <p className="sf-soft">{t('sc.byHandHint')}</p>
      {channels.map((channel) => (
        <div className="row" key={channel.id}>
          <span>
            <strong>{platformName(channel.platform.toLowerCase())}</strong>{' '}
            <span className="table__sub">
              {channel.url} · {count(channel.followers_verified ?? channel.followers_declared)} (
              {channel.verified ? t('mkt.profile.verified') : t('mkt.profile.declared')})
            </span>
          </span>
          <button type="button" className="btn btn--ghost btn--sm" onClick={() => void run(() => api.delete(`/market/creator/channels/${channel.id}`))}>
            {t('mkt.profile.remove')}
          </button>
        </div>
      ))}
      <form onSubmit={add} className="sf-fields">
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
        <button className="sf-btn" type="submit">
          {t('pf.addLink')}
        </button>
      </form>
    </details>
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
    <Card title={t('pf.edit')}>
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
