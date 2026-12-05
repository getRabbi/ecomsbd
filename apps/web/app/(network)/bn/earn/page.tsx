import type { Metadata } from 'next';

import { EarnView, earnMetadata } from '../../views';

export const metadata: Metadata = earnMetadata('bn');

export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { ref } = await searchParams;
  return <EarnView locale="bn" refCode={typeof ref === 'string' ? ref : null} />;
}
