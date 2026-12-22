import type { Metadata } from 'next';

import { shareCard } from '@/components/site/metadata';
import { TermsOfService } from '../terms';

const text = {
  title: 'সেবার শর্তাবলি | ecomsbd',
  description: 'ecomsbd ব্যবহারের নিয়ম: কী ফ্রি, আমাদের ফি, আপনার দোকানের তথ্য, আপনার নিজের কুরিয়ার অ্যাকাউন্ট, ক্রেতাকে পাঠানো মেসেজ এবং সেবার সীমা।',
};

export const metadata: Metadata = {
  ...text,
  alternates: {
    canonical: 'https://ecomsbd.com/terms/bn',
    languages: { en: 'https://ecomsbd.com/terms', bn: 'https://ecomsbd.com/terms/bn' },
  },
  robots: { index: true, follow: true },
  ...shareCard('bn', 'https://ecomsbd.com/terms/bn', text),
};

export default function BanglaTermsPage() {
  return <TermsOfService locale="bn" />;
}
