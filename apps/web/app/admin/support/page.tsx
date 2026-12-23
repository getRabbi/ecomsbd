'use client';

import { CasePage } from '@/components/admin/Cases';

/** Support cases, without the feedback of the apps, which has its own page. */
export default function SupportPage() {
  return <CasePage title="Cases" hint="What the system asks a person to check, and what staff opened." feedback={false} />;
}
