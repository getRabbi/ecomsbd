import type { Metadata } from 'next';

import { EarnView, earnMetadata } from '../../views';

export const metadata: Metadata = earnMetadata('bn');

export default function Page() {
  return <EarnView locale="bn" />;
}
