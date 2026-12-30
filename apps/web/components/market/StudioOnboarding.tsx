'use client';

import { useState, type FormEvent } from 'react';

import { ChipPicker } from '@/components/market/ChipPicker';
import { ConnectAccounts } from '@/components/social/ConnectAccounts';
import { Card, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { platformName } from '@/lib/channel';
import { CHANNEL_PLATFORMS, DISTRICT_OPTIONS, nicheOptions, type CreatorProfileView, type Niche } from '@/lib/market';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/**
 * Creator onboarding (WP-M1.1, ≤ 60 s): one card per missing step, in the
 * order the API names (handle → niches → channel → districts → terms). Each
 * answer is saved at once, so the phone and the web resume in the same place.
 */
export function StudioOnboarding({ profile, onChanged }: { profile: CreatorProfileView; onChanged: () => void }) {
  const { t, locale } = useSession();
  const niches = useApi<{ niches: Niche[] }>('/market/creator/onboarding');
  const [handle, setHandle] = useState(profile.handle ?? '');
  const [picked, setPicked] = useState<string[]>(profile.niches);
  const [platform, setPlatform] = useState<string>(CHANNEL_PLATFORMS[0]);
  const [url, setUrl] = useState('');
  const [followers, setFollowers] = useState('');
  const [districts, setDistricts] = useState<string[]>(profile.audience_districts);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function save(work: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await work();
      onChanged();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    switch (profile.next_step) {
      case 'HANDLE':
        void save(() => api.patch('/market/creator/profile', { handle }));
        break;
      case 'NICHES':
        void save(() => api.patch('/market/creator/profile', { niches: picked }));
        break;
      case 'CHANNELS':
        void save(() =>
          api.post('/market/creator/channels', { platform, url, followers_declared: Number(followers) || 0 }),
        );
        break;
      case 'DISTRICTS':
        void save(() => api.patch('/market/creator/profile', { audience_districts: districts }));
        break;
      case 'TERMS':
        void save(() => api.post('/market/creator/terms', { version: profile.terms_version }));
        break;
      default:
        break;
    }
  }

  return (
    <>
    {profile.next_step === 'CHANNELS' ? <ConnectAccounts /> : null}
    <Card title={t('mkt.onb.title')}>
      {error ? <ErrorState error={error} /> : null}
      <form onSubmit={submit} style={{ display: 'grid', gap: 12, maxWidth: 640 }} data-testid="studio-onboarding">
        {profile.next_step === 'HANDLE' ? (
          <label style={{ display: 'grid', gap: 6 }}>
            <span>{t('mkt.onb.handle')}</span>
            <input className="input" value={handle} maxLength={24} required onChange={(e) => setHandle(e.target.value.toLowerCase())} />
            <span className="card__hint">{t('mkt.onb.handleHint')}</span>
          </label>
        ) : null}
        {profile.next_step === 'NICHES' ? (
          <ChipPicker legend={t('mkt.onb.niches')} options={nicheOptions(niches.data?.niches, locale)} picked={picked} onChange={setPicked} />
        ) : null}
        {profile.next_step === 'CHANNELS' ? (
          <>
            <span>{t('sc.byHand')}</span>
            <label style={{ display: 'grid', gap: 6 }}>
              <span>{t('mkt.onb.platform')}</span>
              <select className="select" value={platform} onChange={(e) => setPlatform(e.target.value)}>
                {CHANNEL_PLATFORMS.map((item) => (
                  <option key={item} value={item}>
                    {platformName(item.toLowerCase())}
                  </option>
                ))}
              </select>
            </label>
            <label style={{ display: 'grid', gap: 6 }}>
              <span>{t('mkt.onb.url')}</span>
              <input className="input" value={url} required maxLength={300} onChange={(e) => setUrl(e.target.value)} />
            </label>
            <label style={{ display: 'grid', gap: 6 }}>
              <span>{t('mkt.onb.followers')}</span>
              <input className="input" inputMode="numeric" value={followers} onChange={(e) => setFollowers(e.target.value.replace(/\D/g, ''))} />
            </label>
          </>
        ) : null}
        {profile.next_step === 'DISTRICTS' ? (
          <ChipPicker legend={t('mkt.onb.districts')} options={DISTRICT_OPTIONS} picked={districts} onChange={setDistricts} />
        ) : null}
        {profile.next_step === 'TERMS' ? <p>{t('mkt.onb.terms')}</p> : null}
        <div>
          <button
            className="btn btn--primary"
            type="submit"
            disabled={
              busy ||
              (profile.next_step === 'NICHES' && picked.length < 3) ||
              (profile.next_step === 'DISTRICTS' && districts.length === 0)
            }
          >
            {profile.next_step === 'TERMS' ? t('mkt.onb.accept') : t('mkt.onb.next')}
          </button>
        </div>
      </form>
    </Card>
    </>
  );
}
