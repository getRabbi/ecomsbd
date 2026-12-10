import type { Metadata } from 'next';

import { ExplorePage } from '@/components/site/ExplorePage';
import { siteMetadata } from '@/components/site/metadata';
import { siteCopy } from '@/lib/site-copy';

export const metadata: Metadata = siteMetadata('/explore', 'bn', siteCopy.bn.explorePage.meta);

/** ecomsbd.com/bn/explore: the public creator directory (WP-S3). */
export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  return <ExplorePage locale="bn" search={await searchParams} />;
}
