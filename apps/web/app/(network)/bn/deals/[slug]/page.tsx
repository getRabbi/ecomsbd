import type { Metadata } from 'next';

import { DealView, dealMetadata } from '../../../views';

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return dealMetadata((await params).slug, 'bn');
}

export default async function Page({ params }: Props) {
  return <DealView slug={(await params).slug} locale="bn" />;
}
