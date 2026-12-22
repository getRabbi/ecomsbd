'use client';

import Link from 'next/link';
import { useState } from 'react';

import { CreditBars } from '@/components/fees/CreditBars';
import { PageHeader } from '@/components/shell';
import { Card, ErrorState, LoadingBlock } from '@/components/ui';
import { ApiError, api } from '@/lib/api';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import {
  SWITCH_ORDER,
  blockerKey,
  canChange,
  capFor,
  withCap,
  type ShopSwitchView,
  type ShopSwitches,
  type SwitchKey,
  type SwitchStringKey,
} from '@/lib/shop-switches';
import { useApi } from '@/lib/useApi';

/**
 * Settings → Features (launch run 19), against `GET/PATCH /v1/shop/switches`.
 * Owner or manager (both hold `order.cancel`; the API checks the role). Every
 * switch is off until the shop turns it on; Autopilot links to its own screen.
 */
export default function FeaturesPage() {
  const { t } = useSession();
  const shop = useShop();
  const canEdit = shop.can('order.cancel');
  const state = useApi<ShopSwitches>(canEdit ? '/shop/switches' : null);
  const [busy, setBusy] = useState<SwitchKey | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const refused = state.error instanceof ApiError && state.error.status === 403;

  async function change(key: SwitchKey, enabled: boolean) {
    setBusy(key);
    setError(null);
    setSaved(false);
    try {
      await api.patch('/shop/switches', { key, enabled });
      setSaved(true);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
      state.reload();
    }
  }

  const byKey = new Map((state.data?.switches ?? []).map((item) => [item.key, item]));

  return (
    <>
      <PageHeader title={t('nav.features')} subtitle={t('sw.subtitle')} />
      <div className="content" style={{ display: 'grid', gap: 18, maxWidth: 720 }}>
        {/* Plans (Q3): auto-calls left this month, with Top up. */}
        <CreditBars kinds={['CALLS']} compact />
        {!canEdit || refused ? (
          <Card>
            <p>{t('sw.readOnly')}</p>
          </Card>
        ) : state.error ? (
          <ErrorState error={state.error} onRetry={state.reload} />
        ) : state.data ? (
          <>
            {error ? <ErrorState error={error} /> : null}
            {saved ? <p className="card__hint">{t('sw.saved')}</p> : null}
            {SWITCH_ORDER.map((key) => {
              const item = byKey.get(key);
              if (!item) return null;
              return (
                <SwitchCard
                  key={key}
                  item={item}
                  cap={capFor(key, state.data!.limits)}
                  busy={busy !== null}
                  onChange={(on) => void change(key, on)}
                />
              );
            })}
          </>
        ) : (
          <LoadingBlock rows={3} />
        )}
      </div>
    </>
  );
}

function SwitchCard({
  item,
  cap,
  busy,
  onChange,
}: {
  item: ShopSwitchView;
  cap: number | null;
  busy: boolean;
  onChange: (on: boolean) => void;
}) {
  const { t, locale } = useSession();
  const title = `sw.${item.key}.title` as SwitchStringKey;
  const hint = `sw.${item.key}.hint` as SwitchStringKey;
  const blocker = blockerKey(item.blocker);
  return (
    <Card title={t(title)} hint={withCap(t(hint), cap, locale)}>
      <div data-testid={`feature-${item.key}`} style={{ display: 'grid', gap: 8 }}>
        {item.read_only ? (
          <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
            <strong>{t(item.enabled ? 'sw.on' : 'sw.off')}</strong>
            <Link className="btn" href="/settings/autopilot">
              {t('sw.autopilot.open')}
            </Link>
          </div>
        ) : (
          <label style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
            <input
              type="checkbox"
              role="switch"
              aria-checked={item.enabled}
              checked={item.enabled}
              disabled={busy || !canChange(item)}
              onChange={(event) => onChange(event.target.checked)}
            />
            <span>{t(item.enabled ? 'sw.on' : 'sw.off')}</span>
          </label>
        )}
        {blocker ? <p className="card__hint">{t(blocker)}</p> : null}
      </div>
    </Card>
  );
}
