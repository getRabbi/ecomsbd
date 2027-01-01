'use client';

import Link from 'next/link';
import { useState } from 'react';

import { SidePanel } from '@/components/studio/SidePanel';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { MarketSettings } from '@/lib/market';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';

/**
 * P4: the marketplace terms, once, right before the shop's first deal goes live
 * (they used to be a card on `/creators`, which now opens Explore).
 */
export function JoinTerms({ settings, onJoined, onClose }: { settings: MarketSettings; onJoined: () => void; onClose: () => void }) {
  const { t, locale } = useSession();
  const { can } = useShop();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function accept() {
    setBusy(true);
    setError(null);
    try {
      await api.post('/market/settings/join', { version: settings.terms_version });
      onJoined();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <SidePanel
      title={t('mkt.join.title')}
      back={t('s.post.backTo')}
      onClose={onClose}
      foot={
        can('settings.manage') ? (
          <button type="button" className="sf-btn sf-btn--main sf-btn--big" disabled={busy} onClick={() => void accept()} data-testid="join-accept">
            {t('mkt.join.accept')}
          </button>
        ) : undefined
      }
    >
      <div className="sl-form" data-testid="join-terms">
        <p>{t('mkt.join.body')}</p>
        <Link className="sf-link" href={locale === 'bn' ? '/terms/bn' : '/terms'} target="_blank">
          {t('s.post.readTerms')}
        </Link>
        {error ? <ErrorState error={error} /> : null}
        {can('settings.manage') ? null : <p className="notice">{t('mkt.join.ownerOnly')}</p>}
      </div>
    </SidePanel>
  );
}
