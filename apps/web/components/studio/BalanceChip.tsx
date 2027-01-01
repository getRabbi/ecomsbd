'use client';

import '@/lib/studio-final-register';
import './studio.css';
import Link from 'next/link';

import { Icon } from '@/components/icons';
import type { MoneySummary } from '@/lib/market-money';
import { useApi } from '@/lib/useApi';

import { useSums } from './parts';

/** The balance in the Studio's top bar, only while ecomsbd holds the money (`me.market_escrow`). */
export default function BalanceChip() {
  const { t, money } = useSums();
  const balance = useApi<MoneySummary>('/market/money/summary').data?.balance;
  if (!balance) return null;
  const amount = money(balance.available_paisa);
  return (
    <Link href="/studio/earnings" className="sf-balance" aria-label={t('sh2.balance', { amount })} data-testid="balance-chip">
      <Icon name="wallet" size={17} />
      {amount}
    </Link>
  );
}
