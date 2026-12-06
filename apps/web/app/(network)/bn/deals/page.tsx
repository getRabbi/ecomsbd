import type { Metadata } from 'next';

import { DealsView, dealsMetadata } from '../../views';

export const metadata: Metadata = dealsMetadata('bn');

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  return <DealsView locale="bn" searchParams={await searchParams} />;
}
