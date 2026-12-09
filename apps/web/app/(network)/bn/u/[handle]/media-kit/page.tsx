import type { Metadata } from 'next';

import { MediaKitView, mediaKitMetadata } from '../../../../views';

/** `/@handle/media-kit` is rewritten here (next.config.ts). */
type Props = { params: Promise<{ handle: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return mediaKitMetadata((await params).handle, 'bn');
}

export default async function Page({ params }: Props) {
  return <MediaKitView handle={(await params).handle} locale="bn" />;
}
