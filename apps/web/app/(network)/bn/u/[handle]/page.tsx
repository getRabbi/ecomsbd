import type { Metadata } from 'next';

import { StorefrontView, storefrontMetadata } from '../../../views';

/** `/@handle` is rewritten here (next.config.ts). */
type Props = { params: Promise<{ handle: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return storefrontMetadata((await params).handle, 'bn');
}

export default async function Page({ params }: Props) {
  return <StorefrontView handle={(await params).handle} locale="bn" />;
}
