'use client';

import { useState } from 'react';

import { OnlineDays, OnlinePayments } from '@/components/admin/OnlinePayments';
import { PageHead } from '@/components/admin/parts';

/** Payments → Online (EPS): what waits for a person first, then every payment and the day totals. */
export default function OnlinePaymentsPage() {
  // A refund written down changes the day's totals too.
  const [changes, setChanges] = useState(0);
  return (
    <>
      <PageHead title="Online payments (EPS)" />
      <OnlinePayments onChanged={() => setChanges((n) => n + 1)} />
      <OnlineDays key={changes} />
    </>
  );
}
