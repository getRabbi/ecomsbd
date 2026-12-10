import type { Metadata } from 'next';

import { siteMetadata } from '@/components/site/metadata';
import { HowPage } from '@/components/site/RolePages';
import { siteCopy } from '@/lib/site-copy';

export const metadata: Metadata = siteMetadata('/how-it-works', 'en', siteCopy.en.howPage.meta);

/** ecomsbd.com/how-it-works: both flows step by step (WP-S3). */
export default function Page() {
  return <HowPage locale="en" />;
}
