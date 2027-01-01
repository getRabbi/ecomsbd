'use client';

import { useId, useState, type ReactNode } from 'react';

import { api } from '@/lib/api';
import { looksLikeBdMobile, type ShopDetails } from '@/lib/shop-form';
import { useShop } from '@/lib/shop';
import { useApi } from '@/lib/useApi';

import { useSetupWords } from './parts';

/**
 * Where the courier picks up, asked at the first parcel (D25, L9): opening a shop no longer
 * asks for it. Shown to somebody who may change the shop's settings while the shop has no
 * address; `ready()` saves the answer before the booking, and is true when nothing is missing.
 */
export function usePickup(on: boolean): { question: ReactNode; ready: () => Promise<boolean> } {
  const { t } = useSetupWords();
  const { can } = useShop();
  const tenant = useApi<ShopDetails>(on && can('settings.manage') ? '/tenant' : null);
  const [address, setAddress] = useState('');
  const [phone, setPhone] = useState('');
  const [tried, setTried] = useState(false);
  const [saved, setSaved] = useState(false);
  const id = useId();

  const asked = tenant.data ? !tenant.data.pickup_address_raw?.trim() && !saved : false;
  const noAddress = address.trim().length < 5;
  const noPhone = !looksLikeBdMobile(phone);

  async function ready(): Promise<boolean> {
    if (!asked) return true;
    setTried(true);
    if (noAddress || noPhone) {
      document.getElementById(noAddress ? `${id}-address` : `${id}-phone`)?.focus();
      return false;
    }
    await api.patch('/tenant', { pickup_address: address.trim(), pickup_phone: phone.trim() });
    setSaved(true);
    tenant.reload();
    return true;
  }

  const question = asked ? (
    <fieldset className="pickupask" data-testid="pickup-question">
      <legend>{t.pickup.title}</legend>
      <p className="card__hint">{t.pickup.line}</p>
      <div className="formgrid">
        <div className="field formgrid__full">
          <label className="field__label" htmlFor={`${id}-address`}>
            {t.pickup.address}
          </label>
          <textarea
            id={`${id}-address`}
            className="input textarea"
            rows={2}
            maxLength={1000}
            autoComplete="street-address"
            value={address}
            aria-invalid={tried && noAddress ? true : undefined}
            aria-describedby={tried && noAddress ? `${id}-address-problem` : undefined}
            onChange={(event) => setAddress(event.target.value)}
          />
          {tried && noAddress ? (
            <span id={`${id}-address-problem`} className="field__error">
              {t.pickup.noAddress}
            </span>
          ) : null}
        </div>
        <div className="field formgrid__full">
          <label className="field__label" htmlFor={`${id}-phone`}>
            {t.pickup.phone}
          </label>
          <input
            id={`${id}-phone`}
            className="input"
            type="tel"
            inputMode="tel"
            maxLength={24}
            autoComplete="tel"
            placeholder="01XXXXXXXXX"
            value={phone}
            aria-invalid={tried && noPhone ? true : undefined}
            aria-describedby={tried && noPhone ? `${id}-phone-problem` : undefined}
            onChange={(event) => setPhone(event.target.value)}
          />
          {tried && noPhone ? (
            <span id={`${id}-phone-problem`} className="field__error">
              {t.pickup.noPhone}
            </span>
          ) : null}
        </div>
      </div>
    </fieldset>
  ) : null;

  return { question, ready };
}
