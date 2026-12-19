'use client';

import { useState } from 'react';

import { ApiError, api } from '@/lib/api';
import { feesCopy, fillFee, offerName, type Offer } from '@/lib/fees';
import { useSession } from '@/lib/session';
import { useShop } from '@/lib/shop';

/** "Verify your phone to unlock" (D3): an offer that is one per person waits for a texted code. */
export function PhoneUnlock({ offer, onDone }: { offer: Pick<Offer, 'name_en' | 'name_bn'>; onDone: () => void }) {
  const { locale } = useSession();
  const { can } = useShop();
  const c = feesCopy[locale];
  const [open, setOpen] = useState(false);
  const [phone, setPhone] = useState('');
  const [code, setCode] = useState('');
  const [challenge, setChallenge] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  if (!can('billing.manage')) return null;

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setFailed(null);
    try {
      await work();
    } catch (caught) {
      setFailed(caught instanceof ApiError ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  }
  const start = () =>
    run(async () => {
      setChallenge((await api.post<{ challenge_id: string }>('/promotions/phone/start', { phone: phone.trim() })).challenge_id);
    });
  const verify = () =>
    run(async () => {
      await api.post('/promotions/phone/verify', { challenge_id: challenge, code: code.trim() });
      onDone();
    });

  return (
    <div className="notice" style={{ display: 'grid', justifyContent: 'stretch', gap: 8, marginBlock: 10 }} data-testid="phone-unlock">
      <button type="button" className="linkbtn" style={{ textAlign: 'start' }} aria-expanded={open} onClick={() => setOpen(!open)}>
        {fillFee(c.verifyTitle, { name: offerName(offer, locale) })}
      </button>
      {open ? (
        <>
          <span className="card__hint">{c.verifyWhy}</span>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {challenge ? (
              <input key="code" className="input" inputMode="numeric" autoComplete="one-time-code" maxLength={10} placeholder={c.smsCode} aria-label={c.smsCode} value={code} onChange={(event) => setCode(event.target.value)} style={{ maxWidth: 180 }} />
            ) : (
              <input key="phone" className="input" type="tel" autoComplete="tel" maxLength={20} placeholder={c.phone} aria-label={c.phone} value={phone} onChange={(event) => setPhone(event.target.value)} style={{ maxWidth: 180 }} />
            )}
            <button type="button" className="btn btn--sm" disabled={busy || (challenge ? code.trim().length < 4 : phone.trim().length < 6)} onClick={() => void (challenge ? verify() : start())}>
              {challenge ? c.verify : c.sendCode}
            </button>
          </div>
          {failed ? (
            <span className="field__error" role="alert">
              {failed}
            </span>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
