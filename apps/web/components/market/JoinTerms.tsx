'use client';

import { useState } from 'react';

import { Drawer, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { MarketSettings } from '@/lib/market';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';

/**
 * P4: the marketplace terms, once, right before the shop's first deal goes live
 * (they used to be a card on `/creators`, which now opens Explore).
 */
export function JoinTerms({ settings, onJoined, onClose }: { settings: MarketSettings; onJoined: () => void; onClose: () => void }) {
  const { t } = useSession();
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
    <Drawer title={t('mkt.join.title')} onClose={onClose}>
      <div className="stack" data-testid="join-terms">
        <p className="card__hint">{t('mkt.join.body')}</p>
        {error ? <ErrorState error={error} /> : null}
        {can('settings.manage') ? (
          <div>
            <button type="button" className="btn btn--primary" disabled={busy} onClick={() => void accept()} data-testid="join-accept">
              {t('mkt.join.accept')}
            </button>
          </div>
        ) : (
          <p className="notice">{t('mkt.join.ownerOnly')}</p>
        )}
      </div>
    </Drawer>
  );
}
