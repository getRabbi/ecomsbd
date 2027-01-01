import type { Metadata } from 'next';

import { shareCard } from '@/components/site/metadata';
import { Support } from '../support';

const text = {
  title: 'সাপোর্ট | ecomsbd',
  description: 'ecomsbd নিয়ে সাহায্য নিন: অ্যাকাউন্ট ও লগ ইন, অর্ডার, কুরিয়ার, ওয়েবসাইট যুক্ত করা, Messenger ও WhatsApp অর্ডার, নোটিফিকেশন আর অ্যাকাউন্ট মুছে ফেলা।',
};

export const metadata: Metadata = {
  ...text,
  alternates: {
    canonical: 'https://ecomsbd.com/ecomsbd-support/bn',
    languages: { en: 'https://ecomsbd.com/ecomsbd-support', bn: 'https://ecomsbd.com/ecomsbd-support/bn' },
  },
  robots: { index: true, follow: true },
  ...shareCard('bn', 'https://ecomsbd.com/ecomsbd-support/bn', text),
};

export default function BanglaSupportPage() {
  return <Support locale="bn" />;
}
