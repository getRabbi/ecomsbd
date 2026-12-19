'use client';

import { useState } from 'react';

import { feeSum, taka } from '@/lib/fees';
import { percentText } from '@/lib/site-live';

import { useLiveConfig } from './live';
import s from './site.module.css';

/** Fees program P6: what a deal costs, with the fee of the Pricing Book. */
export function FeeCalc({
  locale,
  initialBps,
  t,
}: {
  locale: 'en' | 'bn';
  initialBps: number;
  t: { label: string; creatorGets: string; fee: string; youPay: string };
}) {
  const [amount, setAmount] = useState('2000');
  const bps = useLiveConfig()?.pricing?.seller_fee_bps ?? initialBps;
  const digits = amount.replace(/[০-৯]/g, (d) => String('০১২৩৪৫৬৭৮৯'.indexOf(d))).replace(/[^0-9]/g, '');
  const sum = feeSum(Math.min(Number(digits) || 0, 10_000_000) * 100, bps);
  return (
    <div className={s.calc} data-testid="fee-calc">
      <label className={s.calcRow}>
        <span>{t.label}</span>
        <input className={s.calcInput} inputMode="numeric" maxLength={9} value={amount} onChange={(event) => setAmount(event.target.value)} />
      </label>
      <dl className={`${s.planRows} ${s.calcRows}`} aria-live="polite">
        <div className={s.planRow}>
          <dt>{t.creatorGets}</dt>
          <dd>{taka(sum.creatorPaisa, locale)}</dd>
        </div>
        <div className={s.planRow}>
          <dt>{t.fee.replace('{rate}', percentText(bps, locale))}</dt>
          <dd>{taka(sum.feePaisa, locale)}</dd>
        </div>
        <div className={s.planRow}>
          <dt>{t.youPay}</dt>
          <dd data-testid="fee-calc-total">{taka(sum.totalPaisa, locale)}</dd>
        </div>
      </dl>
    </div>
  );
}
