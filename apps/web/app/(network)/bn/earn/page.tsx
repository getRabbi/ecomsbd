import type { Metadata } from 'next';

import { siteMetadata } from '@/components/site/metadata';
import { EarnPage } from '@/components/site/RolePages';
import { siteCopy } from '@/lib/site-copy';

export const metadata: Metadata = siteMetadata('/earn', 'bn', siteCopy.bn.earnPage.meta);

/**
 * ecomsbd.com/bn/earn: the creator page (WP-S3). A creator's invite link
 * (`?ref=<handle>`) travels through sign-up to the Studio (WP-M6.3).
 */
export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { ref } = await searchParams;
  return <EarnPage locale="bn" refCode={typeof ref === 'string' ? ref : null} />;
}
