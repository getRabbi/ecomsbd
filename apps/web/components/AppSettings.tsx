'use client';

import dynamic from 'next/dynamic';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useState, type FormEvent, type ReactNode } from 'react';

import { AccountSecurity, PrivacyData } from '@/components/AccountSettings';
import { Switch } from '@/components/glass/Switch';
import { FeedSettings } from '@/components/market/StudioFeed';
import { LeaderboardCard } from '@/components/market/TrustViews';
import { VerificationCard } from '@/components/network/Verification';
import { PageHeader } from '@/components/shell';
import { Card, ErrorState, LocaleToggle } from '@/components/ui';
import { api } from '@/lib/api';
import { errorMessage } from '@/lib/orders';
import { getSupabase } from '@/lib/supabase';
import { percentToBps, SETTINGS_SECTIONS, settingsSection, type SettingsApp, type SettingsSection } from '@/lib/app-settings';
import { mayEditShopProfile } from '@/lib/features';
import type { StringKey } from '@/lib/i18n';
import type { MarketSettings } from '@/lib/market';
import type { NetworkAccess } from '@/lib/personas';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

/** The Studio's own pages; a shop never loads them. */
const PayoutMethod = dynamic(() => import('@/components/studio/PayoutMethod').then((m) => m.PayoutMethod));
const SettingsHome = dynamic(() => import('@/components/studio/SettingsHome').then((m) => m.SettingsHome));
const GetVerified = dynamic(() => import('@/components/studio/GetVerified').then((m) => m.GetVerified));

const SETTINGS_HREF: Record<SettingsApp, string> = { network: '/creators/account', studio: '/studio/settings' };

/**
 * D4/D5 + R2 F5: Settings of the Network (`/creators/account`) and the Studio
 * (`/studio/settings`) as one page with a section list (`?s=`): a side list on a
 * desktop, the list then the section on a phone. Every section saves through an
 * API (Q-1: name/phone `PATCH /account/profile`, email via Supabase's confirm
 * link, default approval and the statement note on `/market/settings`). The
 * Workstation keeps its own Settings (`/settings`), named in one line (D2).
 */
export function AppSettings({ app }: { app: SettingsApp }) {
  return (
    <Suspense fallback={null}>
      <SettingsPage app={app} />
    </Suspense>
  );
}

function SettingsPage({ app }: { app: SettingsApp }) {
  const { t } = useSession();
  const chosen = settingsSection(app, useSearchParams().get('s'));
  const sections = SETTINGS_SECTIONS[app];
  const shown: SettingsSection = chosen ?? sections[0] ?? 'account';
  const base = SETTINGS_HREF[app];
  // Studio final: four groups first; these two are pages of their own, as in the design.
  if (app === 'studio' && !chosen) return <SettingsHome />;
  if (app === 'studio' && chosen === 'receive') return <PayoutMethod />;
  if (app === 'studio' && chosen === 'verification') return <GetVerified />;
  return (
    <>
      <PageHeader title={t('acct.title')} subtitle={t(app === 'studio' ? 'acct.subtitleStudio' : 'acct.subtitle')} />
      <div className="content">
        <div className="settingspage" data-open={chosen ? 'true' : 'false'} data-alone={app === 'studio' || undefined} data-testid={`settings-${app}`}>
          <nav className="settingspage__list card" aria-label={t('acct.title')}>
            {sections.map((section) => (
              <Link
                key={section}
                href={`${base}?s=${section}`}
                className="settingspage__item"
                aria-current={section === shown ? 'page' : undefined}
                data-testid={`settings-sec-${section}`}
              >
                {t(`set.sec.${section}` as StringKey)}
              </Link>
            ))}
          </nav>
          <section className="settingspage__detail" aria-label={t(`set.sec.${shown}` as StringKey)}>
            <Link href={base} className="btn btn--ghost btn--sm settingspage__back">
              {t('set.back')}
            </Link>
            <h2 className="settingspage__title">{t(`set.sec.${shown}` as StringKey)}</h2>
            <Section app={app} section={shown} />
          </section>
        </div>
      </div>
    </>
  );
}

function Section({ app, section }: { app: SettingsApp; section: SettingsSection }) {
  const { t } = useSession();
  const { me, can } = useShop();
  switch (section) {
    case 'account':
      return (
        <Stack>
          <ProfileCard app={app} />
          <AccountSecurity />
        </Stack>
      );
    case 'language':
      return <Card title={t('acct.language')} hint={t('acct.languageHint')} actions={<LocaleToggle />} />;
    case 'notifications':
      return <NotificationPrefs />;
    case 'verification':
      return <VerificationCard />;
    case 'team':
      return (
        <Card
          title={t('set.sec.team')}
          hint={t('set.team.body')}
          actions={
            <Link href="/team" className="btn btn--sm">
              {t('set.team.open')}
            </Link>
          }
        />
      );
    case 'deals':
      return <DealDefaults editable={mayEditShopProfile(me, can)} />;
    case 'paying':
      return <PayingNote editable={mayEditShopProfile(me, can)} />;
    case 'plan':
      return (
        <Card
          title={t('set.sec.plan')}
          hint={t('set.plan.body')}
          actions={
            <Link href="/creators/plan" className="btn btn--sm">
              {t('set.plan.open')}
            </Link>
          }
        />
      );
    case 'receive':
      // The Studio's own page (`SettingsPage`); a shop has no such section.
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
    case 'workstation':
      return (
        <Card title={t('set.sec.workstation')} hint={t('set.ws.body')}>
          <div className="toolbar">
            <Link href="/dashboard" className="btn btn--sm btn--primary" data-testid="settings-open-workstation">
              {t('set.ws.open')}
            </Link>
            {app === 'network' && can('settings.manage') ? (
              <Link href="/settings" className="btn btn--sm" data-testid="settings-workstation-line">
                {t('set.ws.settings')}
              </Link>
            ) : null}
          </div>
        </Card>
      );
  }
}

function Stack({ children }: { children: ReactNode }) {
  return <div className="stack">{children}</div>;
}

/**
 * Q-1 F5: the person's own name and mobile number (`PATCH /account/profile`), and
 * the email through Supabase's confirm-new-email link (nothing changes until the
 * link is opened). Each field saves on its own.
 */
function ProfileCard({ app }: { app: SettingsApp }) {
  const { t, session } = useSession();
  const { me, reload } = useShop();
  const [name, setName] = useState<string | null>(null);
  const [phone, setPhone] = useState('');
  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState<'name' | 'phone' | 'email' | null>(null);
  const [note, setNote] = useState<{ field: 'name' | 'phone' | 'email'; text: string; good: boolean } | null>(null);
  const shownName = name ?? me?.display_name ?? '';
  const currentEmail = session?.user.email ?? '';

  async function save(field: 'name' | 'phone', body: Record<string, string>) {
    if (busy) return;
    setBusy(field);
    setNote(null);
    try {
      await api.patch('/account/profile', body);
      if (field === 'name') setName(null);
      else setPhone('');
      reload();
      setNote({ field, text: t('set.saved'), good: true });
    } catch (caught) {
      setNote({ field, text: errorMessage(caught), good: false });
    } finally {
      setBusy(null);
    }
  }

  async function changeEmail(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const next = email.trim().toLowerCase();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(next)) return setNote({ field: 'email', text: t('set.profile.emailBad'), good: false });
    if (next === currentEmail.toLowerCase()) return setNote({ field: 'email', text: t('set.profile.emailSame'), good: false });
    setBusy('email');
    setNote(null);
    try {
      const { error } = await getSupabase().auth.updateUser(
        { email: next },
        { emailRedirectTo: `${window.location.origin}${SETTINGS_HREF[app]}?s=account` },
      );
      if (error) throw error;
      setEmail('');
      setNote({ field: 'email', text: t('set.profile.emailSent'), good: true });
    } catch (caught) {
      setNote({ field: 'email', text: errorMessage(caught), good: false });
    } finally {
      setBusy(null);
    }
  }

  const status = (field: 'name' | 'phone' | 'email') =>
    note?.field === field ? (
      <span className={note.good ? 'notice notice--good' : 'notice notice--bad'} role="status">
        {note.text}
      </span>
    ) : null;

  return (
    <Card title={t('set.profile.title')}>
      <div className="card__body stack" data-testid="settings-profile">
        <form
          className="toolbar"
          onSubmit={(event) => {
            event.preventDefault();
            void save('name', { display_name: shownName });
          }}
        >
          <label className="field" style={{ flex: '1 1 220px' }}>
            <span className="field__label">{t('set.profile.name')}</span>
            <input className="input" value={shownName} maxLength={80} autoComplete="name" onChange={(event) => setName(event.target.value)} data-testid="settings-name" />
          </label>
          <button type="submit" className="btn btn--sm btn--primary" disabled={busy !== null || name === null || shownName.trim().length < 2}>
            {t('set.save')}
          </button>
          {status('name')}
        </form>
        <form
          className="toolbar"
          onSubmit={(event) => {
            event.preventDefault();
            void save('phone', { phone: phone.trim() });
          }}
        >
          <label className="field" style={{ flex: '1 1 220px' }}>
            <span className="field__label">
              {t('set.profile.phone')} · {t('set.profile.phoneNow')}: {me?.masked_phone ?? t('set.profile.phoneNone')}
            </span>
            <input className="input" type="tel" inputMode="tel" value={phone} maxLength={20} autoComplete="tel" placeholder="01712345678" onChange={(event) => setPhone(event.target.value)} data-testid="settings-phone" />
          </label>
          <button type="submit" className="btn btn--sm btn--primary" disabled={busy !== null || phone.trim().length < 11}>
            {t('set.save')}
          </button>
          {status('phone')}
        </form>
        <p className="card__hint">{t('set.profile.phoneHint')}</p>
        <form className="toolbar" onSubmit={(event) => void changeEmail(event)}>
          <label className="field" style={{ flex: '1 1 220px' }}>
            <span className="field__label">
              {t('set.profile.newEmail')} · {t('set.profile.email')}: {currentEmail || '—'}
            </span>
            <input className="input" type="email" inputMode="email" value={email} maxLength={254} autoComplete="email" onChange={(event) => setEmail(event.target.value)} data-testid="settings-email" />
          </label>
          <button type="submit" className="btn btn--sm" disabled={busy !== null || !email.trim()}>
            {t('set.profile.sendLink')}
          </button>
          {status('email')}
        </form>
      </div>
    </Card>
  );
}

/** Q-1 F5 "Paying creators": the seller's note on every creator statement. */
function PayingNote({ editable }: { editable: boolean }) {
  const { t } = useSession();
  const settings = useApi<MarketSettings>('/market/settings');
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const value = draft ?? settings.data?.payout_note ?? '';

  async function save(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      await api.patch('/market/settings', { payout_note: value.trim() });
      setDraft(null);
      setSaved(true);
      settings.reload();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  if (settings.error) return <ErrorState error={settings.error} onRetry={settings.reload} />;
  return (
    <Card title={t('set.paying.title')} hint={t('set.paying.body')}>
      <form className="card__body stack" onSubmit={(event) => void save(event)} data-testid="settings-paying">
        {error ? <ErrorState error={error} /> : null}
        <textarea
          className="input"
          rows={3}
          maxLength={300}
          value={value}
          disabled={!editable || !settings.data}
          placeholder={t('set.paying.placeholder')}
          aria-label={t('set.paying.title')}
          onChange={(event) => {
            setSaved(false);
            setDraft(event.target.value);
          }}
        />
        <div className="toolbar">
          <span className="card__hint">
            {300 - value.length} {t('set.paying.left')}
          </span>
          {editable ? (
            <button type="submit" className="btn btn--sm btn--primary" disabled={busy || draft === null}>
              {t('set.save')}
            </button>
          ) : null}
          {saved ? (
            <span className="notice notice--good" role="status">
              {t('set.saved')}
            </span>
          ) : null}
        </div>
      </form>
    </Card>
  );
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

/** Default commission (`default_terms`, PATCH /market/settings) and who approves. */
function DealDefaults({ editable }: { editable: boolean }) {
  const { t } = useSession();
  const settings = useApi<MarketSettings>('/market/settings');
  const current = settings.data?.default_terms?.rate_bps;
  const [draft, setDraft] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const [modeSaved, setModeSaved] = useState(false);
  const value = draft ?? (current ? String(current / 100) : '10');
  const bps = percentToBps(value);
  const mode = settings.data?.default_deal_mode === 'APPROVAL' ? 'APPROVAL' : 'OPEN';

  async function saveMode(next: string) {
    setError(null);
    setModeSaved(false);
    try {
      await api.patch('/market/settings', { default_deal_mode: next });
      setModeSaved(true);
      settings.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (bps === null) return;
    setError(null);
    setSaved(false);
    try {
      await api.patch('/market/settings', { default_terms: { basis: 'PERCENT', rate_bps: bps } });
      setDraft(null);
      setSaved(true);
      settings.reload();
    } catch (caught) {
      setError(caught);
    }
  }

  if (settings.error) return <ErrorState error={settings.error} onRetry={settings.reload} />;
  return (
    <Stack>
      {error ? <ErrorState error={error} /> : null}
      <Card title={t('set.deals.commission')} hint={t('set.deals.commissionHint')}>
        <form className="card__body toolbar" onSubmit={(event) => void save(event)} data-testid="settings-deal-defaults">
          <input
            className="input"
            inputMode="decimal"
            value={value}
            disabled={!editable}
            aria-label={t('set.deals.commission')}
            onChange={(event) => {
              setSaved(false);
              setDraft(event.target.value);
            }}
            style={{ maxWidth: 120 }}
          />
          {editable ? (
            <button type="submit" className="btn btn--sm btn--primary" disabled={bps === null}>
              {t('set.save')}
            </button>
          ) : null}
          {bps === null ? <span className="card__hint">{t('set.deals.invalid')}</span> : null}
          {saved ? (
            <span className="notice notice--good" role="status">
              {t('set.saved')}
            </span>
          ) : null}
        </form>
      </Card>
      <Card title={t('set.deals.approves')} hint={t('set.deals.approvesBody')}>
        <div className="card__body toolbar">
          <select
            className="input"
            value={mode}
            disabled={!editable || !settings.data}
            aria-label={t('set.deals.approves')}
            onChange={(event) => void saveMode(event.target.value)}
            data-testid="settings-deal-mode"
            style={{ maxWidth: 360 }}
          >
            <option value="OPEN">{t('set.deals.modeOpen')}</option>
            <option value="APPROVAL">{t('set.deals.modeApproval')}</option>
          </select>
          {modeSaved ? (
            <span className="notice notice--good" role="status">
              {t('set.saved')}
            </span>
          ) : null}
        </div>
        <div className="card__body toolbar">
          <Link href="/team" className="btn btn--sm">
            {t('set.team.open')}
          </Link>
          <Link href="/creators/settings" className="btn btn--sm btn--ghost">
            {t('set.deals.publicPage')}
          </Link>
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

/** "Kom effect" (less effect): no kit, no blur; saved for this browser, applied at once. */
function Display() {
  const { t } = useSession();
  const [lite, setLite] = useState(() => {
    try {
      return typeof window !== 'undefined' && localStorage.getItem('glass:lite') === '1';
    } catch {
      return false;
    }
  });
  function setLiteGlass(on: boolean) {
    setLite(on);
    try {
      if (on) localStorage.setItem('glass:lite', '1');
      else localStorage.removeItem('glass:lite');
    } catch {
      /* private mode: this page only */
    }
    document.documentElement.dataset.glass = on ? 'lite' : 'full';
  }
  return (
    <Card>
      <div className="card__body">
        <Switch checked={lite} onChange={setLiteGlass} label={t('glass.kom')} description={t('glass.komHint')} testId="settings-kom" />
      </div>
    </Card>
  );
}
