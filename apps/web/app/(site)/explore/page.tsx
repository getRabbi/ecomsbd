import type { Metadata } from 'next';

import { ExplorePage } from '@/components/site/ExplorePage';
import { siteMetadata } from '@/components/site/metadata';
import { siteCopy } from '@/lib/site-copy';

export const metadata: Metadata = siteMetadata('/explore', 'en', siteCopy.en.explorePage.meta);

/** ecomsbd.com/explore: the public creator directory (WP-S3). */
export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  return <ExplorePage locale="en" search={await searchParams} />;
}
