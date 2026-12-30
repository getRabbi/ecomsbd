'use client';

import { OnlineDays, OnlinePayments } from '@/components/admin/OnlinePayments';
import { PageHead } from '@/components/admin/parts';

/** Payments → Online (EPS): what waits for a person first, then every payment and the day totals. */
export default function OnlinePaymentsPage() {
  return (
    <>
      <PageHead title="Online payments (EPS)" />
      <OnlinePayments />
      <OnlineDays />
    </>
  );
}
