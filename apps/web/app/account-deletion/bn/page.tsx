import type { Metadata } from 'next';

import { shareCard } from '@/components/site/metadata';
import { AccountDeletion } from '../deletion';

const text = {
  title: 'অ্যাকাউন্ট মুছে ফেলার অনুরোধ | ecomsbd',
  description: 'ইমেইল বা অ্যাপের মাধ্যমে ecomsbd অ্যাকাউন্ট ও সংশ্লিষ্ট তথ্য মুছে ফেলার অনুরোধ করুন। কী সরানো হয় ও কোন রেকর্ড থাকতে পারে তা জানুন।',
};

export const metadata: Metadata = {
  ...text,
  alternates: {
    canonical: 'https://ecomsbd.com/account-deletion/bn',
    languages: { en: 'https://ecomsbd.com/account-deletion', bn: 'https://ecomsbd.com/account-deletion/bn' },
  },
  robots: { index: true, follow: true },
  ...shareCard('bn', 'https://ecomsbd.com/account-deletion/bn', text),
};

export default function BanglaAccountDeletionPage() {
  return <AccountDeletion locale="bn" />;
}
