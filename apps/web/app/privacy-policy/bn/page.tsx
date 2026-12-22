import type { Metadata } from 'next';

import { shareCard } from '@/components/site/metadata';
import { PrivacyPolicy } from '../policy';

const text = {
  title: 'গোপনীয়তা নীতি | ecomsbd',
  description: 'ecomsbd কীভাবে অ্যাকাউন্ট, ক্রেতা, অর্ডার ও ব্যবসার তথ্য ব্যবহার করে এবং তথ্য সংরক্ষণ, নিরাপত্তা ও মুছে ফেলার ব্যবস্থা।',
};

export const metadata: Metadata = {
  ...text,
  alternates: {
    canonical: 'https://ecomsbd.com/privacy-policy/bn',
    languages: { en: 'https://ecomsbd.com/privacy-policy', bn: 'https://ecomsbd.com/privacy-policy/bn' },
  },
  robots: { index: true, follow: true },
  ...shareCard('bn', 'https://ecomsbd.com/privacy-policy/bn', text),
};

export default function BanglaPrivacyPolicyPage() {
  return <PrivacyPolicy locale="bn" />;
}
