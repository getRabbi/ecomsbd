import type { Metadata } from 'next';

import { SellerView, sellerMetadata } from '../../../views';

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return sellerMetadata((await params).slug, 'bn');
}

export default async function Page({ params }: Props) {
  return <SellerView slug={(await params).slug} locale="bn" />;
}
