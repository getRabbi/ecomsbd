'use client';

import dynamic from 'next/dynamic';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useState, type ReactNode } from 'react';

import { Display, ProfileCard } from '@/components/AccountParts';
import { AccountSecurity, PrivacyData } from '@/components/AccountSettings';
import { Switch } from '@/components/glass/Switch';
import { FeedSettings } from '@/components/market/StudioFeed';
import { LeaderboardCard } from '@/components/market/TrustViews';
import { PageHeader } from '@/components/shell';
import { Card, ErrorState, LocaleToggle } from '@/components/ui';
import { api } from '@/lib/api';
import { SETTINGS_SECTIONS, settingsSection, type SettingsSection } from '@/lib/app-settings';
import type { StringKey } from '@/lib/i18n';
import type { NetworkAccess } from '@/lib/personas';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** The Studio's own pages; a shop never loads them. */
const PayoutMethod = dynamic(() => import('@/components/studio/PayoutMethod').then((m) => m.PayoutMethod));
const SettingsHome = dynamic(() => import('@/components/studio/SettingsHome').then((m) => m.SettingsHome));
const GetVerified = dynamic(() => import('@/components/studio/GetVerified').then((m) => m.GetVerified));

const HREF = '/studio/settings';

/**
 * D5 + R2 F5: the Studio's Settings (`/studio/settings`) as one page with a section list
 * (`?s=`): a side list on a desktop, the list then the section on a phone. Every section
 * saves through an API (Q-1: name/phone `PATCH /account/profile`, email via Supabase's
 * confirm link). The shop's Settings are `components/seller/settings`.
 */
export function AppSettings() {
  return (
    <Suspense fallback={null}>
      <SettingsPage />
    </Suspense>
  );
}

function SettingsPage() {
  const { t } = useSession();
  const chosen = settingsSection(useSearchParams().get('s'));
  // Studio final: four groups first; these two are pages of their own, as in the design.
  if (!chosen) return <SettingsHome />;
  if (chosen === 'receive') return <PayoutMethod />;
  if (chosen === 'verification') return <GetVerified />;
  return (
    <>
      <PageHeader title={t('acct.title')} subtitle={t('acct.subtitleStudio')} />
      <div className="content">
        <div className="settingspage" data-open="true" data-alone data-testid="settings-studio">
          <nav className="settingspage__list card" aria-label={t('acct.title')}>
            {SETTINGS_SECTIONS.map((section) => (
              <Link
                key={section}
                href={`${HREF}?s=${section}`}
                className="settingspage__item"
                aria-current={section === chosen ? 'page' : undefined}
                data-testid={`settings-sec-${section}`}
              >
                {t(`set.sec.${section}` as StringKey)}
              </Link>
            ))}
          </nav>
          <section className="settingspage__detail" aria-label={t(`set.sec.${chosen}` as StringKey)}>
            <Link href={HREF} className="btn btn--ghost btn--sm settingspage__back">
              {t('set.back')}
            </Link>
            <h2 className="settingspage__title">{t(`set.sec.${chosen}` as StringKey)}</h2>
            <Section section={chosen} />
          </section>
        </div>
      </div>
    </>
  );
}

function Section({ section }: { section: SettingsSection }) {
  const { t } = useSession();
  switch (section) {
    case 'account':
      return (
        <Stack>
          <ProfileCard backTo={`${HREF}?s=account`} />
          <AccountSecurity />
        </Stack>
      );
    case 'language':
      return <Card title={t('acct.language')} hint={t('acct.languageHint')} actions={<LocaleToggle />} />;
    case 'notifications':
      return <NotificationPrefs />;
    case 'receive':
    case 'verification':
      // Pages of their own (`SettingsPage`).
      return null;
    case 'visibility':
      return (
        <Stack>
          <PublicStats />
          <LeaderboardCard />
        </Stack>
      );
    case 'dealprefs':
      return <FeedSettings open />;
    case 'privacy':
      return <PrivacyData />;
    case 'display':
      return <Display />;
  }
}

function Stack({ children }: { children: ReactNode }) {
  return <div className="stack">{children}</div>;
}

interface Preferences {
  push_enabled: boolean;
  sms_enabled: boolean;
  muted_categories: string[];
  categories: string[];
  quiet_hours_start: number | null;
  quiet_hours_end: number | null;
  push_transport_available: boolean;
}

/** Channels (push, SMS) and what each member is told about (`/account/notification-preferences`). */
function NotificationPrefs() {
  const { t } = useSession();
  const prefs = useApi<Preferences>('/account/notification-preferences');
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const data = prefs.data;

  async function change(patch: Partial<Preferences>) {
    setBusy(true);
    setError(null);
    try {
      await api.patch('/account/notification-preferences', patch);
      prefs.reload();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  if (prefs.error) return <ErrorState error={prefs.error} onRetry={prefs.reload} />;
  if (!data) return null;
  const muted = new Set(data.muted_categories);
  const hours = Array.from({ length: 24 }, (_, hour) => hour);
  const hourSelect = (value: number | null, key: 'quiet_hours_start' | 'quiet_hours_end', label: StringKey) => (
    <label className="field">
      <span className="field__label">{t(label)}</span>
      <select
        className="input"
        value={value ?? ''}
        disabled={busy}
        onChange={(event) => void change({ [key]: event.target.value === '' ? null : Number(event.target.value) })}
      >
        <option value="">{t('set.notif.none')}</option>
        {hours.map((hour) => (
          <option key={hour} value={hour}>
            {String(hour).padStart(2, '0')}:00
          </option>
        ))}
      </select>
    </label>
  );
  return (
    <Stack>
      {error ? <ErrorState error={error} /> : null}
      <Card title={t('set.notif.channels')}>
        <div className="card__body stack">
          {data.push_transport_available ? (
            <Switch checked={data.push_enabled} onChange={(on) => void change({ push_enabled: on })} label={t('set.notif.push')} testId="settings-push" />
          ) : (
            <p className="card__hint">{t('set.notif.pushOff')}</p>
          )}
          <Switch checked={data.sms_enabled} onChange={(on) => void change({ sms_enabled: on })} label={t('set.notif.sms')} testId="settings-sms" />
          <p className="card__hint">{t('set.notif.perEvent')}</p>
        </div>
      </Card>
      <Card title={t('set.notif.inApp')}>
        <div className="card__body stack" data-testid="settings-notif-categories">
          {data.categories.map((category) => (
            <Switch
              key={category}
              checked={!muted.has(category)}
              onChange={(on) => {
                const next = new Set(muted);
                if (on) next.delete(category);
                else next.add(category);
                void change({ muted_categories: [...next] });
              }}
              label={t(`notif.cat.${category}` as StringKey)}
            />
          ))}
        </div>
      </Card>
      <Card title={t('set.notif.quiet')}>
        <div className="card__body formgrid">
          {hourSelect(data.quiet_hours_start, 'quiet_hours_start', 'set.notif.from')}
          {hourSelect(data.quiet_hours_end, 'quiet_hours_end', 'set.notif.to')}
        </div>
      </Card>
    </Stack>
  );
}

/** Which channel numbers the public page shows (`PUT /network/public-stats`). */
function PublicStats() {
  const { t } = useSession();
  const access = useApi<NetworkAccess>('/network/access');
  const [error, setError] = useState<unknown>(null);
  const stats = access.data?.public_stats ?? { followers: true, median_views: true };

  async function set(patch: Partial<typeof stats>) {
    setError(null);
    try {
      await api.put('/network/public-stats', { ...stats, ...patch });
      access.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  return (
    <Card title={t('set.visibility.stats')}>
      <div className="card__body stack" data-testid="settings-public-stats">
        {error ? <ErrorState error={error} /> : null}
        <Switch checked={stats.followers} onChange={(on) => void set({ followers: on })} label={t('set.visibility.followers')} />
        <Switch checked={stats.median_views} onChange={(on) => void set({ median_views: on })} label={t('set.visibility.views')} />
      </div>
    </Card>
  );
}
