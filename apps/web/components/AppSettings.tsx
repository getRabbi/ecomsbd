'use client';

import { useState } from 'react';

import Link from 'next/link';

import { Switch } from '@/components/glass/Switch';
import { VerificationCard } from '@/components/network/Verification';
import { PageHeader } from '@/components/shell';
import { Card, LocaleToggle } from '@/components/ui';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';

/**
 * D4/D5 Settings for the Network (`/creators/account`) and the Studio
 * (`/studio/settings`): language, notifications, team, plan and sign out. The
 * Workstation keeps its own Settings (`/settings`: shop, couriers, SMS …), which the
 * Network names in one line instead of mixing them in (D2).
 */
export function AppSettings({ app }: { app: 'network' | 'studio' }) {
  const { t, signOut } = useSession();
  const { can } = useShop();
  const [lite, setLite] = useState(() => {
    try {
      return typeof window !== 'undefined' && localStorage.getItem('glass:lite') === '1';
    } catch {
      return false;
    }
  });
  // "Kom effect" (less effect): no kit, no blur; saved for this browser, applied at once.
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
    <>
      <PageHeader title={t('acct.title')} subtitle={t('acct.subtitle')} />
      <div className="content settingslist" data-testid={`settings-${app}`}>
        {/* R2 R3: verification lives in Settings ("Verify your account" links here). */}
        <VerificationCard />
        <Card title={t('acct.language')} hint={t('acct.languageHint')} actions={<LocaleToggle />} />
        <Card>
          <div className="card__body">
            <Switch checked={lite} onChange={setLiteGlass} label={t('glass.kom')} description={t('glass.komHint')} testId="settings-kom" />
          </div>
        </Card>
        <Card
          title={t('acct.notifications')}
          hint={t('acct.notificationsHint')}
          actions={
            <Link href="/notifications" className="btn btn--sm">
              {t('acct.open')}
            </Link>
          }
        />
        <Card
          title={t('acct.team')}
          hint={t('acct.teamHint')}
          actions={
            <Link href="/team" className="btn btn--sm">
              {t('acct.open')}
            </Link>
          }
        />
        {app === 'network' ? (
          <Card
            title={t('acct.plan')}
            hint={t('acct.planHint')}
            actions={
              <Link href="/plans" className="btn btn--sm">
                {t('acct.open')}
              </Link>
            }
          />
        ) : null}
        {app === 'network' && can('market.manage') ? (
          <Card
            title={t('sp.dealDefaults')}
            hint={t('sp.dealDefaultsHint')}
            actions={
              <Link href="/creators/settings" className="btn btn--sm" data-testid="settings-deal-defaults">
                {t('acct.open')}
              </Link>
            }
          />
        ) : null}
        {app === 'network' && can('settings.manage') ? (
          <p className="card__hint" data-testid="settings-workstation-line">
            {t('acct.workstationLine')}{' '}
            <Link href="/settings">{t('acct.workstationSettings')}</Link>
          </p>
        ) : app === 'network' ? (
          <p className="card__hint" data-testid="settings-workstation-line">
            {t('acct.workstationLine')}
          </p>
        ) : null}
        <Card
          title={t('acct.account')}
          actions={
            <button type="button" className="btn btn--sm" onClick={() => void signOut()}>
              {t('auth.signOut')}
            </button>
          }
        />
      </div>
    </>
  );
}
