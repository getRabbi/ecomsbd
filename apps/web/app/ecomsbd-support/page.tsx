import type { Metadata } from 'next';

import { shareCard } from '@/components/site/metadata';
import { Support } from './support';

const text = {
  title: 'Support | ecomsbd',
  description: 'Get help with ecomsbd: account and login, orders, couriers, store integrations, Messenger and WhatsApp orders, notifications and account deletion.',
};

export const metadata: Metadata = {
  ...text,
  alternates: {
    canonical: 'https://ecomsbd.com/ecomsbd-support',
    languages: { en: 'https://ecomsbd.com/ecomsbd-support', bn: 'https://ecomsbd.com/ecomsbd-support/bn' },
  },
  robots: { index: true, follow: true },
  ...shareCard('en', 'https://ecomsbd.com/ecomsbd-support', text),
};

export default function SupportPage() {
  return <Support locale="en" />;
}
