'use client';

import '@/lib/studio-final-register';
import './studio.css';
import Link from 'next/link';

import { Icon } from '@/components/icons';
import type { MoneySummary } from '@/lib/market-money';
import { useApi } from '@/lib/useApi';

import { useSums } from './parts';

/** The balance in the Studio's top bar, once money of theirs went through a shop's wallet. */
export default function BalanceChip() {
  const { t, money } = useSums();
  const { balance, settlement_mode: mode } = useApi<MoneySummary>('/market/money/summary').data ?? {};
  // Nothing of theirs went through a wallet: a zero up here would only worry them.
  if (!balance || mode !== 'ESCROW') return null;
  const amount = money(balance.available_paisa);
  return (
    <Link href="/studio/earnings" className="sf-balance" aria-label={t('sh2.balance', { amount })} data-testid="balance-chip">
      <Icon name="wallet" size={17} />
      {amount}
    </Link>
  );
}
