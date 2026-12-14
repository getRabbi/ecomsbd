'use client';

import { use } from 'react';

import { ListingSeller } from '@/components/listings/ListingSeller';
import { useShellParam } from '@/lib/use-shell-param';

/** L8: the seller's page for one listing (`ListingSeller.dc.html`). */
export default function ListingPage({ params }: { params: Promise<{ id: string }> }) {
  const id = useShellParam(use(params).id, '/creators/deals');
  return id ? (
    <div className="content">
      <ListingSeller key={id} id={id} />
    </div>
  ) : null;
}
