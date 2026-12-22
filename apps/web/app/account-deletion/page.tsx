import type { Metadata } from 'next';

import { shareCard } from '@/components/site/metadata';
import { AccountDeletion } from './deletion';

const text = {
  title: 'Delete your account | ecomsbd',
  description: 'Request deletion of your ecomsbd account and associated data by email or in the app. Read what is removed and which records may be retained.',
};

export const metadata: Metadata = {
  ...text,
  alternates: {
    canonical: 'https://ecomsbd.com/account-deletion',
    languages: { en: 'https://ecomsbd.com/account-deletion', bn: 'https://ecomsbd.com/account-deletion/bn' },
  },
  robots: { index: true, follow: true },
  ...shareCard('en', 'https://ecomsbd.com/account-deletion', text),
};

export default function AccountDeletionPage() {
  return <AccountDeletion locale="en" />;
}
