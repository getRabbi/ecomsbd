import type { Metadata } from 'next';

import { StorefrontView, storefrontMetadata } from '../../views';

/** `/@handle` is rewritten here (next.config.ts). */
type Props = {
  params: Promise<{ handle: string }>;
  searchParams: Promise<{ code?: string | string[]; tab?: string | string[] }>;
};

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return storefrontMetadata((await params).handle, 'en');
}

export default async function Page({ params, searchParams }: Props) {
  const { code, tab } = await searchParams;
  return (
    <StorefrontView
      handle={(await params).handle}
      locale="en"
      code={typeof code === 'string' ? code.toUpperCase() : null}
      tab={typeof tab === 'string' ? tab : undefined}
    />
  );
}
