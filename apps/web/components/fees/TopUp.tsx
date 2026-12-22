'use client';

import Link from 'next/link';

import { plansCopy, TOP_UP_HREF } from '@/lib/plans';
import { useSession } from '@/lib/session';

/**
 * "Top up" (PLANS_PROMPT.md Q3): on every limit error, the SMS campaign composer, the auto-call
 * settings and the low-balance notification. Always the pack list on the workstation page, so
 * the Play build's own rules about paying apply there.
 */
export function TopUpLink({ ghost = false }: { ghost?: boolean }) {
  const { locale } = useSession();
  return (
    <Link href={TOP_UP_HREF} className={ghost ? 'btn btn--ghost btn--sm' : 'btn btn--sm'} data-testid="top-up">
      {plansCopy[locale].topUp}
    </Link>
  );
}
