'use client';

import { useState, type FormEvent } from 'react';

import { Switch } from '@/components/glass/Switch';
import { Card } from '@/components/ui';
import { api } from '@/lib/api';
import { errorMessage } from '@/lib/orders';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';
import { getSupabase } from '@/lib/supabase';

/**
 * Q-1 F5: the person's own name and mobile number (`PATCH /account/profile`), and
 * the email through Supabase's confirm-new-email link (nothing changes until the
 * link is opened). Each field saves on its own.
 */
export function ProfileCard({ backTo }: { /** Where the link in the confirming e-mail leads. */ backTo: string }) {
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
        { emailRedirectTo: `${window.location.origin}${backTo}` },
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

/** "Kom effect" (less effect): no glass motion, no blur; kept in this browser, applied at once. */
export function useLiteGlass(): [boolean, (on: boolean) => void] {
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
  return [lite, setLiteGlass];
}

export function Display() {
  const { t } = useSession();
  const [lite, setLiteGlass] = useLiteGlass();
  return (
    <Card>
      <div className="card__body">
        <Switch checked={lite} onChange={setLiteGlass} label={t('glass.kom')} description={t('glass.komHint')} testId="settings-kom" />
      </div>
    </Card>
  );
}
