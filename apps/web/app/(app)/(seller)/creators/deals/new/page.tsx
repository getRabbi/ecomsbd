'use client';

import { useSearchParams } from 'next/navigation';
import { Suspense } from 'react';

import { ListingWizard } from '@/components/listings/ListingWizard';
import { PageHeader } from '@/components/shell';
import '@/lib/seller-register';
import { useSession } from '@/lib/session';

/**
 * "Post a product" on one page (`NewListing.dc.html`, D14). The path stays
 * `/creators/deals/new` (a static route: it wins over the `/creators/deals/:id`
 * shell rewrite). `?id=` edits a saved listing (L11).
 */
export default function NewListingPage() {
  return (
    <Suspense fallback={null}>
      <NewListing />
    </Suspense>
  );
}

function NewListing() {
  const { t } = useSession();
  const id = useSearchParams().get('id');
  return (
    <>
      <PageHeader title={t(id ? 'ls.editTitle' : 'ls.title')} subtitle={id ? undefined : t('s.post.sub')} />
      <div className="content">
        <ListingWizard key={id ?? 'new'} editId={id} />
      </div>
    </>
  );
}
