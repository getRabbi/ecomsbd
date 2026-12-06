import type { Metadata } from 'next';

import { DealsView, dealsMetadata } from '../views';

export const metadata: Metadata = dealsMetadata('en');

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  return <DealsView locale="en" searchParams={await searchParams} />;
}
