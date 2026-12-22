import type { Metadata } from 'next';

import { shareCard } from '@/components/site/metadata';
import { PrivacyPolicy } from './policy';

const text = {
  title: 'Privacy Policy | ecomsbd',
  description: 'How ecomsbd handles account, customer, order and operational information, connected services, retention, security and deletion.',
};

export const metadata: Metadata = {
  ...text,
  alternates: {
    canonical: 'https://ecomsbd.com/privacy-policy',
    languages: { en: 'https://ecomsbd.com/privacy-policy', bn: 'https://ecomsbd.com/privacy-policy/bn' },
  },
  robots: { index: true, follow: true },
  ...shareCard('en', 'https://ecomsbd.com/privacy-policy', text),
};

export default function PrivacyPolicyPage() {
  return <PrivacyPolicy locale="en" />;
}
