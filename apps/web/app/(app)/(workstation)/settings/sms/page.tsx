'use client';

import { useState } from 'react';

import { CreditBars } from '@/components/fees/CreditBars';
import { PageHeader } from '@/components/shell';
import { Card, ErrorState, LoadingBlock } from '@/components/ui';
import { api } from '@/lib/api';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import {
  canToggle,
  normaliseBdMobile,
  orderUpdateSwitch,
  type ChannelRow,
  type CustomerContact,
  type SmsSettings,
  type SmsSettingsKey,
  type SmsSwitch,
} from '@/lib/sms-settings';
import { useApi } from '@/lib/useApi';

/**
 * Settings → SMS (launch run 14). Two switches, both off until the seller
 * turns them on: the SMS confirm link (`PATCH /v1/shop/sms-settings`) and
 * order-update SMS (the messaging channel `SMS`). Needs `settings.manage`.
 * The customer contact number card is the owner's and managers' (`order.cancel`;
 * the API checks the role).
 */
export default function SmsSettingsPage() {
  const { t } = useSession();
  const shop = useShop();
  const canEdit = shop.can('settings.manage');
  const canContact = shop.can('order.cancel');
  const settings = useApi<SmsSettings>(canEdit ? '/shop/sms-settings' : null);
  const channels = useApi<{ items: ChannelRow[] }>(canEdit ? '/messaging/channels' : null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      await action();
      setSaved(true);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      settings.reload();
      channels.reload();
    }
  }

  const loadError = settings.error || channels.error;

  return (
    <>
      <PageHeader title={t('nav.sms')} subtitle={t('ss.subtitle')} />
      <div className="content" style={{ display: 'grid', gap: 18, maxWidth: 720 }}>
        <CreditBars kinds={['SMS']} compact />
        {canContact ? <ContactCard /> : null}
        {!canEdit ? (
          <Card>
            <p>{t('ss.readOnly')}</p>
          </Card>
        ) : loadError ? (
          <ErrorState error={loadError} onRetry={() => (settings.reload(), channels.reload())} />
        ) : settings.data && channels.data ? (
          <>
            {error ? <ErrorState error={error} /> : null}
            {saved ? <p className="card__hint">{t('ss.saved')}</p> : null}
            <SwitchCard
              title="ss.linkTitle"
              hint="ss.linkHint"
              label="ss.linkSwitch"
              state={settings.data.confirmation_link}
              busy={busy}
              testId="sms-confirm-link"
              onChange={(on) => void run(() => api.patch('/shop/sms-settings', { confirmation_link_enabled: on }))}
            />
            <SwitchCard
              title="ss.updatesTitle"
              hint="ss.updatesHint"
              label="ss.updatesSwitch"
              state={orderUpdateSwitch(channels.data.items)}
              busy={busy}
              testId="sms-order-updates"
              onChange={(on) => void run(() => api.post('/messaging/channels/SMS', { enabled: on }))}
            />
          </>
        ) : (
          <LoadingBlock rows={3} />
        )}
      </div>
    </>
  );
}

function ContactCard() {
  const { t } = useSession();
  const contact = useApi<CustomerContact>('/shop/customer-contact');
  const [value, setValue] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [invalid, setInvalid] = useState(false);
  const [saved, setSaved] = useState(false);

  if (contact.error) return <ErrorState error={contact.error} onRetry={contact.reload} />;
  if (!contact.data) return null;
  const current = contact.data;
  const shown = value ?? (current.source === 'SHOP' ? current.customer_contact_phone ?? '' : '');

  async function save(next: string | null) {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      await api.patch('/shop/customer-contact', { customer_contact_phone: next });
      setValue(null);
      setSaved(true);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      contact.reload();
    }
  }

  function submit() {
    const trimmed = shown.trim();
    if (!trimmed) return void save(null);
    const number = normaliseBdMobile(trimmed);
    setInvalid(number === null);
    if (number) void save(number);
  }

  return (
    <Card title={t('ss.contactTitle')} hint={t('ss.contactHint')}>
      {error ? <ErrorState error={error} /> : null}
      <label style={{ display: 'grid', gap: 6 }}>
        <span>{t('ss.contactLabel')}</span>
        <input
          type="tel"
          inputMode="tel"
          data-testid="sms-contact-phone"
          value={shown}
          placeholder={current.source === 'PICKUP' ? current.customer_contact_phone ?? '' : '01XXXXXXXXX'}
          disabled={busy}
          onChange={(event) => {
            setValue(event.target.value);
            setInvalid(false);
            setSaved(false);
          }}
        />
      </label>
      {invalid ? <p className="card__hint">{t('ss.contactInvalid')}</p> : null}
      <p className="card__hint" style={{ marginTop: 8 }}>
        {current.source === 'PICKUP'
          ? t('ss.contactFromPickup')
          : current.source === null
            ? t('ss.contactNone')
            : saved
              ? t('ss.saved')
              : ''}
      </p>
      <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
        <button type="button" className="btn btn--primary" disabled={busy} onClick={submit}>
          {t('ss.contactSave')}
        </button>
        {current.source === 'SHOP' ? (
          <button type="button" className="btn" disabled={busy} onClick={() => void save(null)}>
            {t('ss.contactReset')}
          </button>
        ) : null}
      </div>
    </Card>
  );
}

function SwitchCard({
  title,
  hint,
  label,
  state,
  busy,
  testId,
  onChange,
}: {
  title: SmsSettingsKey;
  hint: SmsSettingsKey;
  label: SmsSettingsKey;
  state: SmsSwitch;
  busy: boolean;
  testId: string;
  onChange: (on: boolean) => void;
}) {
  const { t } = useSession();
  return (
    <Card title={t(title)} hint={t(hint)}>
      <label style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
        <input
          type="checkbox"
          data-testid={testId}
          checked={state.enabled}
          disabled={busy || !canToggle(state)}
          onChange={(event) => onChange(event.target.checked)}
        />
        <span>{t(label)}</span>
      </label>
      <p className="card__hint" style={{ marginTop: 8 }}>
        {state.available || state.enabled ? t('ss.cost') : t('ss.unavailable')}
      </p>
    </Card>
  );
}
