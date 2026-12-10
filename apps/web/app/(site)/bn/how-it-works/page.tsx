import type { Metadata } from 'next';

import { siteMetadata } from '@/components/site/metadata';
import { HowPage } from '@/components/site/RolePages';
import { siteCopy } from '@/lib/site-copy';

export const metadata: Metadata = siteMetadata('/how-it-works', 'bn', siteCopy.bn.howPage.meta);

/** ecomsbd.com/bn/how-it-works: both flows step by step (WP-S3). */
export default function Page() {
  return <HowPage locale="bn" />;
}
