import type { Metadata } from 'next';

import { FeesPage } from '@/components/site/FeesPage';
import { siteMetadata } from '@/components/site/metadata';
import { siteCopy } from '@/lib/site-copy';

export const metadata: Metadata = siteMetadata('/fees', 'bn', siteCopy.bn.feesPage.meta);

/** ecomsbd.com/bn/fees (WP-S1b). */
export default function Page() {
  return <FeesPage locale="bn" />;
}
