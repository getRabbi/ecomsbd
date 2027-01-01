import { Suspense } from 'react';

import { SellerMessages } from '@/components/seller/messages/SellerMessages';

/** Messages: the seller's chats with creators. */
export default function CreatorsInboxPage() {
  return (
    <Suspense fallback={null}>
      <SellerMessages />
    </Suspense>
  );
}
