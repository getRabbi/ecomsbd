import type { Metadata } from 'next';

import { shareCard } from '@/components/site/metadata';
import { TermsOfService } from './terms';

const text = {
  title: 'Terms of Service | ecomsbd',
  description: 'The rules for using ecomsbd: what is free, our fee, your shop data, your own courier accounts, messages to your customers, and the limits of the service.',
};

export const metadata: Metadata = {
  ...text,
  alternates: {
    canonical: 'https://ecomsbd.com/terms',
    languages: { en: 'https://ecomsbd.com/terms', bn: 'https://ecomsbd.com/terms/bn' },
  },
  robots: { index: true, follow: true },
  ...shareCard('en', 'https://ecomsbd.com/terms', text),
};

export default function TermsPage() {
  return <TermsOfService locale="en" />;
}
