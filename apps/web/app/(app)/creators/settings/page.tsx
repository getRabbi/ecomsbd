'use client';

import { useState, type FormEvent } from 'react';

import { PageHeader } from '@/components/shell';
import { Card, ErrorState } from '@/components/ui';
import { api } from '@/lib/api';
import type { MarketSettings } from '@/lib/market';
import { useSession } from '@/lib/session';
import { useApi } from '@/lib/useApi';

/** Network settings (§5.4.9): the shop's opt-in public page. */
export default function CreatorsSettingsPage() {
  const { t } = useSession();
  const settings = useApi<MarketSettings>('/market/settings');
  return (
    <>
      <PageHeader title={t('mkt.settings.title')} />
      <div className="content">
        {settings.error ? <ErrorState error={settings.error} onRetry={settings.reload} /> : null}
        {settings.data ? (
          <SettingsForm
            key={`${settings.data.public_slug}|${settings.data.public_name}|${settings.data.public_page_enabled}`}
            initial={settings.data}
            onSaved={settings.reload}
          />
        ) : null}
      </div>
    </>
  );
}

/** Seeded once from the loaded settings; a reload remounts it with the saved values. */
function SettingsForm({ initial, onSaved }: { initial: MarketSettings; onSaved: () => void }) {
  const { t } = useSession();
  const [slug, setSlug] = useState(initial.public_slug ?? '');
  const [name, setName] = useState(initial.public_name ?? '');
  const [enabled, setEnabled] = useState(initial.public_page_enabled);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);

  async function save(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setSaved(false);
    try {
      await api.patch('/market/settings', {
        public_slug: slug || null,
        public_name: name || null,
        public_page_enabled: enabled,
      });
      setSaved(true);
      onSaved();
    } catch (caught) {
      setError(caught);
    }
  }

  return (
    <>
      {error ? <ErrorState error={error} /> : null}
      {saved ? <div className="notice notice--good">{t('mkt.saved')}</div> : null}
      <Card title={t('mkt.settings.publicPage')}>
        <form onSubmit={(event) => void save(event)} style={{ display: 'grid', gap: 12, maxWidth: 480 }}>
          <label style={{ display: 'grid', gap: 6 }}>
            <span>{t('mkt.settings.publicSlug')}</span>
            <input className="input" value={slug} maxLength={50} onChange={(e) => setSlug(e.target.value.toLowerCase())} />
          </label>
          <label style={{ display: 'grid', gap: 6 }}>
            <span>{t('mkt.settings.publicName')}</span>
            <input className="input" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
          </label>
          <label style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
            <span>{t('mkt.settings.enabled')}</span>
          </label>
          <div>
            <button className="btn btn--primary" type="submit">
              {t('mkt.settings.save')}
            </button>
          </div>
        </form>
      </Card>
    </>
  );
}
