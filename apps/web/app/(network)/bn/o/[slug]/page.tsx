import type { Metadata } from 'next';

import { LandingView } from '../../../views';

/** `/bn/o/{slug}?r={code}`: the order form in Bangla. */
type Props = { params: Promise<{ slug: string }>; searchParams: Promise<{ r?: string | string[] }> };

export const metadata: Metadata = { robots: { index: false, follow: false } };

export default async function Page({ params, searchParams }: Props) {
  const { r } = await searchParams;
  return <LandingView slug={(await params).slug} code={typeof r === 'string' ? r : null} locale="bn" />;
}
