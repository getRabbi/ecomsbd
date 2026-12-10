'use client';

import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useState, useSyncExternalStore } from 'react';

import { Card } from '@/components/ui';
import { api } from '@/lib/api';
import { workspaceMode, type WorkspaceMode } from '@/lib/me';
import { homeHref } from '@/lib/nav';
import { showModeSwitch } from '@/lib/seller-home';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';

/**
 * WP-S5: switch a shop between Network (the creator network alone) and
 * Business (the whole dashboard). Free and reversible, and navigation only:
 * no data or permission changes. Needs `settings.manage`, as the API does.
 */
export function useWorkspaceMode() {
  const router = useRouter();
  const { current, can, reload, noteMode } = useShop();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const mode = workspaceMode(current ?? undefined);

  async function change(next: WorkspaceMode, landOn = homeHref('SELLER', next)) {
    if (next === mode) return;
    setBusy(true);
    setError(null);
    try {
      await api.patch('/workspace/mode', { mode: next });
      // The new mode shows before `/me` answers again (a few seconds from
      // Bangladesh): without it the dashboard still saw Network mode and sent
      // "Turn on" back to /home (site release rollback, 2026-12-10).
      noteMode(next);
      reload();
      router.push(landOn);
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return { mode, canChange: can('settings.manage'), busy, error, change };
}

const BUSINESS_STEPS = [
  { key: 'biz.step.products', href: '/products' },
  { key: 'biz.step.payouts', href: '/reconciliation' },
  { key: 'biz.step.expenses', href: '/expenses' },
] as const;

function subscribeToNothing(): () => void {
  return () => {};
}

function arrivedForSetup(): boolean {
  return new URLSearchParams(window.location.search).get('setup') === 'business';
}

/** After "Turn on": three steps that make the business dashboard useful from day one. */
export function BusinessSetup() {
  const { t } = useSession();
  const router = useRouter();
  const arrived = useSyncExternalStore(subscribeToNothing, arrivedForSetup, () => false);
  const [dismissed, setDismissed] = useState(false);
  if (!arrived || dismissed) {
    return null;
  }
  return (
    <div style={{ marginBottom: 18 }} data-testid="business-setup">
      <Card
        title={t('biz.setupTitle')}
        hint={t('biz.setupBody')}
        actions={
          <button
            type="button"
            className="btn btn--sm"
            onClick={() => {
              setDismissed(true);
              router.replace('/dashboard');
            }}
          >
            {t('biz.dismiss')}
          </button>
        }
      >
        <ol className="linklist">
          {BUSINESS_STEPS.map((step) => (
            <li key={step.key}>
              <Link href={step.href} className="linklist__item">
                <span>{t(step.key)}</span>
              </Link>
            </li>
          ))}
        </ol>
      </Card>
    </div>
  );
}

/** The header's Network | Business switch. */
export function ModeSwitch() {
  const { t } = useSession();
  const { me, current } = useShop();
  const { mode, canChange, busy, change } = useWorkspaceMode();
  if (!showModeSwitch(me, current ?? undefined)) {
    return null;
  }
  return (
    <div
      className="persona"
      role="group"
      aria-label={t('mode.label')}
      title={canChange ? undefined : t('mode.ownerOnly')}
      data-testid="mode-switch"
    >
      {(['NETWORK_SIMPLE', 'FULL'] as const).map((value) => (
        <button
          key={value}
          type="button"
          className="persona__btn"
          aria-pressed={mode === value}
          disabled={busy || (!canChange && mode !== value)}
          onClick={() => void change(value)}
        >
          {t(value === 'FULL' ? 'mode.business' : 'mode.network')}
        </button>
      ))}
    </div>
  );
}
