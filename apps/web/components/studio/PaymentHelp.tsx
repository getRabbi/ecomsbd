'use client';

import '@/lib/studio-final-register';
import './studio.css';
import Link from 'next/link';

import { Panel, useSums } from './parts';

/** Shops pay the creator themselves, so a missing payment is asked for here, in this order. */
export function PaymentHelp({ onClaims }: { onClaims: () => void }) {
  const { t } = useSums();
  return (
    <Panel title={t('ph.title')} testId="payment-help">
      <ul className="sf-checks">
        <li>
          <span className="sf-grow">
            <b>{t('ph.sent')}</b>
            <span className="sf-soft">{t('ph.sentHint')}</span>
          </span>
        </li>
        <li>
          <span className="sf-grow">
            <b>{t('ph.late')}</b>
            <span className="sf-soft">{t('ph.lateHint')}</span>
          </span>
          <Link className="sf-btn sf-btn--soft" href="/studio/inbox">
            {t('ph.lateGo')}
          </Link>
        </li>
        <li>
          <span className="sf-grow">
            <b>{t('ph.order')}</b>
            <span className="sf-soft">{t('ph.orderHint')}</span>
          </span>
          <button type="button" className="sf-btn sf-btn--soft" onClick={onClaims}>
            {t('ph.orderGo')}
          </button>
        </li>
        <li>
          <span className="sf-grow">
            <b>{t('ph.stuck')}</b>
            <span className="sf-soft">{t('ph.stuckHint')}</span>
          </span>
          <Link className="sf-btn sf-btn--soft" href="/ecomsbd-support">
            {t('ph.stuckGo')}
          </Link>
        </li>
      </ul>
    </Panel>
  );
}
