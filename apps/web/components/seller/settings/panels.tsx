'use client';

import { useState, type FormEvent } from 'react';

import { ProfileCard } from '@/components/AccountParts';
import { AccountSecurity, PrivacyData } from '@/components/AccountSettings';
import { toast } from '@/components/glass/toast';
import { VerificationCard } from '@/components/network/Verification';
import { ShopForm } from '@/components/ShopSetup';
import { SidePanel } from '@/components/studio/SidePanel';
import { Holding, useSums } from '@/components/studio/parts';
import { ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import { mayEditShopProfile } from '@/lib/features';
import type { MarketSettings } from '@/lib/market';
import type { SettingsPanel } from '@/lib/seller-settings';
import type { ShopDetails } from '@/lib/shop-form';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

import { Toggle } from './rows';

const TITLE = { shop: 's.set.shop', page: 's.set.public', me: 's.set.me', verify: 's.set.verify', security: 's.set.security', data: 's.set.data' } as const;

/** The longer settings: from the right on a wide screen, a page of its own on a phone. */
export function SettingsPanels({ panel, onClose }: { panel: SettingsPanel; onClose: () => void }) {
  const { t } = useSums();
  return (
    <SidePanel title={t(TITLE[panel])} back={t('nav.settings')} onClose={onClose}>
      <div className="sl-setpanel" data-testid={`settings-panel-${panel}`}>
        {panel === 'shop' ? <Shop /> : null}
        {panel === 'page' ? <PublicPage onDone={onClose} /> : null}
        {panel === 'me' ? <ProfileCard backTo="/creators/account?s=account" /> : null}
        {panel === 'verify' ? <VerificationCard /> : null}
        {panel === 'security' ? <AccountSecurity /> : null}
        {panel === 'data' ? <PrivacyData /> : null}
      </div>
    </SidePanel>
  );
}

/** Name, kind of business and pickup address: what couriers and buyers get. */
function Shop() {
  const { t } = useSums();
  const { can, reload } = useShop();
  const shop = useApi<ShopDetails>('/tenant');
  if (shop.error && !shop.data) return <ErrorState error={shop.error} onRetry={shop.reload} />;
  if (!shop.data) return <Holding height={420} />;
  const editable = can('settings.manage');
  return (
    <>
      {editable ? null : <p className="sf-soft">{t('set.readOnly')}</p>}
      <ShopForm
        key={shop.data.id}
        mode="edit"
        shop={shop.data}
        readOnly={!editable}
        onDone={() => {
          shop.reload();
          reload();
        }}
      />
      <dl className="sf-sums">
        <div>
          <dt>{t('set.orderPrefix')}</dt>
          <dd>{shop.data.order_number_prefix}</dd>
        </div>
        <div>
          <dt>{t('set.timezone')}</dt>
          <dd>{shop.data.timezone}</dd>
        </div>
        <div>
          <dt>{t('set.currency')}</dt>
          <dd>{shop.data.currency}</dd>
        </div>
      </dl>
    </>
  );
}

/** The opt-in public page, `ecomsbd.com/shop/{address}`. */
function PublicPage({ onDone }: { onDone: () => void }) {
  const { t } = useSums();
  const { me, can } = useShop();
  const editable = mayEditShopProfile(me, can);
  const settings = useApi<MarketSettings>('/market/settings');
  const [slug, setSlug] = useState<string | null>(null);
  const [on, setOn] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const saved = settings.data;
  if (settings.error && !saved) return <ErrorState error={settings.error} onRetry={settings.reload} />;
  if (!saved) return <Holding height={260} />;
  const address = slug ?? saved.public_slug ?? '';
  const shown = on ?? saved.public_page_enabled;

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.patch('/market/settings', { public_slug: address || null, public_page_enabled: shown });
      toast(t('s.set.saved'));
      onDone();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="sl-form" onSubmit={(event) => void save(event)}>
      <p className="sf-soft">{t('s.set.publicWhat')}</p>
      {error ? <ErrorState error={error} /> : null}
      <div className="sl-set">
        <span>
          <b>{t('s.set.publicShow')}</b>
        </span>
        <Toggle on={shown} label={t('s.set.publicShow')} disabled={!editable} onChange={setOn} />
      </div>
      <div className="sf-field">
        <label htmlFor="shop-slug">{t('s.set.address')}</label>
        <input id="shop-slug" className="sf-input" value={address} maxLength={50} disabled={!editable} autoCapitalize="none" onChange={(event) => setSlug(event.target.value.toLowerCase())} />
        <span className="sf-soft">ecomsbd.com/shop/{address}</span>
      </div>
      {editable ? (
        <button type="submit" className="sf-btn sf-btn--main sf-btn--big" disabled={busy}>
          {t(busy ? 's.shop.saving' : 's.shop.save')}
        </button>
      ) : null}
    </form>
  );
}
